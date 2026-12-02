# -*- coding: utf-8 -*-
"""全套验收网关：一条命令把"离线 / 沙箱 / 静态 / 只读 / 性能"几套 harness 跑完并汇总。

为什么要有它：这些 harness 平时各跑各的 —— 谁记得住 7 条命令、谁记得住哪条要加
`sandbox` 参数？集成与交付时最容易**漏跑**，而漏跑的代价是"以为绿了"。
（2026-10-01 的两次教训：① 两套 harness 并行跑时共享沙箱 → 假失败；② 静态审查拿
旧快照当结论 → 假 FAIL。前者已修，后者靠"每次都真跑"避免。）

用法（都在项目根目录）：
    .venv\\Scripts\\python.exe -B tests\\harness\\gate.py              # 常规，实测约 35 秒
    .venv\\Scripts\\python.exe -B tests\\harness\\gate.py --full       # 追加 exe 冒烟（需先打包）
    .venv\\Scripts\\python.exe -B tests\\harness\\gate.py --only unit_core
    .venv\\Scripts\\python.exe -B tests\\harness\\gate.py --full --discovery   # 追加"后端发现
        # 稳定性"隔离 Release Smoke（真起后端进程 + 跑 Dart 侧生产发现代码，分钟级）

判据：每一步都要求**退出码 0**（各 harness 自己会在有失败项时返回非 0）；
网关把每步的关键结论文本摘出来打印，并写 `验收证据/gate-results.json` 存档。
本脚本自身只读生产文件（除 gate-results.json 这一份产物），不发认证请求。
"""

import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sandbox_util as SB          # noqa: E402

PROD = SB.PROD
EVID = os.path.join(PROD, "evidence")
HARNESS = os.path.join(PROD, "tests", "harness")   # 2026-10-01 目录重组：harness 已从
                                        # evidence/harness/ 搬到 tests/harness/，此处漏改过，
                                        # 导致网关 4 步全报"harness 不存在"。
VENV_PY = os.path.join(PROD, ".venv", "Scripts", "python.exe")
# 没有 .venv 时（例如刚 clone 下来还没建虚拟环境）回落到**当前解释器**：
# 网关本身只要能 import 标准库就能跑，各 harness 也都不依赖第三方包。
PY = VENV_PY if os.path.isfile(VENV_PY) else sys.executable
OUT_JSON = os.path.join(EVID, "gate-results.json")

# 关键结论行：优先"结论型"行（小结/合计/只读探测：/沙箱模式…），
# 没有才退到"含通过/失败/警告的行"，再没有就取末尾两行。
STRONG = ("小结", "合计", "只读探测：", "沙箱模式", "断言（", "警告项")
WEAK = ("通过", "失败", "警告", "⚠", "FAIL")

# (键, 命令参数, 超时秒, 说明, 是否 --full 才跑)
STEPS = [
    ("unit_core", ["unit_core.py"], 900, "离线核心单测（桩，不联网）", False),
    ("watch_unit", ["watch_unit.py"], 900, "守望循环单测（桩）", False),
    ("db_unit", ["db_unit.py"], 600, "SQLite 存储（迁移/幂等/坏库自愈/降级）", False),
    ("service_unit", ["service_unit.py"], 600, "Windows 服务化（ctypes/状态机/安装控制/凭据回退）", False),
    ("health_unit", ["health_unit.py"], 600, "网络健康诊断（WiFi/SSID/IP/DNS/HTTPS 五项 + 触发与频率）", False),
    ("static_audit", ["static_audit.py"], 600, "静态审查（语法/契约/死代码/脚本）", False),
    ("readonly_probe", ["readonly_probe.py"], 600, "只读探测（真网络，绝不提交认证）", False),
    ("status_unit", ["status_unit.py"], 600, "运行状态汇总（网络/认证/服务 三组十项 + 渲染/健康/契约对齐）", False),
    ("settings_unit", ["settings_unit.py"], 600, "统一配置系统（四级优先级/打桩兼容/各层已迁移/契约对齐）", False),
    ("live_verify_unit", ["live_verify_unit.py"], 600, "认证主链路真实验收工具（离线：七环节/不假装成功/产物/边界安全）", False),
    ("api_unit", ["api_unit.py"], 600, "localhost HTTP API（路由精确匹配/只绑回环/Origin 校验/不泄漏凭据）", False),
    # 2026-10-06 Phase 2-C（G-1）：契约 ↔ **Flutter DTO** 的机器门禁。后端↔契约已有
    # `contract_check`，契约↔Dart 却只有人工两份列表 —— 本步把它变成双向、路径级检查。
    # 纯静态（解析 Dart 源码 + 读 contract 声明），秒级，故**进默认集合**；
    # Flutter 仓位置可用 `CAMPUS_UI_ROOT` 覆盖，缺仓**报 FAIL**（"没测" ≠ "测过"）。
    ("flutter_contract", ["flutter_contract_check.py"], 300, "契约↔Flutter DTO 一致性（G-1：Dart 读取键 vs 契约路径，双向 + 路径级）", False),
    ("atomic_repro", ["atomic_repro.py"], 600, "state 并发写复现（只读生产文件）", True),
]
# 2026-10-01：ui_probe / perf_baseline / exe_smoke / relaunch_check 已随
# ui.py（旧界面）一并移除，界面待重设计。新界面落地后需补回对应的验收套件。


