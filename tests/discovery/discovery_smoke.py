# -*- coding: utf-8 -*-
r"""Campus Link · **Backend Discovery 稳定性复现**（隔离 Release Smoke）。

对应任务书：不是"再跑一遍冒烟"，而是把 "UI 找不到 Backend" 拆成
**可重复、可量化、可诊断**的 100+ 次场景，回答"到底是哪一类"。

## 隔离与安全

- 全程在 `%TEMP%\ca_discovery_smoke\` 下的临时 root 里跑，**绝不触碰**生产
   `data/`、生产计划任务、凭据库。
- 后端只跑 localhost API（`:mod:backend_runner` 调 `api.server.serve_forever`），
  **不发任何校园门户请求、不做认证**。
- UI 侧用**真实**生产代码（`ApiClient` + `ApiEndpointLocator`，见
  `ui/tool/discovery_probe.dart`），不重写发现逻辑。

## 场景

| 编号 | 场景 | 次数 |
|---|---|---|
| S1 | Cold Start（空 root，两边一起起） | N |
| S2 | Warm Start（root 里有**上次遗留的、指向死端口的** api.json + 残留 .tmp） | N |
| S3 | Backend Restart（A 硬杀 → api.json 变陈旧 → B 起） | N |
| S4 | UI First / Backend Later（**真退避策略 0/15/30/60**） | N |
| S5 | Backend First / UI Later | N |
| S6 | Windows Login / Task Startup（cwd=System32、无 CAMPUS_* 环境变量、src 副本） | N |
| T1 | bind/listen ↔ api.json publish **时序** | N |
| T2 | api.json **原子读**竞态（读×写并发） | 100 |
| T3 | 只读 `data/`（等价 Program Files 未授权）**权限失败模式** | 3 |

## 产物

`<out>/discovery-smoke.json`（全量）· `<out>/rows.jsonl`（逐次）· 控制台指标。

用法：
    python -B tests/discovery/discovery_smoke.py --backend <后端仓> --ui <UI 仓> \
        [--python <解释器>] [--dart <dart.exe>] [--n 20] [--out <目录>] [--only S1,...]
"""
import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
RUNNER = os.path.join(HERE, "backend_runner.py")

D_CODES = ["D1_ROOT_NOT_FOUND", "D2_API_JSON_NOT_FOUND", "D3_API_JSON_READ_FAILED",
           "D4_API_JSON_INVALID", "D5_STALE_DISCOVERY", "D6_ENDPOINT_UNREACHABLE",
           "D7_BACKEND_STARTING", "D8_API_READY"]


def now_ms():
    return int(time.time() * 1000)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def port_listening(port, timeout=0.15):
    s = socket.socket()
    s.settimeout(timeout)
    try:
        return s.connect_ex(("127.0.0.1", int(port))) == 0
    finally:
        s.close()


