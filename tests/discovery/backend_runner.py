# -*- coding: utf-8 -*-
r"""Campus Link · 发现链路**隔离后端运行器**（Discovery Smoke 的后端半边）。

在隔离 root（`CAMPUS_AUTOLOGIN_ROOT`）里跑**真实**的 `api.server.serve_forever`，
并在关键动作上打**纳秒级时序埋点**，用**外部可核验的证据**回答任务书第五节：

    真实顺序到底是 "socket bind/listen → api.json publish"，还是反过来？

埋点方式：把 `api.server` 里三个名字在**本进程内**包一层（`ApiServer.start` /
`claim_discovery` / `write_json_atomic`）。这三处正好是"bind·写文件·上层编排"三个
动作的**唯一实现点**，包住它们就拿到了真顺序，且不改任何生产文件。

用法（由 discovery_smoke.py 调用，也可手工跑）：
    python -B tests/discovery/backend_runner.py \
        --root <隔离根> [--api-port N] [--stop-file <f>] [--trace <f>]

退出码：0 正常关闭；3 = 启动失败（写发现文件被拒等）。
本脚本**只**起 localhost API，**绝不**触发任何校园门户认证。
"""
import json
import os
import sys
import threading
import time

# ---- 必须在 import 任何项目模块之前把 root 定死（constants 在 import 期读它）----
ROOT = None
for i, a in enumerate(sys.argv):
    if a == "--root" and i + 1 < len(sys.argv):
        ROOT = os.path.abspath(sys.argv[i + 1])
    elif a.startswith("--root="):
        ROOT = os.path.abspath(a.split("=", 1)[1])
if not ROOT and not any(a == "--src" or a.startswith("--src=") for a in sys.argv):
    print("need --root (or --src)", file=sys.stderr)
    raise SystemExit(2)
if ROOT:
    os.environ["CAMPUS_AUTOLOGIN_ROOT"] = ROOT

_HERE = os.path.dirname(os.path.abspath(__file__))
_SRC_OVERRIDE = None
for i, a in enumerate(sys.argv):
    if a == "--src" and i + 1 < len(sys.argv):
        _SRC_OVERRIDE = os.path.abspath(sys.argv[i + 1])
    elif a.startswith("--src="):
        _SRC_OVERRIDE = os.path.abspath(a.split("=", 1)[1])
_SRC = _SRC_OVERRIDE or os.path.abspath(os.path.join(_HERE, "..", "..", "src"))
sys.path.insert(0, _SRC)

T0 = time.perf_counter_ns()
T0_WALL = time.time()
MARKS = []


def _arg(name, default=None):
    for i, a in enumerate(sys.argv):
        if a == name and i + 1 < len(sys.argv):
            return sys.argv[i + 1]
        if a.startswith(name + "="):
            return a.split("=", 1)[1]
    return default


TRACE = _arg("--trace")
STOP_FILE = _arg("--stop-file")
PORT = int(_arg("--api-port", "0") or 0)


def mark(name, **kw):
    MARKS.append({"mark": name, "t_ns_rel": time.perf_counter_ns() - T0,
                  "t_wall": time.time(), **kw})


mark("process_start")

from api import server as _S            # noqa: E402
mark("import_done")

_orig_start = _S.ApiServer.start
_orig_claim = _S.claim_discovery
_orig_write = _S.write_json_atomic


def _start(self):
    mark("bind_enter")
    r = _orig_start(self)
    self._bind_ns = time.perf_counter_ns() - T0
    mark("bind_done", host=self.host, port=self.port,
         auto_picked=bool(self.auto_picked))
    return r


def _claim(srv):
    mark("claim_enter")
    ok = _orig_claim(srv)
    mark("claim_done", claimed=bool(ok), port=getattr(srv, "port", None))
    return ok


def _write(path, obj, **kw):
    mark("discovery_write_enter", path=path, port=obj.get("port"), pid=obj.get("pid"))
    _orig_write(path, obj, **kw)
    mark("discovery_write_done", path=path, port=obj.get("port"), pid=obj.get("pid"))


_S.ApiServer.start = _start
_S.claim_discovery = _claim
_S.write_json_atomic = _write
mark("instrument_ready")


def _watcher():
    """外部观察点：api.json 何时真正可见 + 端口何时真正可连（双时间戳）。"""
    import socket
    path = os.path.join(ROOT, "data", "api.json")
    api_seen = None
    port_seen = None
    port_seen_for = None
    deadline = time.time() + 60
    while time.time() < deadline:
        if api_seen is None and os.path.exists(path):
            api_seen = time.perf_counter_ns() - T0
            mark("api_json_visible")
        if port_seen is None and api_seen is not None:
            try:
                with open(path, encoding="utf-8") as fh:
                    p = int(json.load(fh).get("port") or 0)
            except Exception:                               # noqa: BLE001
                p = 0
            if p:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(0.05)
                try:
                    if s.connect_ex(("127.0.0.1", p)) == 0:
                        port_seen = time.perf_counter_ns() - T0
                        port_seen_for = p
                        mark("port_connectable", port=p)
                finally:
                    s.close()
        if api_seen is not None and port_seen is not None:
            break
        time.sleep(0.0005)
    return api_seen, port_seen, port_seen_for


_watcher_result = {}


def _watch_thread():
    api_seen, port_seen, p = _watcher()
    _watcher_result.update(api_seen_ns=api_seen, port_seen_ns=port_seen, port=p)


stop_ev = threading.Event()
if STOP_FILE:
    def _watch_stop():
        while not stop_ev.is_set():
            if os.path.exists(STOP_FILE):
                stop_ev.set()
                return
            time.sleep(0.05)
    threading.Thread(target=_watch_stop, daemon=True).start()

threading.Thread(target=_watch_thread, daemon=True).start()

rc = 0
err = ""
try:
    mark("serve_enter")
    _S.serve_forever(port=PORT, stop_event=stop_ev if STOP_FILE else None)
    mark("serve_returned")
except OSError as e:
    err = "OSError: %s" % e
    mark("serve_oserror", detail=str(e))
    rc = 3
except Exception as e:                                      # noqa: BLE001
    err = "%r" % e
    mark("serve_exception", detail=repr(e))
    rc = 3

mark("process_exit")

if TRACE:
    payload = {
        "root": ROOT,
        "pid": os.getpid(),
        "t0_wall": T0_WALL,
        "rc": rc,
        "error": err,
        "marks": MARKS,
        "watcher": _watcher_result,
    }
    try:
        with open(TRACE, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=1)
    except OSError:
        pass

print("@@RUNNER@@ " + json.dumps(
    {"pid": os.getpid(), "rc": rc, "error": err}, ensure_ascii=False))
sys.stdout.flush()
raise SystemExit(rc)