def summarize(out):
    """从输出里摘几条结论行（保持原顺序，最多 4 条）。"""
    lines = [ln.strip() for ln in (out or "").splitlines() if ln.strip()]
    strong = [ln for ln in lines if any(k in ln for k in STRONG)]
    if strong:
        return strong[-4:]
    weak = [ln for ln in lines if any(k in ln for k in WEAK)]
    return (weak or lines[-2:])[-4:]


def run_step(key, args, timeout):
    path = os.path.join(HARNESS, args[0])
    if not os.path.isfile(path):
        return {"key": key, "ok": False, "rc": None, "seconds": 0.0,
                "summary": ["harness 不存在：%s" % path]}
    cmd = [PY, "-B", path] + list(args[1:])
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=PROD, capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="replace")
        rc, out = p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired as e:
        rc, out = None, "超时 %ss：%s" % (timeout, e)
    return {"key": key, "ok": rc == 0, "rc": rc, "seconds": round(time.time() - t0, 1),
            "summary": summarize(out), "tail": (out or "").splitlines()[-25:]}


# ---- 可选步：后端发现稳定性（隔离 Release Smoke，2026-10-06 新增）----
# 它要**真起后端进程 + 跑 Dart 侧生产发现代码**，耗时分钟级，所以不进默认集合；
# 用 `--discovery` 显式追加。⚠ 缺 UI 仓 / 缺 Dart SDK 时**报失败**（不是跳过）——
# "没测" 绝不等于 "测过"（本项目已因此返工过一次）。
DISCOVERY_DIR = os.path.join(PROD, "tests", "discovery")
#: Flutter 仓 / Dart SDK 的默认位置。开源版本不写死绝对路径：
#: 仓位置按 `<repo>/ui/campus_net_flutter` → 同级 `ui/campus_net_flutter` 依次探测；
#: Dart 走 `CAMPUS_DART` → PATH → 常见安装目录。都没有就报缺依赖（不算通过）。
def _default_ui_root():
    for rel in (("ui", "campus_net_flutter"),
                ("..", "ui", "campus_net_flutter"),
                ("..", "ui 1", "campus_net_flutter"),   # 历史目录名，保留兼容
                ("..", "campus_net_flutter")):
        p = os.path.abspath(os.path.join(PROD, *rel))
        if os.path.isdir(os.path.join(p, "lib", "data", "api", "dto")):
            return p
    return ""


def _default_dart():
    import shutil
    found = shutil.which("dart")
    if found:
        return found
    for p in (r"C:\flutter\bin\cache\dart-sdk\bin\dart.exe",
              r"C:\src\flutter\bin\cache\dart-sdk\bin\dart.exe",
              r"D:\flutter\bin\cache\dart-sdk\bin\dart.exe"):
        if os.path.isfile(p):
            return p
    return ""


UI_ROOT_DEFAULT = _default_ui_root()
DART_DEFAULT = _default_dart()