class Smoke(object):
    def __init__(self, backend, ui, python, dart, n, out, only):
        self.backend = os.path.abspath(backend)
        self.ui = os.path.abspath(ui)
        self.python = python
        self.dart = dart
        self.n = n
        self.out = os.path.abspath(out)
        self.only = only
        self.base = os.path.join(tempfile.gettempdir(), "ca_discovery_smoke")
        self.probe_dart = os.path.join(self.ui, "tool", "discovery_probe.dart")
        self.rows = []          # 逐次诊断行（JSONL）
        self.summary = {}       # 每场景汇总
        self.notes = []
        self._procs = []

    # ---------------------------------------------------------------- paths
    def new_root(self, name):
        root = os.path.join(self.base, "%s_%d" % (name, now_ms()))
        shutil.rmtree(root, ignore_errors=True)
        os.makedirs(root, exist_ok=True)
        return root

    def aj_path(self, root):
        return os.path.join(root, "data", "api.json")

    @staticmethod
    def _read_aj(root):
        try:
            with open(os.path.join(root, "data", "api.json"),
                      encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return None

    def log(self, msg):
        print("  · %s" % msg, flush=True)

    # ------------------------------------------------------------ processes
    def start_backend(self, root=None, trace=None, cwd=None, src=None,
                      clean_env=False, extra_env=None):
        cmd = [self.python, "-B", RUNNER]
        if root:
            cmd += ["--root", root]
        if src:
            cmd += ["--src", src]
        if trace:
            cmd += ["--trace", trace]
        # ⚠ stop 文件必须**每次唯一**：复用同名会让下一次启动立刻看到"停止信号"
        #   （实测踩到：第 2 轮刚起就被上一轮的 stop.flag 关掉 → 表现为"api.json
        #   一闪而过"，会被误判成 D7 竞态）。
        stop = os.path.join(self.base, "stop-%d.flag" % time.time_ns())
        if os.path.exists(stop):
            os.remove(stop)
        cmd += ["--stop-file", stop]
        env = dict(os.environ)
        for k in ("CAMPUS_AUTOLOGIN_ROOT", "CAMPUS_LINK_API_URL",
                  "CAMPUS_WATCH_INTERVAL", "CAMPUS_LOG_LEVEL"):
            env.pop(k, None)
        if extra_env:
            env.update(extra_env)
        p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True,
                             encoding="utf-8", errors="replace")
        p._stop_file = stop
        self._procs.append(p)
        return p

    def stop_backend(self, p, graceful=True, timeout=15):
        if p is None:
            return ""
        try:
            if graceful:
                try:
                    open(p._stop_file, "w").close()
                except OSError:
                    pass
                p.wait(timeout=timeout)
            else:
                p.kill()                      # 硬杀：不给任何清盘机会 = 模拟 crash
                p.wait(timeout=timeout)
        except Exception:                     # noqa: BLE001
            try:
                p.kill()
                p.wait(5)
            except Exception:                 # noqa: BLE001
                pass
        try:
            out = p.stdout.read() or ""
        except Exception:                     # noqa: BLE001
            out = ""
        return out

    def kill_all(self):
        for p in list(self._procs):
            try:
                if p.poll() is None:
                    p.kill()
                    p.wait(5)
            except Exception:                 # noqa: BLE001
                pass
        self._procs = []

    # ----------------------------------------------------------------- probe
    def probe(self, root, plan, timeout_ms=10000, backend_alive=False, label="",
              proc_timeout=None, retries=2):
        """跑一次真实 Dart 发现探针。返回 (结果字典, dart_pid, 起止 wall ms)。

        ⚠ `dart run` 在本沙箱里偶发"起来了但一个 attempt 都没产出"（JIT/管道
        资源竞争，与本项目代码无关）。这不是产品行为，但会让统计掺入假失败 ——
        所以**空结果自动重试**并把次数记进结果里，绝不悄悄吞掉。
        """
        tries = 0
        while True:
            data, pid, t0, t1 = self._probe_once(
                root, plan, timeout_ms, backend_alive, label, proc_timeout)
            if data.get("attempts") or tries >= retries:
                data["probe_tries"] = tries + 1
                return data, pid, t0, t1
            tries += 1
            time.sleep(0.4)

    def _probe_once(self, root, plan, timeout_ms, backend_alive, label,
                    proc_timeout=None):
        cmd = [self.dart, "run", self.probe_dart, root,
               "--plan=" + ",".join(str(x) for x in plan),
               "--timeout-ms=%d" % timeout_ms,
               "--backend-alive=%d" % (1 if backend_alive else 0),
               "--label=" + label]
        if proc_timeout is None:
            proc_timeout = int(sum(plan) * 1000) + len(plan) * (timeout_ms + 3000) + 60000
        t0 = now_ms()
        p = subprocess.Popen(cmd, cwd=self.ui, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True,
                             encoding="utf-8", errors="replace")
        try:
            out, err = p.communicate(timeout=proc_timeout)
        except subprocess.TimeoutExpired:
            p.kill()
            out, err = p.communicate()
        t1 = now_ms()
        data = None
        for line in (out or "").splitlines():
            if line.startswith("@@PROBE@@ "):
                try:
                    data = json.loads(line[len("@@PROBE@@ "):])
                except ValueError:
                    data = None
        if data is None:
            data = {"label": label, "root": root, "attempts": [],
                    "first_success_index": -1, "recovered": False,
                    "probe_error": (err or out or "")[-800:]}
        return data, p.pid, t0, t1

    def wait_api_json(self, root, timeout_s=40, want_diff_port=None):
        aj = self.aj_path(root)
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            try:
                with open(aj, encoding="utf-8") as fh:
                    d = json.load(fh)
                if int(d.get("port") or 0):
                    if want_diff_port is None or int(d["port"]) != int(want_diff_port):
                        return d
            except (OSError, ValueError):
                pass
            time.sleep(0.02)
        return None

    def wait_ready(self, root, timeout_s=40, not_before=None):
        """等"**本次实例**真的就绪"：api.json 存在、mtime ≥ not_before、端口在听。

        ⚠ `not_before` 是必需的：Warm/Stale 场景下 root 里**本来就有一个陈旧的**
        api.json，只按"文件存在 + 端口非 0"判定会立刻返回**旧实例**的端口，
        把"刚起的后端还没就绪"误报成"已就绪"（实测踩到，S2/S3 全红）。
        """
        aj = self.aj_path(root)
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            try:
                mtime = os.path.getmtime(aj)
                with open(aj, encoding="utf-8") as fh:
                    d = json.load(fh)
                port = int(d.get("port") or 0)
            except (OSError, ValueError):
                mtime, d, port = 0, None, 0
            if d and port and (not_before is None or mtime >= not_before):
                if port_listening(port):
                    return d
            time.sleep(0.02)
        return None

    # ------------------------------------------------------------- scenarios
    def scenario(self, sid, fn):
        if self.only and sid.split()[0] not in self.only:
            self.log("跳过 %s（--only）" % sid)
            return
        print("\n=== %s ===" % sid, flush=True)
        t0 = time.time()
        fn()
        self.log("%s 用时 %.1fs" % (sid, time.time() - t0))

    def _record(self, row):
        self.rows.append(row)

    def _slot(self, sid):
        """统一的统计槽（**唯一**构造点，字段齐全 —— 别处只用 setdefault(sid, {})
        会造出缺键的槽，report() 直接 KeyError，已踩）。"""
        return self.summary.setdefault(sid, {"n": 0, "pass": 0, "fail": 0,
                                             "d_codes": {}, "latencies_ms": [],
                                             "details": []})

    def _tally(self, sid, key, ok, note=""):
        s = self._slot(sid)
        s["n"] += 1
        s["pass" if ok else "fail"] += 1
        if not ok:
            s["details"].append(note)

    def _count_d(self, sid, code):
        s = self._slot(sid)
        s["d_codes"][code] = s["d_codes"].get(code, 0) + 1

    # ---- S1 Cold Start ----
    def s1_cold(self):
        for i in range(self.n):
            root = self.new_root("s1")
            trace = os.path.join(root, "runner-trace.json")
            t_launch = now_ms()
            t_ref = time.time()
            p = self.start_backend(root=root, trace=trace)
            aj = self.wait_ready(root, 40, not_before=t_ref)
            t_ready = now_ms()
            if not aj:
                out = self.stop_backend(p, graceful=False)
                self._record({"sid": "S1", "i": i, "root": root,
                              "d_code": "READY_TIMEOUT",
                              "runner_output": out[-1500:]})
                self._tally("S1 Cold Start", "ready", False, "api.json 未在 40s 内就绪")
                continue
            probe, dpid, pt0, pt1 = self.probe(
                root, [0], backend_alive=True, label="S1#%d" % i)
            row = self._mk_row("S1", i, root, p.pid, dpid, aj, probe, t_launch, t_ready)
            row["cold_publish_ms"] = t_ready - t_launch
            row["runner_trace"] = trace
            self._record(row)
            ok = probe.get("recovered") and probe["attempts"][0]["d_code"] == "D8_API_READY"
            self._count_d("S1 Cold Start", row["d_code"])
            self._tally("S1 Cold Start", "discovery", ok, row.get("fail_reason", ""))
            self.stop_backend(p, graceful=True)
            print("    #%-3d %-22s port=%-6s publish=%sms ok=%s"
                  % (i, row["d_code"], aj["port"], t_ready - t_launch, bool(ok)),
                  flush=True)

    # ---- S2 Warm Start（陈旧 api.json + 残留 .tmp）----
    def s2_warm(self):
        for i in range(self.n):
            root = self.new_root("s2")
            os.makedirs(os.path.join(root, "data"), exist_ok=True)
            stale_port = free_port()
            self._seed_api_json(root, {
                "pid": 999999, "port": stale_port,
                "started_at": int(time.time()) - 86400,
                "address": "127.0.0.1", "prefix": "/api/", "auto_picked": True})
            tmp_leak = os.path.join(
                root, "data", "api.json.999999.1234.tmp")
            with open(tmp_leak, "w", encoding="utf-8") as fh:
                fh.write('{"pid": 999999, "port": ')     # 半截垃圾，模拟崩溃残留
            trace = os.path.join(root, "runner-trace.json")
            t_ref = time.time()
            p = self.start_backend(root=root, trace=trace)
            aj = self.wait_ready(root, 40, not_before=t_ref)
            t_ready = now_ms()
            if not aj:
                out = self.stop_backend(p, graceful=False)
                self._record({"sid": "S2", "i": i, "root": root,
                              "d_code": "READY_TIMEOUT",
                              "seeded_stale_port": stale_port,
                              "api_json_now": (self._read_aj(root) or None),
                              "runner_output": out[-1500:]})
                self._tally("S2 Warm Start", "ready", False, "陈旧 api.json 存在但新实例未就绪")
                continue
            probe, dpid, pt0, pt1 = self.probe(
                root, [0, 0.3, 1], backend_alive=True, label="S2#%d" % i)
            row = self._mk_row("S2", i, root, p.pid, dpid, aj, probe, 0, t_ready)
            row["seeded_stale_port"] = stale_port
            row["port_changed"] = int(aj["port"]) != int(stale_port)
            row["stale_tmp_leaked"] = os.path.exists(tmp_leak)
            self._record(row)
            ok = probe.get("recovered") and row["d_code"] == "D8_API_READY"
            self._count_d("S2 Warm Start", row["d_code"])
            self._tally("S2 Warm Start", "discovery", ok, row.get("fail_reason", ""))
            self.stop_backend(p, graceful=True)
            print("    #%-3d %-22s stale=%s new=%s changed=%s ok=%s"
                  % (i, row["d_code"], stale_port, aj["port"],
                     row["port_changed"], bool(ok)), flush=True)

    # ---- S3 Backend Restart ----
    def s3_restart(self):
        for i in range(self.n):
            root = self.new_root("s3")
            traceA = os.path.join(root, "traceA.json")
            t_refA = time.time()
            A = self.start_backend(root=root, trace=traceA)
            ajA = self.wait_ready(root, 40, not_before=t_refA)
            if not ajA:
                self._tally("S3 Restart", "A", False, "A 未就绪")
                self.stop_backend(A, graceful=False)
                continue
            probeA, dpidA, _, _ = self.probe(root, [0], backend_alive=True,
                                             label="S3A#%d" % i)
            okA = probeA.get("recovered")
            # 硬杀 A（不给 clear_discovery 机会）= 真实 crash 形态
            self.stop_backend(A, graceful=False)
            time.sleep(0.2)
            stale_exists = os.path.exists(self.aj_path(root))
            # A 死后立刻探一次：此时 api.json 是陈旧的（D5/D6）
            probe_stale, dpidS, _, _ = self.probe(
                root, [0], timeout_ms=3000, backend_alive=False,
                label="S3-stale#%d" % i)
            stale_code = (probe_stale["attempts"][0]["d_code"]
                          if probe_stale["attempts"] else "NO_ATTEMPT")
            traceB = os.path.join(root, "traceB.json")
            t_refB = time.time()
            pB = self.start_backend(root=root, trace=traceB)
            ajB = self.wait_ready(root, 40, not_before=t_refB)
            t_readyB = now_ms()
            if not ajB:
                self._tally("S3 Restart", "B", False, "B 未就绪")
                self.stop_backend(pB, graceful=False)
                continue
            probeB, dpidB, _, _ = self.probe(
                root, [0, 0.3, 1, 2, 3], backend_alive=True, label="S3B#%d" % i)
            first_ok_t = None
            if probeB.get("recovered"):
                first_ok_t = probeB["attempts"][probeB["first_success_index"]]["t_wall_ms"]
            row = {
                "sid": "S3", "i": i, "root": root,
                "old_pid": ajA.get("pid"), "old_port": ajA.get("port"),
                "new_pid": ajB.get("pid"), "new_port": ajB.get("port"),
                "probe_a_ok": bool(okA),
                "stale_file_left_after_kill": stale_exists,
                "stale_probe_code": stale_code,
                "probe_b_ok": bool(probeB.get("recovered")),
                "b_first_success_d_code": (
                    probeB["attempts"][probeB["first_success_index"]]["d_code"]
                    if probeB.get("recovered") else (
                        probeB["attempts"][0]["d_code"] if probeB["attempts"] else None)),
                "reconnect_ms": (first_ok_t - t_readyB) if first_ok_t else None,
                "a_attempt": probeA["attempts"][0] if probeA["attempts"] else None,
                "stale_attempt": probe_stale["attempts"][0] if probe_stale["attempts"] else None,
                "b_attempts": probeB["attempts"],
                "b_probe_error": probeB.get("probe_error", ""),
                "b_probe_tries": probeB.get("probe_tries"),
                "stale_probe_error": probe_stale.get("probe_error", ""),
                "ui_pid": dpidB,
            }
            self._record(row)
            self._count_d("S3 Restart", row["b_first_success_d_code"] or "NONE")
            if row["reconnect_ms"] is not None:
                self._slot("S3 Restart")["latencies_ms"].append(
                    row["reconnect_ms"])
            ok = bool(okA) and bool(probeB.get("recovered"))
            self._tally("S3 Restart", "restart", ok,
                        "stale_code=%s" % stale_code)
            self.stop_backend(pB, graceful=True)
            print("    #%-3d A %s:%s → 杀 → stale=%s → B %s:%s reconnect=%sms ok=%s"
                  % (i, ajA.get("pid"), ajA.get("port"), stale_code,
                     ajB.get("pid"), ajB.get("port"), row["reconnect_ms"], bool(ok)),
                  flush=True)

    # ---- S4 UI First / Backend Later（真退避 0/15/30/60）----
    def s4_ui_first(self):
        plan = [0, 15, 30, 60]
        for i in range(self.n):
            root = self.new_root("s4")
            res = {}

            def _run_probe():
                # probe 返回四元组；这里只留结果字典与 UI(dart) 进程号
                data, dpid, _, _ = self.probe(
                    root, plan, timeout_ms=8000, backend_alive=False,
                    label="S4#%d" % i,
                    proc_timeout=int(sum(plan) * 1000 + 4 * 11000 + 60000))
                res["probe"] = data
                res["ui_pid"] = dpid

            th = threading.Thread(target=_run_probe)
            th.start()
            time.sleep(1.5)                       # UI 先起，后端晚 1.5s（开机真实竞态）
            t_ref = time.time()
            p = self.start_backend(root=root)
            aj = self.wait_ready(root, 40, not_before=t_ref)
            t_ready = now_ms()
            th.join()
            probe = res.get("probe") or {}
            if not aj or not probe:
                self._tally("S4 UI First", "recovery", False, "ready=%s" % bool(aj))
                self.stop_backend(p, graceful=False)
                continue
            first_ok = probe.get("first_success_index", -1) >= 0
            rec_ms = None
            if first_ok:
                rec_ms = probe["attempts"][probe["first_success_index"]]["t_wall_ms"] - t_ready
                self._slot("S4 UI First")["latencies_ms"].append(rec_ms)
            codes = [a["d_code"] for a in probe.get("attempts", [])]
            row = {
                "sid": "S4", "i": i, "root": root, "backend_pid": p.pid,
                "ui_pid": res.get("ui_pid"), "plan": plan,
                "attempt_codes": codes,
                "first_success_index": probe.get("first_success_index"),
                "recovered": bool(first_ok),
                "recovery_ms_after_backend_ready": rec_ms,
                "attempts": probe.get("attempts", []),
            }
            self._record(row)
            self._count_d("S4 UI First", codes[-1] if codes else "NONE")
            self._tally("S4 UI First", "recovery", bool(first_ok),
                        "codes=%s" % codes)
            self.stop_backend(p, graceful=True)
            print("    #%-3d 尝试码=%-34s 恢复=%sms recovered=%s"
                  % (i, ",".join(codes), rec_ms, bool(first_ok)), flush=True)

    # ---- S7 UI First（**短启动窗口** = 本次修复的目标形态）----
    def s7_ui_first_short(self):
        """UI 先起、后端晚 1.5 s 起，但用**启动窗口的短步进**重试。

        与 S4 的**唯一差别是重试节奏**：S4 用生产既有的 15/30/60 退避，
        S7 用修复新增的启动窗口步进。两条数据一比，就把"首屏挂多久"量化了。
        """
        # ⚠ 探针把 plan[i] 当作**累计**目标秒数（不是增量）：
        #   这里覆盖到 3.0 s，确保跨过"后端 1.5 s 才起 + 约 0.45 s 落盘"。
        plan = [0, 0.15, 0.3, 0.5, 0.8, 1.2, 1.6, 2.0, 2.5, 3.0]
        for i in range(self.n):
            root = self.new_root("s7")
            res = {}

            def _run_probe(root=root, i=i, res=res):
                data, dpid, _, _ = self.probe(
                    root, plan, timeout_ms=8000, backend_alive=False,
                    label="S7#%d" % i,
                    proc_timeout=int(sum(plan) * 1000) + 6 * 11000 + 60000)
                res["probe"] = data
                res["ui_pid"] = dpid

            th = threading.Thread(target=_run_probe)
            th.start()
            time.sleep(1.5)
            t_ref = time.time()
            p = self.start_backend(root=root)
            aj = self.wait_ready(root, 40, not_before=t_ref)
            t_ready = now_ms()
            th.join()
            probe = res.get("probe") or {}
            if not aj or not probe:
                self._tally("S7 UI First (short)", "recovery", False,
                            "ready=%s probe=%s" % (bool(aj), bool(probe)))
                self.stop_backend(p, graceful=False)
                continue
            first_ok = probe.get("first_success_index", -1) >= 0
            rec_ms = None
            if first_ok:
                rec_ms = (probe["attempts"][probe["first_success_index"]]
                          ["t_wall_ms"] - t_ready)
                self._slot("S7 UI First (short)")["latencies_ms"].append(rec_ms)
            codes = [a["d_code"] for a in probe.get("attempts", [])]
            row = {"sid": "S7", "i": i, "root": root, "backend_pid": p.pid,
                   "ui_pid": res.get("ui_pid"), "plan": plan,
                   "attempt_codes": codes,
                   "first_success_index": probe.get("first_success_index"),
                   "recovered": bool(first_ok),
                   "recovery_ms_after_backend_ready": rec_ms,
                   "attempts": probe.get("attempts", [])}
            self._record(row)
            self._count_d("S7 UI First (short)",
                          codes[-1] if codes else "NONE")
            self._tally("S7 UI First (short)", "recovery", bool(first_ok),
                        "codes=%s" % codes)
            self.stop_backend(p, graceful=True)
            print("    #%-3d 尝试码=%-40s 恢复=%sms recovered=%s"
                  % (i, ",".join(codes), rec_ms, bool(first_ok)), flush=True)

    # ---- S5 Backend First / UI Later ----
    def s5_backend_first(self):
        for i in range(self.n):
            root = self.new_root("s5")
            t_ref = time.time()
            p = self.start_backend(root=root)
            aj = self.wait_ready(root, 40, not_before=t_ref)
            t_ready = now_ms()
            if not aj:
                self._tally("S5 Backend First", "ready", False, "后端未就绪")
                self.stop_backend(p, graceful=False)
                continue
            probe, dpid, _, _ = self.probe(root, [0], backend_alive=True,
                                           label="S5#%d" % i)
            ok = probe.get("recovered")
            code = probe["attempts"][0]["d_code"] if probe["attempts"] else "NO_ATTEMPT"
            row = {"sid": "S5", "i": i, "root": root, "backend_pid": p.pid,
                   "ui_pid": dpid, "api_json": aj, "d_code": code,
                   "ok": bool(ok), "attempt": probe["attempts"][0]
                   if probe["attempts"] else None}
            self._record(row)
            self._count_d("S5 Backend First", code)
            self._tally("S5 Backend First", "discovery", bool(ok), code)
            self.stop_backend(p, graceful=True)
            print("    #%-3d %-22s port=%-6s ok=%s" % (i, code, aj["port"], bool(ok)),
                  flush=True)

    # ---- S6 Windows Login / Task Startup ----
    def s6_task_startup(self):
        app = os.path.join(self.base, "taskapp")
        shutil.rmtree(app, ignore_errors=True)
        os.makedirs(app)
        shutil.copytree(os.path.join(self.backend, "src"),
                        os.path.join(app, "src"),
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        sys32 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
        sys32_leak = os.path.join(sys32, "data", "api.json")
        for i in range(self.n):
            # 每次清掉副本的 data（等价"未登录自动运行"的全新会话）
            shutil.rmtree(os.path.join(app, "data"), ignore_errors=True)
            t_ref = time.time()
            p = self.start_backend(src=os.path.join(app, "src"), cwd=sys32,
                                   clean_env=True)
            aj = self.wait_ready(app, 40, not_before=t_ref)
            t_ready = now_ms()
            if not aj:
                out = self.stop_backend(p, graceful=False)
                self._record({"sid": "S6", "i": i, "app_root": app, "cwd": sys32,
                              "d_code": "READY_TIMEOUT",
                              "runner_output": out[-1500:]})
                self._tally("S6 Task Startup", "ready", False,
                            "cwd=System32 下未就绪")
                continue
            probe, dpid, _, _ = self.probe(app, [0], backend_alive=True,
                                           label="S6#%d" % i)
            ok = probe.get("recovered")
            code = probe["attempts"][0]["d_code"] if probe["attempts"] else "NO_ATTEMPT"
            leak = os.path.exists(sys32_leak)
            app_ok = os.path.exists(self.aj_path(app))
            row = {"sid": "S6", "i": i, "app_root": app, "cwd": sys32,
                   "backend_pid": p.pid, "ui_pid": dpid, "api_json": aj,
                   "api_json_in_app_data": app_ok,
                   "api_json_leaked_to_system32": leak,
                   "d_code": code, "ok": bool(ok),
                   "attempt": probe["attempts"][0] if probe["attempts"] else None}
            self._record(row)
            self._count_d("S6 Task Startup", code)
            self._tally("S6 Task Startup", "discovery", bool(ok) and not leak,
                        "leak=%s" % leak)
            self.stop_backend(p, graceful=True)
            print("    #%-3d %-22s app/data=%s system32_leak=%s ok=%s"
                  % (i, code, app_ok, leak, bool(ok)), flush=True)

    # ---- T4 重复后端 / 发现文件所有权（验收项 "Duplicate Backend = 0"）----
    def t4_duplicate_backend(self):
        import http.server as _httpserver

        class _Other(_httpserver.BaseHTTPRequestHandler):
            """一个"别的服务"：`GET /api/` 回合法 JSON，但自述名不是本后端。"""

            def do_GET(self):                                  # noqa: N802
                body = json.dumps({"ok": True, "name": "some-other-service",
                                   "prefix": "/api/"}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):                         # noqa: A003
                pass

        for i in range(self.n):
            root = self.new_root("t4")
            t_refA = time.time()
            A = self.start_backend(root=root)
            ajA = self.wait_ready(root, 40, not_before=t_refA)
            if not ajA:
                self._tally("T4 Duplicate", "A", False, "A 未就绪")
                self.stop_backend(A, graceful=False)
                continue

            # ---- 4a：第二个后端必须拒绝，且**不许**改写发现文件 ----
            self.start_backend(root=root)
            B = self._procs[-1]
            rcB, outB = self._wait_exit(B, 40)
            self._forget(B)
            aj_after = self._read_aj(root) or {}
            refused = rcB is not None and rcB != 0
            unchanged = int(aj_after.get("port") or 0) == int(ajA["port"])
            alive = port_listening(ajA["port"])
            self._record({"sid": "T4", "i": i, "part": "4a",
                          "rc_b": rcB, "out_b": outB[-500:],
                          "port_a": ajA["port"], "port_after": aj_after.get("port"),
                          "ok": refused and unchanged and alive})
            self._tally("T4 Duplicate", "4a", refused and unchanged and alive,
                        "rc=%s unchanged=%s alive=%s" % (rcB, unchanged, alive))
            print("    4a#%-3d 第二后端 rc=%-4s 发现文件未改写=%s A 仍在听=%s"
                  % (i, rcB, unchanged, alive), flush=True)

            # ---- 4b-1：旧端口被"哑"进程占住（不应答）→ 保守拒绝（不许静默换端口）----
            decoy = socket.socket()
            decoy.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            decoy.bind(("127.0.0.1", 0))
            decoy.listen(4)
            dp = decoy.getsockname()[1]
            self._seed_api_json(root, {
                "pid": 987654, "port": dp, "started_at": 1,
                "address": "127.0.0.1", "prefix": "/api/", "auto_picked": True})
            self.start_backend(root=root)
            C = self._procs[-1]
            rcC, outC = self._wait_exit(C, 40)
            self._forget(C)
            ajC = self._read_aj(root) or {}
            conservative = (rcC is not None and rcC != 0
                            and int(ajC.get("port") or 0) == dp)
            self._record({"sid": "T4", "i": i, "part": "4b1", "rc_c": rcC,
                          "out_c": outC[-500:], "decoy_port": dp,
                          "port_after": ajC.get("port"), "ok": conservative})
            self._tally("T4 Duplicate", "4b1", conservative,
                        "rc=%s port_after=%s" % (rcC, ajC.get("port")))
            print("    4b1#%-2d 哑占用端口=%s → 后端 rc=%-4s 发现文件未被改写=%s"
                  % (i, dp, rcC, conservative), flush=True)
            decoy.close()

            # ---- 4b-2：旧端口被**别的 HTTP 服务**占住 → 必须照常启动 ----
            other = _httpserver.ThreadingHTTPServer(("127.0.0.1", 0), _Other)
            op = other.server_address[1]
            threading.Thread(target=other.serve_forever, kwargs={"poll_interval": 0.05},
                             daemon=True).start()
            self._seed_api_json(root, {
                "pid": 111111, "port": op, "started_at": 1,
                "address": "127.0.0.1", "prefix": "/api/", "auto_picked": True})
            t_refD = time.time()
            D = self.start_backend(root=root)
            ajD = self.wait_ready(root, 40, not_before=t_refD)
            probe = None
            recovered = False
            if ajD:
                probe, _, _, _ = self.probe(root, [0], backend_alive=True,
                                            label="T4b2#%d" % i)
                recovered = bool(probe.get("recovered"))
            ok = bool(ajD) and int(ajD["port"]) != op and recovered
            self._record({"sid": "T4", "i": i, "part": "4b2", "other_port": op,
                          "new": ajD, "recovered": recovered, "ok": ok})
            self._tally("T4 Duplicate", "4b2", ok,
                        "other=%s new=%s recovered=%s" % (op, ajD, recovered))
            print("    4b2#%-2d 他人 HTTP 占端口=%s → 本后端新端口=%s 发现成功=%s"
                  % (i, op, ajD and ajD.get("port"), recovered), flush=True)
            try:
                other.shutdown()
                other.server_close()
            except Exception:                                  # noqa: BLE001
                pass
            if ajD:
                self.stop_backend(D, graceful=True)

            self.stop_backend(A, graceful=False)

    def _wait_exit(self, p, timeout):
        """等进程结束，返回 (rc, 输出)。超时则杀掉并返回 rc=None。"""
        try:
            out, _ = p.communicate(timeout=timeout)
            return p.returncode, out or ""
        except subprocess.TimeoutExpired:
            try:
                p.kill()
            except Exception:                                  # noqa: BLE001
                pass
            try:
                out, _ = p.communicate(timeout=10)
            except Exception:                                  # noqa: BLE001
                out = ""
            return None, out or ""

    def _forget(self, p):
        try:
            self._procs.remove(p)
        except ValueError:
            pass

    # ---- T1 时序：bind/listen ↔ api.json publish ----
    def t1_ordering(self):
        bad = 0
        for i in range(self.n):
            root = self.new_root("t1")
            trace = os.path.join(root, "trace.json")
            t_ref = time.time()
            p = self.start_backend(root=root, trace=trace)
            aj = self.wait_ready(root, 40, not_before=t_ref)
            self.stop_backend(p, graceful=True)
            try:
                with open(trace, encoding="utf-8") as fh:
                    t = json.load(fh)
            except (OSError, ValueError):
                self._tally("T1 Ordering", "trace", False, "trace 不可读")
                continue
            m = {x["mark"]: x for x in t["marks"]}
            bind = m.get("bind_done", {}).get("t_ns_rel")
            # ⚠ 判据只能用 discovery_write_enter，**不能**用 discovery_write_done：
            #   done 是写线程自己回填的时间戳，可能在观察线程已经看到文件之后才被
            #   记上（跨线程调度）→ 用它做 `write <= visible` 会误报失败（实测 2/20）。
            wr = m.get("discovery_write_enter", {}).get("t_ns_rel")
            wr_done = m.get("discovery_write_done", {}).get("t_ns_rel")
            vis = m.get("api_json_visible", {}).get("t_ns_rel")
            connectable = m.get("port_connectable", {}).get("t_ns_rel")
            ok = (bind is not None and wr is not None and vis is not None
                  and bind < wr <= vis)
            if not ok:
                bad += 1
            row = {"sid": "T1", "i": i, "bind_ns": bind,
                   "write_enter_ns": wr, "write_done_ns": wr_done,
                   "api_json_visible_ns": vis, "port_connectable_ns": connectable,
                   "bind_before_write": (bind is not None and wr is not None
                                         and bind < wr),
                   "write_before_visible": (wr is not None and vis is not None
                                            and wr <= vis),
                   "ok": ok, "api_json": aj}
            self._record(row)
            self._tally("T1 Ordering", "order", ok,
                        "bind=%s write=%s vis=%s" % (bind, wr, vis))
        self._slot("T1 Ordering")["violations"] = bad

    # ---- T2 api.json 原子读竞态 ----
    def t2_atomic_read(self, iterations=100):
        """并发读×写。**断言的是产品属性，不是 OS 行为**。

        这里有两个"读者"，别把它们的失败混为一谈：

        * **裸读者**（`open()` + `json.load`，不做任何重试）：它撞到的
          `PermissionError` 是 **Windows 的 `os.replace` 语义**——替换进行的瞬间
          读方会被拒绝。这是**要复现的隐患本身**，所以**只报不判**。
        * **重试读者**：复刻生产 UI 读路径的重试预算（0/15/35/70/120 ms）。
          产品属性是"它必须 0 失败"。

        另外两条产品属性：
        * **撕裂 = 0**：读方永远只能看到"完整的旧文件或完整的新文件"
          （写者换配对写，读到混合配对即为撕裂）；
        * **真实 `write_json_atomic` 0 失败**（它自带 6 次 PermissionError 重试）。

        ⚠ 生产读路径的真身是 Dart 的 `parseDiscoveryFileAsync`，它的 0 失败
        由 UI 仓 `tool/discovery_selftest.dart` 第 7 节直接验证（35 万次读）。
        这里用 Python 复刻同预算，是**交叉核对**，不是替代。
        """
        root = self.new_root("t2")
        os.makedirs(os.path.join(root, "data"), exist_ok=True)
        aj = self.aj_path(root)
        sys.path.insert(0, os.path.join(self.backend, "src"))
        from core import atomic as ATOMIC                 # noqa: E402

        raw_rejections = []
        retry_failures = []
        tears = []
        reads = [0]
        stop = threading.Event()
        retry_delays = (0, 15, 35, 70, 120)               # 与 Dart 侧同预算

        def raw_reader():
            while not stop.is_set():
                try:
                    with open(aj, encoding="utf-8") as fh:
                        d = json.load(fh)
                    reads[0] += 1
                    if (d.get("pid"), d.get("port")) not in PAIRS:
                        tears.append(dict(d))
                except FileNotFoundError:
                    pass                                  # 首次写入之前
                except (OSError, ValueError) as e:
                    raw_rejections.append("%r" % e)
                time.sleep(0.0005)

        def retry_reader():
            while not stop.is_set():
                last = None
                for ms in retry_delays:
                    if ms:
                        time.sleep(ms / 1000.0)
                    try:
                        with open(aj, encoding="utf-8") as fh:
                            d = json.load(fh)
                        reads[0] += 1
                        if (d.get("pid"), d.get("port")) not in PAIRS:
                            tears.append(dict(d))
                        last = None
                        break
                    except FileNotFoundError:
                        last = None
                        break                             # 还没写过，正常
                    except (OSError, ValueError) as e:
                        last = "%r" % e
                if last is not None:
                    retry_failures.append(last)
                time.sleep(0.0005)

        threads = [threading.Thread(target=raw_reader, daemon=True),
                   threading.Thread(target=retry_reader, daemon=True)]
        for t in threads:
            t.start()
        PAIRS.clear()
        write_failures = []
        for i in range(iterations):
            pair = (1000 + (i % 2), 20000 + (i % 2))   # 交替两种配对 → 探撕裂
            PAIRS.add(pair)
            try:
                ATOMIC.write_json_atomic(aj, {
                    "pid": pair[0], "port": pair[1],
                    "started_at": int(time.time()),
                    "address": "127.0.0.1", "prefix": "/api/",
                    "auto_picked": True})
            except OSError as e:
                write_failures.append("%r" % e)
        time.sleep(0.2)
        stop.set()
        for t in threads:
            t.join(timeout=5)

        ok = (not tears) and (not retry_failures) and (not write_failures)
        row = {"sid": "T2", "iterations": iterations, "reads": reads[0],
               "torn_reads": len(tears),
               "raw_read_rejections": len(raw_rejections),
               "retry_read_failures": len(retry_failures),
               "write_failures": len(write_failures),
               "raw_samples": raw_rejections[:5], "tear_samples": tears[:5],
               "write_samples": write_failures[:5],
               "ok": ok}
        self._record(row)
        self._tally("T2 Atomic Read", "atomic", ok,
                    "reads=%d 裸读被拒=%d（OS 行为，仅报） 重试读失败=%d 撕裂=%d "
                    "写失败=%d" % (reads[0], len(raw_rejections),
                                   len(retry_failures), len(tears),
                                   len(write_failures)))

    # ---- T3 只读 data/（Program Files 未授权）----
    def t3_readonly_data(self):
        app = os.path.join(self.base, "appf")
        shutil.rmtree(app, ignore_errors=True)
        os.makedirs(app)
        shutil.copytree(os.path.join(self.backend, "src"),
                        os.path.join(app, "src"),
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        data = os.path.join(app, "data")
        os.makedirs(data, exist_ok=True)
        user = os.environ.get("USERNAME", "")
        deny_ok = self._icacls(data, ["/deny", "%s:(OI)(CI)W" % user])
        self.log("icacls deny W on data: %s" % deny_ok)
        try:
            trace = os.path.join(app, "trace.json")
            p = self.start_backend(src=os.path.join(app, "src"), cwd=app,
                                   trace=trace, extra_env={"CAMPUS_AUTOLOGIN_ROOT": app})
            time.sleep(6)
            stopped = p.poll() is not None
            aj_exists = os.path.exists(self.aj_path(app))
            probe, dpid, _, _ = self.probe(app, [0], timeout_ms=3000,
                                           backend_alive=not stopped,
                                           label="T3")
            code = probe["attempts"][0]["d_code"] if probe["attempts"] else "NO_ATTEMPT"
            missing_probe, _, _, _ = self.probe(app, [0], timeout_ms=3000,
                                                label="T3b")
            del missing_probe
            trace_data = {}
            try:
                with open(trace, encoding="utf-8") as fh:
                    trace_data = json.load(fh)
            except (OSError, ValueError):
                pass
            row = {"sid": "T3", "deny_applied": deny_ok, "api_json_created": aj_exists,
                   "runner_exited": stopped, "runner_rc": trace_data.get("rc"),
                   "runner_error": trace_data.get("error"),
                   "probe_d_code": code,
                   "probe_message": (probe["attempts"][0]["error_message"]
                                     if probe["attempts"] else ""),
                   "ok": (not aj_exists) and stopped and bool(trace_data.get("error"))}
            self._record(row)
            self._tally("T3 Readonly data", "perm", row["ok"],
                        "rc=%s err=%s" % (trace_data.get("rc"),
                                          (trace_data.get("error") or "")[:80]))
            print("    api.json 生成=%s / 后端退出=%s rc=%s / UI 看到=%s"
                  % (aj_exists, stopped, trace_data.get("rc"), code), flush=True)
            self.stop_backend(p, graceful=False)
        finally:
            self._icacls(data, ["/remove:d", user])
            shutil.rmtree(app, ignore_errors=True)

    @staticmethod
    def _icacls(path, args):
        try:
            r = subprocess.run(["icacls", path] + args, capture_output=True,
                               text=True, encoding="utf-8", errors="replace",
                               timeout=60)
            return r.returncode == 0
        except Exception:                                 # noqa: BLE001
            return False

    # ------------------------------------------------------------- helpers
    def _seed_api_json(self, root, payload):
        p = self.aj_path(root)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".seed.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        os.replace(tmp, p)

    def _mk_row(self, sid, i, root, backend_pid, ui_pid, aj, probe, t_launch, t_ready):
        att = probe["attempts"][0] if probe["attempts"] else None
        return {
            "sid": sid, "i": i, "root": root,
            "backend_pid": backend_pid, "ui_pid": ui_pid,
            "backend_ready_ms": t_ready,
            "api_json": {"pid": aj.get("pid"), "port": aj.get("port"),
                         "started_at": aj.get("started_at"),
                         "address": aj.get("address"), "prefix": aj.get("prefix")},
            "api_json_port_listening": port_listening(aj["port"]),
            "d_code": att["d_code"] if att else "NO_ATTEMPT",
            "ok": bool(probe.get("recovered")),
            "fail_reason": (att or {}).get("error_message", ""),
            "attempt": att,
        }

    # ------------------------------------------------------------------ run
    def run(self):
        os.makedirs(self.out, exist_ok=True)
        shutil.rmtree(self.base, ignore_errors=True)
        os.makedirs(self.base, exist_ok=True)
        scenarios = [
            ("S1 Cold Start", self.s1_cold),
            ("S2 Warm Start", self.s2_warm),
            ("S3 Restart", self.s3_restart),
            ("S4 UI First", self.s4_ui_first),
            ("S5 Backend First", self.s5_backend_first),
            ("S7 UI First (short)", self.s7_ui_first_short),
            ("S6 Task Startup", self.s6_task_startup),
            ("T1 Ordering", self.t1_ordering),
            ("T2 Atomic Read", self.t2_atomic_read),
            ("T3 Readonly data", self.t3_readonly_data),
            ("T4 Duplicate", self.t4_duplicate_backend),
        ]
        for sid, fn in scenarios:
            try:
                self.scenario(sid, fn)
            except Exception as e:                        # noqa: BLE001
                import traceback
                self.notes.append("场景 %s 异常：%r\n%s" % (sid, e, traceback.format_exc()))
                print("  !! 场景 %s 异常：%r" % (sid, e), flush=True)
            self.kill_all()
        self.write_artifacts()

    def write_artifacts(self):
        with open(os.path.join(self.out, "rows.jsonl"), "w", encoding="utf-8") as fh:
            for r in self.rows:
                fh.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
        payload = {"summary": self.summary, "notes": self.notes,
                   "n_per_scenario": self.n, "base": self.base}
        with open(os.path.join(self.out, "discovery-smoke.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2, default=str)
        self.report()

    def report(self):
        print("\n===== DISCOVERY SMOKE =====")
        for sid in sorted(self.summary):
            s = self.summary[sid]
            lat = s.get("latencies_ms") or []
            extra = ""
            if lat:
                extra = " 延迟 min/avg/max=%d/%d/%d ms" % (
                    min(lat), sum(lat) // len(lat), max(lat))
            print("  %-18s n=%-4d pass=%-4d fail=%-3d %s%s"
                  % (sid, s.get("n", 0), s.get("pass", 0), s.get("fail", 0),
                     json.dumps(s.get("d_codes", {}), ensure_ascii=False), extra))
            for d in s.get("details", [])[:5]:
                print("      ! %s" % d)
        if self.notes:
            print("\n  异常/注记：")
            for n in self.notes:
                print("   - %s" % n.splitlines()[0])
        print("  产物：%s" % self.out)


# 供 T2 撕裂判据用（写者写入的 (pid, port) 合法配对集合）
PAIRS = set()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", required=True)
    ap.add_argument("--ui", required=True)
    ap.add_argument("--python", default="")
    ap.add_argument("--dart", default=r"D:\flutter\bin\cache\dart-sdk\bin\dart.exe")
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--out", default="")
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    python = args.python or os.path.join(os.path.abspath(args.backend),
                                         ".venv", "Scripts", "python.exe")
    out = args.out or os.path.join(os.path.abspath(args.backend),
                                  "evidence", "discovery-stability")
    s = Smoke(args.backend, args.ui, python, args.dart, args.n, out,
              [x.strip() for x in args.only.split(",") if x.strip()])
    try:
        s.run()
    finally:
        s.kill_all()
    return 0


if __name__ == "__main__":
    sys.exit(main())
