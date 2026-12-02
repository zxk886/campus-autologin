# -*- coding: utf-8 -*-
"""冷启动分段基准（**非门禁工具**，不参与 gate 的 11 步）。

三段测量：
  A. 解释器 + import 冷启动      —— 连续 N 次，取 min/median/max
  B. OCR 栈（懒加载路径）        —— import ddddocr + DdddOcr()
  C. **离线复查退避块**（主因）   —— 用桩替换网络/凭证/认证，**真跑生产代码的
                                  `ensure_login`**，只把 check_online 打成
                                  「恒未认证」，从而量出那段指数退避的真实耗时。

用法：
    .venv\\Scripts\\python.exe -B tools\\startup_bench.py --repeat 3
"""
import argparse
import json
import os
import statistics
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
PY = os.path.join(ROOT, ".venv", "Scripts", "python.exe")


def _stats(xs):
    s = sorted(xs)
    return {"n": len(xs), "min": round(min(xs), 3), "max": round(max(xs), 3),
            "mean": round(statistics.mean(xs), 3),
            "median": round(statistics.median(xs), 3),
            "p95": round(s[min(len(s) - 1, int(len(s) * 0.95))], 3),
            "raw": [round(x, 3) for x in xs]}


# ---------------------------------------------------------------- A. 解释器 + import
def bench_startup(repeat):
    print("== A. 解释器 + import 冷启动（每档 %d 次）==" % repeat)
    res = {}
    for label, code in (("bare_python", "pass"),
                        ("import_autologin", "import sys; sys.path.insert(0, %r); import autologin"
                         % SRC)):
        xs = []
        for _ in range(repeat):
            t0 = time.perf_counter()
            subprocess.run([PY, "-B", "-c", code], check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            xs.append((time.perf_counter() - t0) * 1000.0)
        res[label] = _stats(xs)
        print("   %-18s min %7.1f ms | median %7.1f ms | max %7.1f ms"
              % (label, res[label]["min"], res[label]["median"], res[label]["max"]))
    return res


# ---------------------------------------------------------------- B. OCR 栈
def bench_ocr():
    print("== B. OCR 栈（懒加载路径，只在本进程测一次）==")
    sys.path.insert(0, SRC)
    t0 = time.perf_counter()
    import autologin                                    # noqa: F401
    t1 = time.perf_counter()
    import ddddocr                                      # noqa: F401
    t2 = time.perf_counter()
    ddddocr.DdddOcr(show_ad=False)                      # 建引擎（不识别）
    t3 = time.perf_counter()
    r = {"import_autologin": round((t1 - t0) * 1000, 1),
         "import_ddddocr": round((t2 - t1) * 1000, 1),
         "build_engine": round((t3 - t2) * 1000, 1),
         "ocr_stack_total": round((t3 - t1) * 1000, 1)}
    for k in ("import_autologin", "import_ddddocr", "build_engine", "ocr_stack_total"):
        print("   %-20s %8.1f ms" % (k, r[k]))
    return r


# ---------------------------------------------------------------- C. 离线复查退避块
BENCH_CONFIRM = r'''
import sys, time
sys.path.insert(0, "__SRC__")
import application.login_manager as L
import portal.probe as P

MODE = "__MODE__"

class _Ev:
    """替身证据：只提供生产侧用到的两个面 —— as_pair() 与 has_response。"""
    def __init__(self, online, has_response):
        self._online = online
        self.has_response = has_response

    def as_pair(self):
        return (True, None) if self._online else (False, None)

def _mk(*a, **k):
    """同时兼容两种调用形态：带 with_evidence=True 返证据，否则返二元组。"""
    if MODE == "noresp":  ev = _Ev(False, False)   # 三址全黑洞（未认证常态）
    elif MODE == "weak":    ev = _Ev(False, True)    # 有弱证据 ⇒ 仍值得等
    elif MODE == "online":  ev = _Ev(True, True)     # 已在线
    else:                   ev = _Ev(False, False)
    return ev if k.get("with_evidence") else ev.as_pair()

L.check_online = _mk          # 桩 check_online 本身（生产代码走 with_evidence=True）
L.current_ssid = lambda *a, **k: "太谷农大-cucc-19343-5G"
L.get_credentials = lambda *a, **k: ("u", "p")
L.resolve_portal = lambda *a, **k: ("http://x", {"wlanuserip": "1.2.3.4"})
L.sweep_stale_tmp = lambda *a, **k: None
L.ensure_ready = lambda *a, **k: None
L.net_identity = lambda *a, **k: {"ip": "1.2.3.4"}
L.do_login = lambda *a, **k: ("stub", False, False)     # 不真提交认证
L._NamedMutex = lambda *a, **k: type("M", (), {
    "acquired": True, "degraded": False,
    "__enter__": lambda s: s, "__exit__": lambda s, *a: False})()
L.finish = lambda *a, **k: ("finished", 0)

t0 = time.perf_counter()
L.ensure_login({}, False, None)
dt = (time.perf_counter() - t0) * 1000.0
sys.stderr.write("CONFIRM_BLOCK_MS=%.1f\n" % dt)
'''

MODES = (
    ("noresp", "三址全黑洞（未认证常态）—— 期望**提前收口**，不再睡 4+8"),
    ("weak", "有弱证据（404/非门户3xx）—— 期望**保留**原 4+8 退避"),
    ("online", "已在线 —— 期望立即返回 online"),
)


def bench_confirm_block():
    print("== C. 离线复查退避块（桩：真跑生产 ensure_login，不打真网络）==")
    res = {}
    for mode, desc in MODES:
        script = BENCH_CONFIRM.replace("__SRC__", SRC.replace("\\", "\\\\")).replace(
            "__MODE__", mode)
        out = subprocess.run([PY, "-B", "-c", script], capture_output=True, timeout=300)
        txt = (out.stderr or b"").decode("utf-8", "replace")
        ms = None
        for ln in txt.splitlines():
            if ln.startswith("CONFIRM_BLOCK_MS="):
                ms = float(ln.split("=", 1)[1])
        if ms is None:
            print("   [%-7s] ⚠ 未取到耗时：%s" % (mode, txt.strip().splitlines()[-1:]))
            res[mode] = None
            continue
        res[mode] = round(ms, 1)
        print("   [%-7s] %8.1f ms  (%.2f s)  %s" % (mode, ms, ms / 1000.0, desc))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    print("=" * 68)
    print("冷启动分段基准  python=%s" % sys.version.split()[0])
    print("=" * 68)
    data = {
        "env": {"python": sys.version.split()[0], "executable": PY},
        "startup": bench_startup(args.repeat),
        "ocr": bench_ocr(),
        "confirm_block": bench_confirm_block(),
    }
    out = args.out or os.path.join(ROOT, "evidence", "startup-benchmark",
                                   "segment-profile.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    print("\n已写: %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