def run_discovery_step(n=20):
    script = os.path.join(DISCOVERY_DIR, "discovery_smoke.py")
    ui = os.environ.get("CAMPUS_UI_ROOT", UI_ROOT_DEFAULT)
    dart = os.environ.get("CAMPUS_DART", DART_DEFAULT)
    missing = [p for p, ok in ((script, os.path.isfile(script)),
                               (os.path.join(ui, "tool", "discovery_probe.dart"),
                                os.path.isfile(os.path.join(ui, "tool",
                                                            "discovery_probe.dart"))),
                               (dart, os.path.isfile(dart)))
               if not ok]
    if missing:
        return {"key": "discovery_smoke", "ok": False, "rc": None, "seconds": 0.0,
                "summary": ["缺依赖，未运行（不算通过）：%s" % "; ".join(missing)],
                "tail": []}
    cmd = [VENV_PY, "-B", script, "--backend", PROD, "--ui", ui,
           "--dart", dart, "--n", str(n),
           "--out", os.path.join(EVID, "discovery-stability")]
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=PROD, capture_output=True, text=True,
                           timeout=3600, encoding="utf-8", errors="replace")
        rc, out = p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired as e:
        rc, out = None, "超时 3600s：%s" % e
    ok = rc == 0 and "fail=0" in out.replace(" ", "")
    return {"key": "discovery_smoke", "ok": ok, "rc": rc,
            "seconds": round(time.time() - t0, 1),
            "summary": summarize(out), "tail": (out or "").splitlines()[-24:]}


def main():
    flags = set(a for a in sys.argv[1:] if a.startswith("--"))
    only = None
    argv = sys.argv[1:]
    for i, a in enumerate(argv):
        if a == "--only" and i + 1 < len(argv):
            only = argv[i + 1]
    full = "--full" in flags
    steps = [s for s in STEPS if (full or not s[4]) and (only is None or s[0] == only)]
    if not steps:
        print("没有匹配的步骤（--only %s？可用：%s）"
              % (only, ", ".join(s[0] for s in STEPS)))
        return 2

    winfo = SB.watcher_info()
    print("=" * 78)
    print("验收网关：%d 步；生产目录守望：%s" % (
        len(steps), ("PID %s 在跑（state.json/autologin.log 会被它改，属正常）" % winfo["pid"])
        if winfo else "没在跑"))
    print("=" * 78)

    results = []
    for key, args, timeout, desc, _full in steps:
        print("\n---- %-14s %s（超时 %ss）" % (key, desc, timeout))
        r = run_step(key, args, timeout)
        for ln in r["summary"]:
            print("     %s" % ln)
        print("     %s  rc=%s  用时 %ss" % ("[OK]" if r["ok"] else "[FAIL]", r["rc"],
                                           r["seconds"]))
        results.append(r)

    if "--discovery" in flags:
        dn = 20
        argv = sys.argv[1:]
        for i, a in enumerate(argv):
            if a == "--discovery-n" and i + 1 < len(argv):
                try:
                    dn = int(argv[i + 1])
                except ValueError:
                    dn = 20
        print("\n---- %-14s %s（超时 3600s）" % ("discovery_smoke",
              "后端发现稳定性（隔离 Release Smoke：6 场景 ×%d + 竞态/时序/权限）" % dn))
        r = run_discovery_step(dn)
        for ln in r["summary"]:
            print("     %s" % ln)
        print("     %s  rc=%s  用时 %ss" % ("[OK]" if r["ok"] else "[FAIL]", r["rc"],
                                           r["seconds"]))
        results.append(r)

    passed = [r for r in results if r["ok"]]
    print("\n" + "=" * 78)
    print("网关小结：%d/%d 步通过%s"
          % (len(passed), len(results),
             "" if len(passed) == len(results) else
             "；失败：" + ", ".join("%s(rc=%s)" % (r["key"], r["rc"])
                                   for r in results if not r["ok"])))
    for r in results:
        print("  %-14s %-6s %6.1fs  %s" % (r["key"], "OK" if r["ok"] else "FAIL",
                                           r["seconds"], r["summary"][0] if r["summary"] else ""))
    print("=" * 78)

    try:
        import json
        payload = {"generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                   "full": full, "only": only,
                   "watcher": winfo,
                   "passed": len(passed), "total": len(results),
                   "steps": [{k: v for k, v in r.items() if k != "tail"} for r in results],
                   "tails": {r["key"]: r.get("tail", []) for r in results}}
        with open(OUT_JSON, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
        print("明细已写：%s（含各步输出尾部，便于复盘）" % OUT_JSON)
    except OSError as e:
        print("写 %s 失败：%s" % (OUT_JSON, e))
    return 0 if len(passed) == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
