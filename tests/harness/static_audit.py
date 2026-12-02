# -*- coding: utf-8 -*-
"""静态审查 harness（只读）。

做四件事，全部不写生产文件（用 -B 禁写 .pyc，编译走内存 compile()）：

  1. 双解释器语法编译：autologin.py / selftest.py / ui_contract.py
     （venv 解释器 + 真正的系统 Python，两者分别校验）
  2. **契约一致性**：`ui_contract.py` 里声明的每个值（退出码 / 结果词表 / 文案 /
     常量）与 `autologin.py` 的实现是否一致，Backend Protocol 的每个方法在
     实现侧是否有对应可调用对象
  3. 死代码扫描：定义后从未被引用（含动态 getattr 派发白名单）的函数
  4. 交付一致性：目录内 .bat/.vbs 的契约（编码、解释器字面量、自重启哨兵、
     `if errorlevel` 形式）与硬编码路径

> 2026-10-01：`ui.py` 与 `src/uikit/` 已整体移除（界面待重设计），原先的
> 「ui.py → autologin 接口核对」与「UI 语义抽取」两节随之删除；
> 契约核对改为针对 `ui_contract.py` —— 目的不变：新界面照契约写就不会
> 因为后端改名/改值而静默跑偏。

输出：
  <项目>/验收证据/static-audit.json   机器可读
  <项目>/验收证据/static-audit.txt    人可读
"""

import ast
import builtins
import json
import os
import re
import subprocess
import sys

PROD = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EVID = os.path.join(PROD, "evidence")

def prod_path(name):
    """文件名 → 生产目录中的真实路径。

    2026-10-01 目录重组后，生产文件分布在 src/ scripts/ assets/ data/ 下；
    这里集中做一次映射，避免各处再写 os.path.join(PROD, name) 拼错。
    """
    if name.endswith(".py"):
        return os.path.join(PROD, "src", name)
    if name.endswith((".bat", ".vbs")):
        return os.path.join(PROD, "scripts", name)
    # 2026-10-03：`assets/background.jpg` · `assets/ui-dpi.manifest` 已随旧桌面 UI
    # 一并清理（回收站），此处不再有 assets 映射。
    if name in ("config.json", "state.json", "autologin.log",
                "watch.pid", "config.json.bak", "ui_config.json"):
        return os.path.join(PROD, "data", name)
    return os.path.join(PROD, name)          # README.md / dist / build / *.spec

sys.path.insert(0, os.path.join(PROD, "src"))          # harness 自身要 import 生产目录里的 autologin（只读）
VENV_PY = os.path.join(PROD, ".venv", "Scripts", "python.exe")
# 2026-10-01 分层重构：源码不再只有 3 个文件 —— autologin.py 变成兼容门面，
# 真实现在 core/ database/ network/ portal/ service/ cli/ 各包里。这里按目录
# 自动发现全部生产 .py，路径相对 src/（如 "core/constants.py"），
# prod_path() 会拼成 <PROD>/src/core/constants.py。
# 2026-10-02 修（既有缺陷）：`application` 漏在这里 —— Phase 1 新增了该包，
# 但没同步加进扫描清单，于是 application/ 下的三个模块**从未被编译检查、
# 死代码分析、契约核对覆盖过**。Phase 1 的分层断言 `application_no_presentation_import`
# 也因此一直是空转（它遍历的 FILES 里没有 application/ 前缀的条目）。
PKG_DIRS = ("core", "database", "network", "portal", "service", "application",
            # 2026-10-02 Phase 4：`api` 必须列在这里。**新增包时漏加是本文件
            #   已经踩过两次的坑**（Phase 1 漏 application → 那个包一年多没被
            #   编译检查/死代码分析/分层断言覆盖过），后果是"新代码完全没人管"。
            #   所以这条注释就是给下一个人（和下一个 agent）的提醒。
            "api",
            # 2026-10-02 阶段 1：`domain`（纯业务规则层）。新增包要登记的三处之一
            # （另两处：sandbox_util.COPY_TREES / autologin._PROJECT_PKGS）。
            # 2026-10-02 Phase 4：`api` 必须列在这里。**新增包时漏加是本文件
            #   已经踩过两次的坑**（Phase 1 漏 application → 那个包一年多没被
            #   编译检查/死代码分析/分层断言覆盖过），后果是"新代码完全没人管"。
            #   所以这条注释就是给下一个人（和下一个 agent）的提醒。
            "domain",
            "cli", "ui")


def _discover_prod_py():
    """列出全部生产 .py（相对 src/ 的路径）。

    ⚠ 2026-10-02 Phase 4 改为**递归**：原先只扫 `<pkg>/*.py` 一层，
      于是 `api/routes/`（子包）扫不到 —— 与 Phase 1 漏 `application` 是同一类
      "新代码没人管"，只是这次是深度不够。递归之后任何深度的子包都自动纳入。
    """
    out = ["autologin.py", "selftest.py"]
    for _pkg in PKG_DIRS:
        _root = os.path.join(PROD, "src", _pkg)
        if not os.path.isdir(_root):
            continue
        for _dirpath, _dirnames, _filenames in os.walk(_root):
            _dirnames[:] = [d for d in _dirnames if d != "__pycache__"]
            rel_dir = os.path.relpath(_dirpath, os.path.join(PROD, "src"))
            rel_dir = "" if rel_dir == "." else rel_dir.replace(os.sep, "/")
            for _f in sorted(_filenames):
                if _f.endswith(".py"):
                    out.append("%s/%s" % (rel_dir, _f) if rel_dir else _f)
    return out


FILES = _discover_prod_py()
# 交付脚本也要扫（`docs/history/优化.md` P3-5 / 方案 §26 / 决策 D-D8）：它们同样是"会被用户双击的东西"。
# 2026-10-01 之前这里只遍历 FILES，所以 `run_hidden.vbs:36` 的 `C:\Python313\pythonw.exe`
# 从来没被检出过（static-audit.json 的 hardcoded_windows_paths 只覆盖 3 个 py）。
SCRIPTS = sorted(n for n in os.listdir(os.path.join(PROD, "scripts"))
                 if n.endswith((".bat", ".vbs")))

# 合法常量白名单（文件名, 行号）：计划任务 XML 的固定系统位置，不是"本机硬编码"。
# ⚠ 行号会随该文件上下方的编辑而漂移（2026-10-03 清理未用导入时它就从 30 挪到了 29），
#   改动 selftest.py 顶部后若本断言变红，先核对是不是"同一处常量换了行号"。
HARD_PATH_ALLOW = {("selftest.py", 29)}
# 解释器候选/启动器字面量只允许出现在这两处（方案 §25 唯一真相）：
#   resolve_python.bat  = 唯一实现
#   run_hidden.vbs      = 解析失败时的最后兜底（命令名，不是绝对路径，见文件内注释）
INTERP_LITERAL_ALLOW = {"resolve_python.bat", "run_hidden.vbs"}
INTERP_LITERALS = ("py -3", "C:\\Python313")
# `if errorlevel N` 是"≥ N"语义（清单 §D10 / 第 257 行）：生产脚本里一律不许出现，
# 必须写 `if %ERRORLEVEL% ... EQU/NEQ`，且该条件行必须是**顶层命令**
# （写在括号块里会在块解析时提前展开，拿到进块之前的旧值）。
# 确有必须保留的写进这里并注明原因，报告里会带出"文件:行号: 原因"。
BAT_ERRORLEVEL_ALLOW = {}
DRIVE_RE = re.compile(r"[A-Za-z]:\\")
BAT_CHCP_SENTINEL_RE = re.compile(
    r"if defined (__CA_RL_[A-Z0-9_]+) goto __after_relaunch")

results = {"prod": PROD, "interp": {}, "compile": {}, "import": {},
           "autologin_api": {}, "contract": {}, "dead_code": {},
           "consistency": {}, "assertions": {}}


def run(cmd, cwd=PROD, timeout=60):
    """统一执行入口：带超时，避免被测程序弹模态框把 harness 挂死。"""
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, "", "TIMEOUT after %ss: %s" % (timeout, " ".join(map(str, cmd)))
    return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()


def find_system_python():
    """找真正的系统 Python（排除 .venv 内解释器）。"""
    cands = []
    for args in (["py", "-3", "-c", "import sys;print(sys.executable)"],
                 ["python", "-c", "import sys;print(sys.executable)"],
                 ["C:\\Python313\\python.exe", "-c", "import sys;print(sys.executable)"]):
        try:
            p = subprocess.run(args, capture_output=True, text=True, timeout=20,
                               encoding="utf-8", errors="replace")
            exe = (p.stdout or "").strip()
            if p.returncode == 0 and exe and os.path.isfile(exe):
                cands.append(exe)
        except Exception:
            continue
    for exe in cands:
        if os.path.normcase(exe) != os.path.normcase(VENV_PY):
            return exe
    return None


# ---------------------------------------------------------------- 1. 编译
COMPILE_SNIPPET = (
    "import sys;"
    "src=open(sys.argv[1],encoding='utf-8').read();"
    "compile(src,sys.argv[1],'exec');"
    "print('compile-ok')"
)


def check_compile(sys_py):
    interpreters = {}
    for label, exe in (("venv", VENV_PY), ("system", sys_py)):
        if not exe or not os.path.isfile(exe):
            interpreters[label] = "NOT-FOUND (venv=%s, system=%s)" % (VENV_PY, sys_py)
            continue
        _, out_v, _ = run([exe, "-c", "import sys;print(sys.version.split()[0], sys.executable)"])
        interpreters[label] = out_v
    results["interp"] = interpreters

    for label, exe in (("venv", VENV_PY), ("system", sys_py)):
        if not exe or not os.path.isfile(exe):
            continue
        for f in FILES:
            rc, out, err = run([exe, "-B", "-c", COMPILE_SNIPPET, prod_path(f)])
            results["compile"]["%s|%s" % (label, f)] = {
                "ok": rc == 0 and out == "compile-ok",
                "rc": rc, "out": out[:200],
                "err": (err.strip().splitlines() or [""])[-1][:300],
            }


# ---------------------------------------------------------------- 2. 导入
# 依赖探测：只 find_spec、绝不 import（避免任何模块在导入期弹窗或阻塞）。
# customtkinter / PIL 是**新界面**要用的（原 ui.py 已移除）；列在这里是为了
# 一眼看出 .venv 是否还具备渲染界面的能力，缺了不影响本脚本的判定。
DEPS_SNIPPET = (
    "import importlib.util as u, json;"
    "mods=['customtkinter','PIL','tkinter','ddddocr','onnxruntime','numpy','cv2','pyinstaller'];"
    "print(json.dumps({m: bool(u.find_spec(m)) for m in mods}))"
)

IMPORT_SNIPPET = (
    "import os, sys;"
    "sys.path.insert(0, os.path.join(os.getcwd(), 'src'));"
    "from ui import contract as C; import autologin as A;"
    "print('contract: %d results / %d exit codes / %d diag checks; autologin=%s'"
    " % (len(C.RUN_RESULT_TEXT), len(list(C.ExitCode)), len(C.DIAG_CHECKS), A.PORTAL_BASE))"
)


def check_import(sys_py):
    """先 find_spec 探测依赖（绝不 import，避免被测模块在导入期弹窗/阻塞），
    再真正 import 契约与后端。

    2026-10-01：原先这里会因缺 customtkinter/PIL 而判定 `fail-fast`（老 ui.py 的
    行为）。现在被测的是 `ui_contract.py` —— 它**零依赖**，任何引错了模块名 /
    写坏了顶层代码，两个解释器上都会立刻暴露。GUI 依赖只作为信息记录。
    """
    for label, exe in (("venv", VENV_PY), ("system", sys_py)):
        if not exe or not os.path.isfile(exe):
            continue
        rec = {}
        rc, out, err = run([exe, "-B", "-c", DEPS_SNIPPET])
        try:
            rec["deps"] = json.loads(out) if rc == 0 else {"_error": err[-200:]}
        except Exception:
            rec["deps"] = {"_error": out[:200] or err[-200:]}

        rec["gui_deps_present"] = all(rec["deps"].get(m)
                                      for m in ("customtkinter", "PIL", "tkinter"))
        rc2, out2, err2 = run([exe, "-B", "-c", IMPORT_SNIPPET], timeout=60)
        rec.update({"ok": rc2 == 0, "rc": rc2, "out": out2[:200],
                    "err": (err2.strip().splitlines() or [""])[-1][:300]})
        results["import"][label] = rec


# ------------------------------------------------- 3. 契约 -> 后端 一致性
def used_autologin_attrs(path, aliases=("autologin",)):
    """取出源码里 `别名.attr` 形式的属性访问。

    `aliases` 要按被扫文件的实际绑定传：`ui_contract.py` 与 README 里的示例
    写 `autologin.x`，而 `selftest.py` 是 `import autologin as A` → 用 `A.x`。
    2026-10-01 修：只认 `autologin.` 时，selftest 的扫描结果恒为空，
    这条"selftest 用到的后端接口仍须存在"实际一直没生效。
    """
    tree = ast.parse(open(path, encoding="utf-8").read(), path)
    names = set()
    for node in ast.walk(tree):
        if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                and node.value.id in aliases):
            names.add(node.attr)
    return sorted(names)


# 契约方法 → 实现侧的对应对象。None 表示"派生方法"（由别的调用组合出来，
# 实现侧没有同名函数），这类只记录不判定。
CONTRACT_METHOD_MAP = {
    "probe_online": "check_online",
    "resolve_portal": "resolve_portal",
    "current_ssid": "current_ssid",
    "local_ip": "local_ip",
    "load_conf": "load_conf",
    "save_conf": "save_conf",
    "get_credentials": "get_credentials",
    "protect_password": "dpapi_protect",
    "run_login": "main",
    "set_manual_tag": "set_manual_tag",
    "load_state": "load_state",
    "read_log_tail": None,      # 派生：界面读 LOG_PATH 的末尾若干行
    "clear_logs": "clear_logs",
    "log_path": None,           # 派生：直接取 LOG_PATH
    "api_discovery_path": "api_discovery_path",  # F8：门面直接再导出，实现侧要真的在
    "collect_status": "collect_status",   # 2026-10-01 状态页：三组十项汇总
    "settings_snapshot": "settings_explain",   # 2026-10-02 Phase 3：配置总览
}


def check_api():
    """把 `ui_contract.py` 声明的每一个值，与 `autologin.py` 的实现对齐。

    新界面只按契约写代码；一旦后端改了取值/常量而契约没跟上，这里立刻变红 ——
    否则界面会拿着过期的词表去比对 `state.json`，静默显示错的状态。
    """
    import autologin as A
    from ui import contract as C

    diffs = []

    def cmp(label, contract_val, impl_val):
        if contract_val != impl_val:
            diffs.append("%s：契约=%r 实现=%r" % (label, contract_val, impl_val))
        results["contract"][label] = {"ok": contract_val == impl_val,
                                      "contract": repr(contract_val)[:120],
                                      "impl": repr(impl_val)[:120]}

    # 3.1 退出码
    for name in ("OK", "NO_CREDENTIAL", "OFFLINE", "FAILED", "SKIPPED"):
        cmp("ExitCode." + name,
            int(getattr(C.ExitCode, name)), int(getattr(A, "RC_" + name)))

    # 3.2 结果词表 / 文案 / 码映射 / 强制记流水
    cmp("RUN_RESULT_TEXT", {k: v for k, v in C.RUN_RESULT_TEXT.items()},
        {k: v for k, v in A.RESULT_TEXT.items()})
    cmp("RESULT_TO_EXIT", {k: int(v) for k, v in C.RESULT_TO_EXIT.items()},
        {k: int(v) for k, v in A.RESULT_TO_RC.items()})
    cmp("RESULT_ALWAYS_RECORD", tuple(C.RESULT_ALWAYS_RECORD),
        tuple(A.RESULT_ALWAYS_RECORD))
    cmp("RESULT_TEXT.keys == 契约词表",
        sorted(C.RUN_RESULT_TEXT), sorted(A.RESULT_TEXT))

    # 3.3 常量
    cmp("RunState.schema_version 默认值", C.RunState().schema_version, A.SCHEMA_VERSION)
    cmp("LOGIN_MUTEX", C.LOGIN_MUTEX, A.LOGIN_MUTEX)
    cmp("WATCH_PID_FILE", C.WATCH_PID_FILE, A.WATCH_PID_FILE)
    cmp("PORTAL_BASE", C.PORTAL_BASE, A.PORTAL_BASE)
    cmp("PROBE_URLS", tuple(C.PROBE_URLS), tuple(A.PROBE_URLS))
    cmp("WATCH_MIN_GAP", C.WATCH_MIN_GAP, A.WATCH_MIN_GAP)
    cmp("WATCH_INTERVAL_DEFAULT", C.WATCH_INTERVAL_DEFAULT, A.WATCH_INTERVAL)
    cmp("TASK_NAME", C.TASK_NAME, "CampusNet-AutoLogin")
    # Phase 3：配置键名与日志级别词表逐值核对 —— 设置页要显示哪些行、
    # 下拉框给哪些选项，全由这两张表说了算，两边不一致界面就会缺项或给非法值。
    cmp("SETTINGS_KEYS", tuple(C.SETTINGS_KEYS),
        tuple(__import__("core.settings", fromlist=["x"]).SETTINGS_KEYS))
    cmp("LOG_LEVELS", tuple(C.LOG_LEVELS),
        tuple(__import__("core.settings", fromlist=["x"]).LOG_LEVELS))

    # 3.4 Backend Protocol 覆盖：契约声明的每个方法，实现侧必须有对应可调用对象
    proto_methods = sorted(n for n in dir(C.Backend) if not n.startswith("_"))
    for m in proto_methods:
        impl = CONTRACT_METHOD_MAP.get(m, "★未映射")
        if impl is None:
            results["contract"]["Backend." + m] = {"ok": True, "impl": "（派生，无同名实现）"}
            continue
        if impl == "★未映射":
            diffs.append("Backend.%s 未登记实现侧对应对象" % m)
            results["contract"]["Backend." + m] = {"ok": False, "impl": "未映射"}
            continue
        ok = callable(getattr(A, impl, None))
        results["contract"]["Backend." + m] = {"ok": ok, "impl": impl}
        if not ok:
            diffs.append("Backend.%s → autologin.%s 不存在" % (m, impl))

    # 3.5 诊断项引用的方法也必须在契约里真实存在
    for chk in C.DIAG_CHECKS:
        if chk.backend_call and chk.backend_call not in proto_methods:
            diffs.append("DIAG_CHECKS['%s'].backend_call=%s 不在 Backend 里"
                         % (chk.key, chk.backend_call))

    # 3.6 selftest 用到的后端接口仍须存在（它也是固定消费者）
    results["autologin_api_selftest"] = {
        n: hasattr(A, n)
        for n in used_autologin_attrs(os.path.join(PROD, "src", "selftest.py"),
                                      aliases=("A",))
    }
    missing_selftest = [k for k, v in results["autologin_api_selftest"].items() if not v]
    if missing_selftest:
        diffs.append("selftest.py 用到但后端已不存在: " + ", ".join(missing_selftest))

    # 3.7 状态面板：契约（ui/contract.py）↔ 后端（cli/status.py）逐项对齐。
    # 新界面按 `STATUS_GROUPS` 渲染状态页，两边一旦漂移（显示名 / 顺序 / 取值路径），
    # 界面会显示错的值或直接空白 —— 而且**不会报错**，正是最难发现的那种坏。
    # 所以这里既比对清单，也真的取一遍值：契约里写的每条路径都必须取得到东西。
    try:
        from cli import status as CS
        exp = tuple((g.key, g.title, tuple((i.key, i.label) for i in g.items))
                    for g in C.STATUS_GROUPS)
        got = tuple((k, t, tuple((path, label) for label, path in items))
                    for k, t, items in CS.STATUS_ITEMS)
        cmp("STATUS_GROUPS（组/标题/路径/显示名/顺序）", exp, got)
        # ⚠ 用**浅探测**：static_audit 自己不该发网络请求，也不该为了检查
        #   而给守望进程平添一次 PowerShell 命令行核对。
        report = CS.collect_status(deep=False)
        missing = []
        for grp in C.STATUS_GROUPS:
            if grp.key not in report:
                missing.append("%s（整组缺失）" % grp.key)
            for item in grp.items:
                if not str(CS._dig(report, item.key) or "").strip():
                    missing.append(item.key)
        add_assert("status_groups_resolvable", not missing,
                   "契约 %d 组 %d 项；浅探测 report 里取不到值的：%s"
                   % (len(C.STATUS_GROUPS),
                      sum(len(g.items) for g in C.STATUS_GROUPS),
                      ", ".join(missing) if missing else "无"))
    except Exception as e:                                       # noqa: BLE001
        add_assert("status_groups_resolvable", False, "状态面板核对异常：%r" % e)

    results["contract"]["_diffs"] = diffs
    add_assert("contract_matches_backend", not diffs,
               "ui_contract ↔ autologin：核对 %d 项，%s"
               % (len(results["contract"]) - 1,
                  "全部一致" if not diffs else "不一致 %d 处：%s"
                  % (len(diffs), " | ".join(diffs[:5]))))


# ---------------------------------------------------------------- 4. 死代码
DYN_DISPATCH_RE = re.compile(r'getattr\(\s*self\s*,\s*"([^"]+)"\s*\+')
# 框架协议方法：由 CPython/urllib 在合适的时机回调，源码里看不见"调用点"，
# 但绝不是死代码（urllib 的 Handler 回调、`with` 用的上下文管理器协议）。
# ⚠ 2026-10-03 补：`http.server.BaseHTTPRequestHandler` 的整套 do_* + `log_message`。
#   `api/server.py` 的 handler 靠它们应答请求；子类里"没有调用点"是**协议**决定的，
#   不是死代码。这批不补进白名单的话，死代码断言上线当天就会误报 6 处。
PROTOCOL_METHODS = {
    "http_open", "redirect_request", "__enter__", "__exit__",
    # http.server.BaseHTTPRequestHandler（及 socketserver.BaseRequestHandler）
    "do_GET", "do_POST", "do_PUT", "do_DELETE", "do_HEAD", "do_OPTIONS",
    "do_PATCH", "do_TRACE", "do_CONNECT",
    "log_message", "log_request", "log_error", "setup", "handle", "finish",
    "handle_one_request", "send_error",
    # 对象协议
    "__repr__", "__str__", "__len__", "__iter__", "__next__", "__contains__",
    "__getitem__", "__setitem__", "__delitem__", "__call__", "__enter__",
    "__eq__", "__lt__", "__hash__", "__bool__", "__getattr__", "__setattr__",
}


def check_dead_code():
    # 跨文件计数（2026-10-01）：同一个函数可能被**别的模块**调用
    # （例如 `autologin.clear_logs` 由 selftest.py / 界面调用），
    # 只看本文件的子串计数会把这种跨模块调用误判成死代码。
    all_src = {f: open(prod_path(f), encoding="utf-8").read()
               for f in FILES}
    for f, src in all_src.items():
        # 契约文件不做死代码分析：它本来就是"只声明、由未来的界面来调用"，
        # 在界面写出来之前每个方法都"没被引用" —— 报出来只是噪声。
        if f == "ui/contract.py":
            continue
        tree = ast.parse(src, f)
        defs = sorted({n.name for n in ast.walk(tree)
                       if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))})
        dyn_prefixes = DYN_DISPATCH_RE.findall(src)
        unused = []
        counts = {}
        for name in defs:
            # 子串计数：def 行自身算 1；字符串字面量里的出现也算（覆盖动态派发）
            n = sum(s.count(name) for s in all_src.values())
            counts[name] = n
            if n <= 1 and name not in PROTOCOL_METHODS \
                    and not any(name.startswith(p) for p in dyn_prefixes):
                unused.append(name)
        results["dead_code"][f] = {
            "functions": len(defs),
            "dynamic_dispatch_prefixes": dyn_prefixes,
            "never_referenced": unused,
            "single_reference_only": sorted([k for k, v in counts.items() if v == 1]),
        }

def script_code_text(name, src):
    """去掉注释行后的脚本正文（.bat 的 `rem`/`::`，.vbs 的 `'`）。

    断言必须只看"会被执行的东西"：解释器字面量出现在注释里（例如
    "优先级：.venv → python_path.txt → 系统 py -3"）不算第二套实现，
    run_hidden.vbs 的注释里出现 `autologin.log` 也不算第二个日志写者。
    """
    prefixes = ("'",) if name.endswith(".vbs") else ("rem", "::")
    keep = []
    for ln in src.splitlines():
        s = ln.strip()
        if not s or any(s.lower().startswith(p) for p in prefixes):
            continue
        keep.append(s)
    return "\n".join(keep)


def add_assert(name, ok, detail):
    """记录一条断言（写进 JSON 与 txt；失败会让本脚本退出码变 1）。"""
    results["assertions"][name] = {"ok": bool(ok), "detail": detail}


# -------------------------------------------------------- 6. 交付一致性
def check_consistency():
    bats = sorted({n for n in os.listdir(os.path.join(PROD, "scripts"))
               if n.endswith(".bat")})
    results["consistency"]["bats_in_dir"] = bats

    # 界面交付链路的现状（2026-10-01：原 UI 已整体移除，待重设计）。
    # 只记录事实、不断言 —— 新界面落地后这里会自动反映出来。
    results["consistency"]["ui_chain"] = {
        "src/ui.py": os.path.isfile(os.path.join(PROD, "src", "ui.py")),
        "src/uikit/": os.path.isdir(os.path.join(PROD, "src", "uikit")),
        "src/ui/contract.py": os.path.isfile(os.path.join(PROD, "src", "ui", "contract.py")),
        "scripts/打开界面.bat": os.path.isfile(prod_path("打开界面.bat")),
        "scripts/打包.bat": os.path.isfile(prod_path("打包.bat")),
        "CampusAutoLogin.spec": os.path.isfile(os.path.join(PROD, "CampusAutoLogin.spec")),
        "dist/": os.path.isdir(os.path.join(PROD, "dist")),
        "build/": os.path.isdir(os.path.join(PROD, "build")),
    }
    results["consistency"]["resource_paths"] = {
        # 2026-10-03：background.jpg / ui-dpi.manifest 已随旧 UI 清理，不再登记。
        "README.md": os.path.isfile(os.path.join(PROD, "README.md")),
        "docs/README.md（文档索引）": os.path.isfile(os.path.join(PROD, "docs", "README.md")),
        ".venv/ocr": os.path.isfile(os.path.join(PROD, ".venv", "Scripts", "python.exe")),
    }

    # 契约文件必须保持「纯声明」：不得出现任何函数体（只有 Protocol 的 `...`）。
    # 这是它区别于普通模块的地方 —— 一旦有人往里塞实现，新界面就会把它当后端用，
    # 契约层与实现层的边界立刻失效。
    con = open(os.path.join(PROD, "src", "ui", "contract.py"), encoding="utf-8").read()
    tree = ast.parse(con)
    impure = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            only_ellipsis = (len(body) == 1 and isinstance(body[0], ast.Expr)
                             and isinstance(body[0].value, ast.Constant)
                             and body[0].value.value is Ellipsis)
            # 允许 docstring + `...`
            only_doc_ellipsis = (len(body) == 2 and isinstance(body[0], ast.Expr)
                                 and isinstance(body[0].value, ast.Constant)
                                 and isinstance(body[1], ast.Expr)
                                 and isinstance(body[1].value, ast.Constant)
                                 and body[1].value.value is Ellipsis)
            if not (only_ellipsis or only_doc_ellipsis):
                impure.append("%s:%d" % (node.name, node.lineno))
    results["consistency"]["contract_is_declaration_only"] = impure
    add_assert("contract_is_declaration_only", not impure,
               "ui_contract.py 中带实现的函数：%s"
               % (", ".join(impure) if impure else "无（全部是 Protocol 声明）"))

    # 硬编码盘符：扫描范围 = 生产 .py + 目录内全部 .bat/.vbs（D-D8）
    # 白名单只放"固定系统位置"这类合法常量；其余任何 `X:\` 都算本机硬编码。
    hard = []
    scanned = [f for f in FILES + SCRIPTS if os.path.isfile(prod_path(f))]
    for f in scanned:
        src = open(prod_path(f), encoding="utf-8", errors="replace")
        for i, line in enumerate(src, 1):
            if DRIVE_RE.search(line) and (f, i) not in HARD_PATH_ALLOW:
                hard.append("%s:%d: %s" % (f, i, line.strip()[:120]))
        src.close()
    results["consistency"]["hardcoded_windows_paths"] = hard
    results["consistency"]["hard_path_scan_scope"] = {
        "files_scanned": scanned,
        "allowlist": sorted("%s:%d" % t for t in HARD_PATH_ALLOW),
    }

    # 解释器字面量收敛（方案 §25）：`py -3` / `C:\Python313` 只许出现在 resolver
    # （及其兜底那一行）里，其它交付脚本出现即说明又长出了第二套优先级。
    interp = []
    for f in SCRIPTS:
        if f in INTERP_LITERAL_ALLOW:
            continue
        src = open(prod_path(f), encoding="utf-8", errors="replace").read()
        code = script_code_text(f, src)
        for lit in INTERP_LITERALS:
            if lit in code:
                interp.append("%s: %s" % (f, lit))
    results["consistency"]["interp_literals_outside_resolver"] = interp
    results["consistency"]["interp_literal_allow"] = sorted(INTERP_LITERAL_ALLOW)

    # D10：`if errorlevel`（≥ 语义）在交付脚本里必须清零。只看正文，注释里出现不算。
    el_bad, el_allowed = [], []
    for f in SCRIPTS:
        src = open(prod_path(f), encoding="utf-8", errors="replace").read()
        prefixes = ("'",) if f.endswith(".vbs") else ("rem", "::")
        for i, ln in enumerate(src.splitlines(), 1):
            s = ln.strip()
            if not s or any(s.lower().startswith(p) for p in prefixes):
                continue
            if re.search(r"\bif\s+errorlevel\b", s, re.I):
                if (f, i) in BAT_ERRORLEVEL_ALLOW:
                    el_allowed.append("%s:%d: %s —— %s"
                                      % (f, i, s[:80], BAT_ERRORLEVEL_ALLOW[(f, i)]))
                else:
                    el_bad.append("%s:%d: %s" % (f, i, s[:100]))
    results["consistency"]["bat_errorlevel_forms"] = {
        "offenders": el_bad,
        "allowlisted": el_allowed,
        "allow_reasons": sorted("%s:%d: %s" % (k[0], k[1], v)
                                for k, v in BAT_ERRORLEVEL_ALLOW.items()),
    }

    # chcp 65001 + 中文的 bat 必须"重新调用自己"，且哨兵名每个脚本独立、
    # `:__after_relaunch` 必须是单冒号真标签（`::` 伪标签 goto 找不到 —— 实测）。
    # 判定用"真的有 chcp 命令" + "文件含非 ASCII"，纯 ASCII 的脚本不需要这套。
    relaunch = {}
    for f in SCRIPTS:
        if not f.endswith(".bat"):
            continue
        path = prod_path(f)
        src = open(path, encoding="utf-8", errors="replace").read()
        code = script_code_text(f, src)
        raw = open(path, "rb").read()
        if not re.search(r"^chcp 65001", code, re.M) or all(b < 128 for b in raw):
            continue
        m = BAT_CHCP_SENTINEL_RE.search(code)
        # 自重启**必须把子进程返回码传出去**：`cmd /c ""%~f0" %*"` 之后紧跟的那一行
        # 必须是 `exit /b %ERRORLEVEL%`。实测（2026-10-01）：裸 `exit /b` 会把子进程
        # rc 吞成 0 —— 输出照常、只有码丢了，于是 `ui.py` 的 `p.returncode == 0`
        # 会把"安装失败"判成「执行完成（返回码 0）」。这条守卫就是为它加的。
        rl_lines = src.splitlines()
        call_idx = next((i for i, ln in enumerate(rl_lines)
                         if re.match(r'^cmd /c ""%~f0"', ln.strip())), None)
        next_line = None
        if call_idx is not None:
            nxt = [ln.strip() for ln in rl_lines[call_idx + 1:] if ln.strip()]
            next_line = nxt[0] if nxt else ""
        relaunch[f] = {
            "sentinel": m.group(1) if m else None,
            "single_colon_label": bool(re.search(r"^:__after_relaunch\s*$", code, re.M)),
            "pseudo_label": bool(re.search(r"^::__after_relaunch", code, re.M)),
            "relaunch_call_line": (call_idx + 1) if call_idx is not None else None,
            "line_after_relaunch": next_line,
            "propagates_rc": bool(next_line)
            and next_line.lower() == "exit /b %errorlevel%",
        }
    sentinels = [v["sentinel"] for v in relaunch.values() if v["sentinel"]]
    results["consistency"]["relaunch_sentinels"] = {
        "bat_with_chcp": relaunch,
        "unique": len(sentinels) == len(set(sentinels)),
    }

    # 自重启 rc 传递的失败清单（独立成项，方便日后直接读 JSON 定位）
    rc_bad = []
    for f, rec in relaunch.items():
        if rec["relaunch_call_line"] is None:
            rc_bad.append("%s: 没有找到自重启调用 `cmd /c \"\"%%~f0\" …`" % f)
        elif not rec["propagates_rc"]:
            rc_bad.append("%s:%d: 自重启后是 `%s`（应为 `exit /b %%ERRORLEVEL%%`）"
                          % (f, rec["relaunch_call_line"] + 1,
                             rec["line_after_relaunch"]))
    results["consistency"]["bat_relaunch_rc"] = rc_bad

    # 安装脚本**不得**触碰凭据（2026-10-05）：安装只负责环境自检 / 计划任务 /
    # 启动，校园网账号密码由用户在 Campus Link 界面录入（Windows 凭据库）；
    # CLI 的凭据入口只允许出现在 CLI 与测试里，绝不允许回到安装链路。
    # 同时钉住安装必须保留的三件事：计划任务注册、python_path、--watch 任务形态。
    install_bat = os.path.join(PROD, "scripts", "安装.bat")
    inst_bad = []
    if os.path.isfile(install_bat):
        inst_src = open(install_bat, encoding="utf-8", errors="replace").read()
        inst_code = script_code_text("安装.bat", inst_src)
        for bad in ("--set-password", "--is-configured", "getpass", "run_login",
                    "ensure_login", "宽带账号", "录入"):
            if bad in inst_code:
                inst_bad.append("安装.bat 含凭据相关内容：%r" % bad)
        for need in ("schtasks /Create", "python_path.txt", "--watch",
                     "chcp 65001"):
            if need not in inst_code:
                inst_bad.append("安装.bat 缺少必备项：%r" % need)
    else:
        inst_bad.append("找不到 scripts\\安装.bat")
    results["consistency"]["install_bat_no_credentials"] = inst_bad

    # run_hidden.vbs：只做隐藏启动（不得再当第二个日志写者 / 不得硬编码盘符）
    vbs_path = os.path.join(PROD, "scripts", "run_hidden.vbs")
    if os.path.isfile(vbs_path):
        vbs_raw = open(vbs_path, "rb").read()
        vbs = vbs_raw.decode("utf-8", errors="replace")
        vbs_code = script_code_text("run_hidden.vbs", vbs)
        results["consistency"]["run_hidden_vbs"] = {
            "exists": True,
            "log_redirect": (">>" in vbs_code or "autologin.log" in vbs_code),
            "hardcoded_drive": bool(DRIVE_RE.search(vbs_code)),
            "uses_resolver": "resolve_python.bat" in vbs_code,
            "ascii_only": all(b < 128 for b in vbs_raw),
        }
    else:
        results["consistency"]["run_hidden_vbs"] = {"exists": False}

    # resolver 必须"可被任何 bat 安全 call"：纯 ASCII + 没有任何 chcp
    rp = os.path.join(PROD, "scripts", "resolve_python.bat")
    rp_raw = open(rp, "rb").read() if os.path.isfile(rp) else b""
    rp_src = rp_raw.decode("utf-8", errors="replace")
    results["consistency"]["resolve_python_bat"] = {
        "exists": bool(rp_raw),
        "ascii_only": bool(rp_raw) and all(b < 128 for b in rp_raw),
        "has_chcp": bool(re.search(r"^chcp", script_code_text("resolve_python.bat", rp_src), re.M)),
        "exports": sorted(set(re.findall(r'set "([A-Z_]+)=', rp_src))),
    }

    # 编码 / BOM / 行尾：.bat 中文显示、UTF-8 日志读取都依赖这些
    enc = {}
    for name in sorted(os.listdir(PROD)):
        p = os.path.join(PROD, name)
        if not os.path.isfile(p) or not name.endswith((".bat", ".py", ".vbs", ".json", ".md", ".txt")):
            continue
        raw = open(p, "rb").read()
        enc[name] = {
            "bytes": len(raw),
            "bom": raw[:3] == b"\xef\xbb\xbf",
            "crlf": raw.count(b"\r\n"),
            "lf_only": raw.count(b"\n") - raw.count(b"\r\n"),
            "ascii_only": all(b < 128 for b in raw),
        }
    results["consistency"]["encoding"] = enc

    # ---- 遗留产物（2026-10-01 P0 清理）----
    # 旧界面 exe 已移入 archive/legacy-dist/（保留证据、离开发布目录）；dist/ 只发布服务包。
    dist_dir = os.path.join(PROD, "dist")
    legacy_exe = os.path.join(dist_dir, "CampusAutoLogin.exe")
    dist_readme = os.path.join(dist_dir, "README.md")
    dist_note = ""
    if os.path.isfile(dist_readme):
        with open(dist_readme, encoding="utf-8", errors="replace") as fh:
            dist_note = fh.read()
    dist_py = sorted(n for n in (os.listdir(dist_dir) if os.path.isdir(dist_dir) else [])
                     if n.endswith(".py"))
    results["consistency"]["legacy_dist"] = {
        "dist_exe_present": os.path.isfile(legacy_exe),
        "dist_readme_noted": ("历史产物" in dist_note or "不再维护" in dist_note),
        "archived_exe": os.path.isfile(os.path.join(PROD, "archive", "legacy-dist",
                                                   "CampusAutoLogin.exe")),
        "py_sources_in_dist": dist_py,
        "service_pkg": os.path.isdir(os.path.join(dist_dir, "CampusAutoLoginService")),
    }

    # ---- 脱敏覆盖（P0-2）：账号日志点必须过 mask_account（允许格式化写在下一行）----
    # Phase 1（2026-10-02）：登录编排迁往 application/login_manager.py，
    # "账号 %s" 日志点随迁 —— 两个文件都要扫，缺一个就有脱敏盲区。
    mask_leak = []
    for _mf in ("src/cli/main.py", "src/application/login_manager.py"):
        main_py = os.path.join(PROD, _mf.replace("/", os.sep))
        if not os.path.isfile(main_py):
            continue
        with open(main_py, encoding="utf-8") as fh:
            m_lines = fh.read().splitlines()
        for i, ln in enumerate(m_lines):
            if "账号 %s" in ln and "mask_account(" not in "\n".join(m_lines[i:i + 3]):
                mask_leak.append("%s:%d: %s" % (_mf, i + 1, ln.strip()[:100]))
    results["consistency"]["account_log_points_without_mask"] = mask_leak

    # ---- 分层方向（R5）：core 只许依赖标准库与 core 自己 ----
    UPPER = ("database", "network", "portal", "service", "cli", "ui")
    upward = []
    for f in FILES:
        if not f.startswith("core/"):
            continue
        tree = ast.parse(open(prod_path(f), encoding="utf-8").read(), f)
        for node in ast.walk(tree):
            mods = []
            if isinstance(node, ast.ImportFrom) and node.module:
                mods.append(node.module)
            elif isinstance(node, ast.Import):
                mods.extend(a.name for a in node.names)
            for m in mods:
                if m.split(".")[0] in UPPER:
                    upward.append("%s:%d → %s" % (f, node.lineno, m))
    results["consistency"]["core_upward_imports"] = upward

    # ---- 分层方向（Phase 1）：application 是编排层，不许反向依赖表现层 ----
    PRES = ("cli", "ui")
    pres_up = []
    for f in FILES:
        if not f.startswith("application/"):
            continue
        tree = ast.parse(open(prod_path(f), encoding="utf-8").read(), f)
        for node in ast.walk(tree):
            mods = []
            if isinstance(node, ast.ImportFrom) and node.module:
                mods.append(node.module)
            elif isinstance(node, ast.Import):
                mods.extend(a.name for a in node.names)
            for m in mods:
                if m.split(".")[0] in PRES:
                    pres_up.append("%s:%d → %s" % (f, node.lineno, m))
    results["consistency"]["application_presentation_imports"] = pres_up

    # ---- 分层方向（Phase 2）：service/cli/application/portal 禁直连存储模块 ----
    # 为什么要这条：`state.json` 与 `campus.db` 长期漂移，根因不是"两个文件"，
    # 而是**两个都能被上层独立写**。`database/repository.py` 是唯一数据网关，
    # 这条断言把"绕过网关"变成可检出的事实，而不是靠code review 自觉。
    # 允许的例外只有 `database/` 内部（store ↔ sqlite_store ↔ config 互调）
    # 与兼容门面 `autologin.py`（它按定义要再导出旧名字，不是数据路径）。
    GATEWAY_BYPASS_PKGS = ("service", "cli", "application", "portal")
    STORE_MODS = ("database.store", "database.sqlite_store")
    bypass = []
    for f in FILES:
        if not f.startswith(GATEWAY_BYPASS_PKGS):
            continue
        tree = ast.parse(open(prod_path(f), encoding="utf-8").read(), f)
        for node in ast.walk(tree):
            mods = []
            if isinstance(node, ast.ImportFrom) and node.module:
                mods.append(node.module)
            elif isinstance(node, ast.Import):
                mods.extend(a.name for a in node.names)
            for m in mods:
                if m in STORE_MODS or m == "database":
                    # `from database import sqlite_store` 也算绕过：它拿到的
                    # 仍是存储模块本身，而不是网关。
                    if m == "database" and isinstance(node, ast.ImportFrom):
                        names = {a.name for a in node.names}
                        if not (names & {"repository"}):
                            bypass.append("%s:%d → from database import %s"
                                          % (f, node.lineno, "/".join(sorted(names))))
                        continue
                    bypass.append("%s:%d → %s" % (f, node.lineno, m))
    results["consistency"]["gateway_bypass_imports"] = bypass

    # ---- 「用了没 import」：读一个本模块任何绑定里都不存在的名字 ----
    # 为什么要这条（本项目**已因此出过一次事故，且是同一个文件里第二次**）：
    #   `cli/main.py` 的 `cmd_set_password` 用了 `base64.b64encode`，但全模块没
    #   `import base64` ⇒ 用户一输账号密码就 `NameError`（该函数内无 try，异常直达用户）。
    #   同一文件上一次是 `_CREATE_NO_WINDOW`（症状：`--watch-stop` 必然失败）。
    #   两次都**没被测试抓到**，因为出问题的分支恰好在打桩覆盖范围之外。
    #
    # 门禁形态：AST 扫每个生产模块，收集"读取了(Load ctx)但本模块可见绑定里没有、
    # 且不是 builtins"的 Name。**只报 Load**，因为 Store 才是建立绑定的那一侧。
    #
    # ⚠ 防误报是这个断言的全部难点，踩过的坑都写在下面：
    #   ① 作用域要**分层**收集：模块级 + 函数级（含参数、局部赋值、global/nonlocal、
    #      except 名、with/for/while 的目标、嵌套函数自己的名字）。已知必须支持的：
    #      `winservice.py` 在**函数内** `from core import settings as _S`，
    #      `core/proc.py` 在**函数内** `import subprocess` —— 只扫模块级会误报。
    #   ② 类作用域的名字在方法体里可见（基类/外层类名），要一并算进"可见"。
    #   ③ 推导式有独立作用域（Py3），`[x for x in xs]` 里的 `x` 不是未定义。
    #   ④ 允许 `__file__` / `__name__` / `__doc__` 等模块 dunder，以及 `_` 前缀的
    #      "故意的占位/未用"（本项目有 `_ = ...` 的写法）。**宁漏报不误报**：
    #      误报会让门禁被ignore，真报才有价值。
    _BUILTIN_NAMES = set(dir(builtins))
    _MODULE_DUNDERS = {"__file__", "__name__", "__doc__", "__package__",
                       "__spec__", "__loader__", "__builtins__", "__debug__"}
    undefined_names = []

    def _collect_bindings(scope_nodes, acc):
        """把一个作用域里**建立**的名字收进 acc。

        ⚠ 必须对每个节点**递归下钻**：赋值 / for / with / except 的目标藏在
        `Assign` / `For` / `With` / `Try` 这些节点**里面**，只看顶层节点类型
        会把它们全漏掉（实测第一版漏掉所有 for 循环变量 ⇒ 误报 3003 处）。
        """
        def _target_names(tgt):
            out = []
            for sub in ast.walk(tgt):
                if isinstance(sub, ast.Name):
                    out.append(sub.id)
            return out

        for node in scope_nodes:
            for sub in ast.walk(node):
                # import
                if isinstance(sub, ast.Import):
                    for a in sub.names:
                        acc.add(a.asname or a.name.split(".")[0])
                elif isinstance(sub, ast.ImportFrom):
                    for a in sub.names:
                        if a.name != "*":
                            acc.add(a.asname or a.name)
                # 赋值 / 增删（Name 或元组目标）
                elif isinstance(sub, ast.Name) and isinstance(sub.ctx, (ast.Store, ast.Del)):
                    acc.add(sub.id)
                elif isinstance(sub, ast.Tuple) or isinstance(sub, ast.List):
                    for n2 in _target_names(sub):
                        acc.add(n2)
                # 函数 / 类名
                elif isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    acc.add(sub.name)
                # except as名
                elif isinstance(sub, ast.ExceptHandler) and sub.name:
                    acc.add(sub.name)
                elif isinstance(sub, ast.Global):
                    acc.update(sub.names)
                elif isinstance(sub, ast.Nonlocal):
                    acc.update(sub.names)
                elif hasattr(ast, "NamedExpr"):# 海象 :=
                    if isinstance(sub, ast.NamedExpr):
                        for n2 in _target_names(sub.target):
                            acc.add(n2)
                # 推导式有独立作用域，但它引入的名字在该推导式内可见
                elif isinstance(sub, (ast.ListComp, ast.SetComp, ast.DictComp,
                                       ast.GeneratorExp)):
                    for gen in sub.generators:
                        for n2 in _target_names(gen.target):
                            acc.add(n2)

    for f in FILES:
        try:
            _tree = ast.parse(open(prod_path(f), encoding="utf-8").read(), f)
        except SyntaxError:
            continue
        _mod_level = set()
        _collect_bindings(_tree.body, _mod_level)
        # 模块可见 = 模块级绑定 + 内建 + dunder
        _visible_top = _mod_level | _BUILTIN_NAMES | _MODULE_DUNDERS
        # 类作用域：类名 + 其方法可见的外层名字
        _class_stack = []

        def _walk_func(fn, outer_visible):
            """扫一个函数体：可见 = outer_visible + 本函数（含嵌套）的绑定。"""
            local = set()
            # 本函数直接建立的绑定（含嵌套 def 的名字，它们在本作用域也可见）
            _collect_bindings(fn.body, local)
            for arg in list(fn.args.args) + list(fn.args.kwonlyargs) + list(fn.args.posonlyargs):
                local.add(arg.arg)
            if fn.args.vararg:
                local.add(fn.args.vararg.arg)
            if fn.args.kwarg:
                local.add(fn.args.kwarg.arg)
            visible = outer_visible | local
            # 递归嵌套函数
            for node in ast.walk(fn):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node is not fn:
                    if node.name not in visible:
                        visible = visible | {node.name}
            # 本函数**直接拥有**的节点：嵌套 def / 推导式 / lambda 各有独立作用域，
            # 必须**跳过**（它们的参数由各自的 _walk_func / 就地豁免处理）。
            # ⚠ 早先版本直接 `ast.walk(fn)` 全扫，把嵌套函数的参数名（`flag(k)` 的 `k`、
            #   `say(line)` 的 `line`）当成本函数的 Load ⇒ 误报。已修正为下钻但跳过。
            _OWNED = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef,
                      ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp,
                      ast.GeneratorExp)

            def _loads_in(scope_body):
                """产出 scope_body 内**本作用域拥有**的 Load 名字（剪掉子作用域）。

                ⚠ 实现要点：`ast.walk` **不会**因为跳过了父节点就跳过它的子树。
                所以对Lambda / 推导式 /嵌套 def 这些子作用域，必须**手工剪枝**
                （`ast.NodeVisitor` 不 visit 子节点），否则 lambda 体的 `m.group(0)`
                里的 `m` 会被当成本函数的 Load 上报（实测 mask.py:50 误报两处）。
                """
                class _V(ast.NodeVisitor):
                    def __init__(self):
                        self.out = []

                    def visit_Name(self, n):
                        if isinstance(n.ctx, ast.Load):
                            self.out.append((n.id, n.lineno))

                    def generic_visit(self, n):
                        # 子作用域：剪枝，一个子节点都不visit
                        if isinstance(n, _OWNED):
                            return
                        ast.NodeVisitor.generic_visit(self, n)

                v = _V()
                for n0 in scope_body:
                    if isinstance(n0, _OWNED):
                        continue
                    v.visit(n0)
                return v.out

            for name_, lineno_ in _loads_in(fn.body):
                if name_ in visible:
                    continue
                if name_.startswith("_"):
                    continue                          # 私有名 / dunder 一律放过
                undefined_names.append("%s:%d → %s" % (f, lineno_, name_))

            # 嵌套 def / lambda **各自**扫一遍，可见集 = 本函数可见集 + 它们自己的参数。
            # （`servicectl.cli()` 里的 `flag(k)` / `opt(k, default=None)` 就是这种。）
            for n0 in fn.body:
                _subs = []
                if isinstance(n0, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                    _subs = [n0]
                else:
                    # 推导式 / 普通调用里的 **lambda**（`key=lambda kv: ...`、
                    # `sub(lambda m: ...)`）也是独立作用域，参数要就地并入可见集。
                    _subs = [n for n in ast.walk(n0)
                             if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                             and n is not n0]
                    _subs += [n for n in ast.walk(n0) if isinstance(n, ast.Lambda)]
                for sub in _subs:
                    _sub_args = set()
                    for a in (list(getattr(sub.args, "posonlyargs", []))
                              + list(sub.args.args) + list(sub.args.kwonlyargs)):
                        _sub_args.add(a.arg)
                    if getattr(sub.args, "vararg", None):
                        _sub_args.add(sub.args.vararg.arg)
                    if getattr(sub.args, "kwarg", None):
                        _sub_args.add(sub.args.kwarg.arg)
                    _sub_local = set()
                    # lambda 的"body"是单个表达式节点（不是语句列表），
                    # 所以这里统一用 walk 收它内部全部绑定。
                    _collect_bindings([sub] if isinstance(sub, ast.Lambda)
                                      else sub.body, _sub_local)
                    _sub_visible = (visible | _sub_args | _sub_local
                                 | ({sub.name} if hasattr(sub, "name") else set()))
                    _sub_body = ([sub] if isinstance(sub, ast.Lambda)
                                 else sub.body)
                    for name2_, lineno2_ in _loads_in(_sub_body):
                        if name2_ in _sub_visible or name2_.startswith("_"):
                            continue
                        undefined_names.append("%s:%d → %s"
                                               % (f, lineno2_, name2_))

        for node in _tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                _walk_func(node, _visible_top)
            elif isinstance(node, ast.ClassDef):
                # 类体内：类名可见（方法间可互调）
                _cls_visible = _visible_top | {node.name}
                for sub in node.body:
                    if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        _walk_func(sub, _cls_visible)

    results["consistency"]["undefined_names"] = undefined_names

    # ---- 死代码（2026-10-03 补断言）：之前只写进 JSON，**永不影响退出码** ----
    # 为什么要这条：`check_dead_code` 算出 `never_referenced` 却不add_assert
    # ⇒ `core/atomic.py` / `database/digest.py` 那一批"零引用"函数永远不报。
    #
    # ⚠ **刻意用增量口径，而不是"零容忍"**：
    #   实测当前有 2 个真·零引用函数（`repository.backup_state`、
    #   `core/settings.refresh`），它们是**有意的公共 API**（前者是导出外的第二重
    #   保险，后者是清缓存入口），不是垃圾。若断言"必须为零"，上线当天就得红，
    #   而红了的门禁会被 ignore —— 那比没有门禁更糟。
    #   ⇒ 白名单登记这 2 个，**其余任何新增的未引用函数都判红**。
    _DEADCODE_KNOWN = {
        "repository.py": {"backup_state"},   # 有意的公共 API：导出 state.json 之外
                                             # 的第二重保险，目前无生产调用者
        "settings.py": {"refresh"},          # 清配置缓存的公共入口，测试在用
    }
    _dead_offenders = []
    for _f, _info in results["dead_code"].items():
        if not isinstance(_info, dict):
            continue
        _known = _DEADCODE_KNOWN.get(os.path.basename(_f), set())
        for _fn in _info.get("never_referenced") or []:
            if _fn not in _known:
                _dead_offenders.append("%s::%s" % (_f, _fn))
    add_assert("no_new_unreferenced_functions",
               not _dead_offenders,
               "新增的零引用函数 %d 个：%s"
               % (len(_dead_offenders),
                  " | ".join(_dead_offenders[:12])
                  or "（已登记的既有公共 API 不计：repository.backup_state / "
                     "settings.refresh）"))

    # ---- 阶段 1：domain/ 必须是**纯**的（零 IO / 零 ctypes / 零网络 / 零项目内依赖）----
    # 为什么这里用**白名单**、而上面几条门禁都用黑名单：那几条拦的是"已知的坏方向"
    # （越层、绕网关、越界读环境变量），而 domain/ 的存在意义是**一条绝对的边界** ——
    # 它唯一的价值主张就是"给同样的输入永远给同样的输出，不碰外部世界"。
    # 白名单下，将来任何人往纯规则里加 `import json` / `import time` / `import os`
    # 都会被立刻拦下，而不是等到"Android 侧整包搬走时才发现搬不动"。
    # 唯一豁免是 `re`：正则表达式无法避免，且它本身是纯的（不碰 IO）。
    DOMAIN_ALLOWED_STDLIB = ("re",)
    domain_impure = []
    for f in FILES:
        if not f.startswith("domain/"):
            continue
        tree = ast.parse(open(prod_path(f), encoding="utf-8").read(), f)
        for node in ast.walk(tree):
            mods = []
            if isinstance(node, ast.ImportFrom) and node.module:
                mods.append(node.module)
            elif isinstance(node, ast.Import):
                mods.extend(a.name for a in node.names)
            for m in mods:
                if m.split(".")[0] not in DOMAIN_ALLOWED_STDLIB:
                    domain_impure.append("%s:%d → %s" % (f, node.lineno, m))
    results["consistency"]["domain_impure_imports"] = domain_impure

    # 门禁本身也要防"真空通过"：domain/ 被删光或改名，上面那条会一个文件都扫不到、
    # 于是恒绿。这里要求四个模块都在（纯搬移的目标物）。
    DOMAIN_NEEDED = ("domain/__init__.py", "domain/results.py", "domain/backoff.py",
                     "domain/guard.py", "domain/policy.py")
    domain_missing = [f for f in DOMAIN_NEEDED if f not in FILES]
    results["consistency"]["domain_modules_missing"] = domain_missing

    # ---- 唯一数据网关本身必须存在且导出四个规范方法（Phase 2）----
    repo_ok, repo_detail = True, ""
    try:
        from database import repository as _repo
        _need = ("get_state", "save_state", "record_event", "get_history")
        _miss = [m for m in _need if not callable(getattr(_repo, m, None))]
        _inst = [m for m in _need if not callable(getattr(_repo.StateRepository, m, None))]
        repo_ok = (not _miss) and (not _inst) and _repo.REPO is not None
        repo_detail = ("模块级缺=%s / StateRepository 缺=%s"
                       % (_miss or "无", _inst or "无"))
    except Exception as e:                                        # noqa: BLE001
        repo_ok, repo_detail = False, "import 失败：%s" % e
    results["consistency"]["repository_gateway"] = {"ok": repo_ok, "detail": repo_detail}

    # ---- Phase 3：环境变量读取消散（配置系统）----
    # 目标：`os.environ` / `os.getenv` 的**读取**只允许出现在 `core/settings.py`
    # 一处。理由不是洁癖 —— 配置统一之后，"这个值从哪来"必须只有四层
    # （CLI / 环境变量 / config.json / 默认值），而环境变量这一层如果还散落在
    # 各模块里，就等于凭空多出第五、第六个来源，优先级链形同虚设。
    #
    # 白名单（两个例外，都有硬理由，缺一不可）：
    #   1) core/constants.py 读 CAMPUS_AUTOLOGIN_ROOT —— **引导变量**。
    #      它决定 BASE_DIR，BASE_DIR 决定 config.json 在哪儿；
    #      让读配置文件这件事反过来依赖它就是循环依赖。
    #   2) service/winservice.py 写 os.environ[...] —— **写入**不是读取，且必须
    #      发生在 import 任何 core.* 之前（core.constants 在 import 期就靠它定位
    #      data/），那一刻 core.settings 根本还没被 import。
    ENV_READ = re.compile(r"os\.(?:getenv|environ)\b")
    ENV_HUB = "core/settings.py"
    # 引导变量：core/constants.py 里读 `CAMPUS_AUTOLOGIN_ROOT` 的**那一行**。
    # ⚠ 这里必须按**内容**判定而不是按行号 —— constants.py 每次改动行号都会漂，
    #   写死行号的门禁下一次改文件就静默失效（Phase 1 已在 PKG_DIRS 上吃过一次）。
    #   判据：该行同时含 `os.environ` 与 `CAMPUS_AUTOLOGIN_ROOT`。
    BOOTSTRAP_TOKEN = "CAMPUS_AUTOLOGIN_ROOT"
    env_offenders = []
    for f in FILES:
        if f == ENV_HUB:
            continue
        tree = ast.parse(open(prod_path(f), encoding="utf-8").read(), f)
        # os.environ 的**下标写**（Store 上下文）不算读取：那是 winservice 唯一的合法用法
        writes = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store):
                tgt = node.value
                if (isinstance(tgt, ast.Attribute) and isinstance(tgt.value, ast.Name)
                        and tgt.value.id == "os" and tgt.attr == "environ"):
                    writes.add(node.lineno)
        # 引导变量那一行：按"这一行确实在读那个变量名"来放行
        bootstrap_lines = set()
        for i, ln in enumerate(open(prod_path(f), encoding="utf-8").read().splitlines(), 1):
            if ("os.environ" in ln or "os.getenv" in ln) and BOOTSTRAP_TOKEN in ln:
                bootstrap_lines.add(i)
        for node in ast.walk(tree):
            hit = ((isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                    and node.value.id == "os" and node.attr == "environ")
                   or (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                       and isinstance(node.func.value, ast.Name)
                       and node.func.value.id == "os" and node.func.attr == "getenv"))
            if not hit:
                continue
            ln = getattr(node, "lineno", 0)
            if ln in writes or ln in bootstrap_lines:
                continue
            env_offenders.append("%s:%d" % (f, ln))
    results["consistency"]["env_reads_outside_settings"] = env_offenders

    # ---- Phase 3：配置中枢自身必须齐备 ----
    st_ok, st_detail = True, ""
    try:
        from core import settings as _st
        need_keys = ("portal.url", "watch.interval", "log.level",
                     "database.path", "service.enabled")
        miss_k = [k for k in need_keys if k not in _st.SETTINGS_KEYS]
        # 五个键的"覆盖方式"表（五键表是配置系统的单一真相）
        tbl = getattr(_st, "_KEYS", ())
        tbl_bad = [getattr(k, "name", "?") for k in tbl
                   if not (getattr(k, "env", "") and getattr(k, "flag", "")
                           and getattr(k, "const", ""))]
        need_fn = ("get_setting", "settings_explain", "apply_cli", "parse_env_value")
        miss_f = [f for f in need_fn if not callable(getattr(_st, f, None))]
        need_m = ("get", "source", "explain", "bind_argv", "snapshot", "refresh")
        miss_m = [m for m in need_m if not callable(getattr(_st.Settings, m, None))]
        # 默认值必须**调用时**取 constants —— 若在 import 期固化，打桩会静默失效
        st_ok = not (miss_k or tbl_bad or miss_f or miss_m)
        st_detail = ("缺键=%s / 五键表残缺=%s / 缺模块函数=%s / 缺实例方法=%s"
                     % (miss_k or "无", tbl_bad or "无", miss_f or "无", miss_m or "无"))
    except Exception as e:                                        # noqa: BLE001
        st_ok, st_detail = False, "import 失败：%s" % e
    results["consistency"]["settings_gateway"] = {"ok": st_ok, "detail": st_detail}

    # ---- Phase 4：API 层的分层红线（只许依赖 application / core）----
    # 为什么要这条：API 是"给界面用的对外接口"，它一旦开始 import `portal` /
    # `database` / `network`，就等于变成了第二个业务编排者 —— 而 Phase 1 建
    # application 层的全部意义就是"编排只有一处"。到那时改一处认证逻辑要同时改
    # application 和 api 两边，而 API 那边的改动**没有验收覆盖**（测试都在
    # 走 application 的入口），于是变成"改了但没人发现跑偏"。
    # 允许的例外：`core`（纯工具与常量，本来就在最底层）与 `api` 内部互调。
    API_LOW = ("portal", "database", "network")
    api_bypass = []
    for f in FILES:
        if not f.startswith("api/"):
            continue
        tree = ast.parse(open(prod_path(f), encoding="utf-8").read(), f)
        for node in ast.walk(tree):
            mods = []
            if isinstance(node, ast.ImportFrom) and node.module:
                mods.append(node.module)
            elif isinstance(node, ast.Import):
                mods.extend(a.name for a in node.names)
            for m in mods:
                head = m.split(".")[0]
                if head in API_LOW:
                    api_bypass.append("%s:%d → %s" % (f, node.lineno, m))
    results["consistency"]["api_low_level_imports"] = api_bypass

    # ---- Phase 4：API 安全边界（绑定地址 / 端点 / 契约）----
    api_ok, api_detail = True, ""
    try:
        from api import router as _rt
        from api import server as _sv
        _tables = _rt.routes_view()
        need = {("GET", "/api/status"), ("POST", "/api/login"),
                ("GET", "/api/logs"), ("GET", "/api/config")}
        got = {(r["method"], r["path"]) for r in _tables}
        miss = sorted(need - got)
        # 绑定地址：常量必须正好是 127.0.0.1，且 ApiServer 拒绝其它值
        loop_ok = (_sv.LOOPBACK == "127.0.0.1")
        try:
            _sv.ApiServer(host="0.0.0.0")
            reject_ok = False
            reject_why = "传 0.0.0.0 居然没抛 ValueError"
        except ValueError:
            reject_ok, reject_why = True, ""
        except Exception as e:                                     # noqa: BLE001
            reject_ok, reject_why = False, "抛的是 %r 不是 ValueError" % e
        # 路径必须以统一前缀开头
        prefix_ok = all(p.startswith(_sv.API_PREFIX) for (_m, p) in got)
        api_ok = (not miss) and loop_ok and reject_ok and prefix_ok
        api_detail = ("缺端点=%s / LOOPBACK=%s / 拒绝非回环=%s%s / 前缀一致=%s"
                      % (miss or "无", _sv.LOOPBACK, reject_ok,
                         ("（%s）" % reject_why) if reject_why else "", prefix_ok))
    except Exception as e:                                          # noqa: BLE001
        api_ok, api_detail = False, "import 失败：%s" % e
    results["consistency"]["api_security"] = {"ok": api_ok, "detail": api_detail}

    # ---- Phase 5：契约 ↔ 实现一致性（"字段稳定"的唯一可验证形式）----
    # 为什么必须真打一次 API：契约写在 `ui/contract.py` 里，"对得上"这件事
    #   只有把响应体和契约表逐项比对才知道。而漂移的方向有两个 ——
    #   后端少给一个键（前端那一格空白）、后端多给一个键（前端静默丢弃）。
    #   两个方向都要查，只查一个等于没查。
    cc_ok, cc_detail, cc_failed = True, "", []
    try:
        # contract_check 与本文件同目录（tests/harness/）。用 __file__ 推，
        # 写死相对路径会在"从别的目录跑"时 import 失败 —— 而那种失败
        # 表现为一条看不懂的 NameError，比直接报错难查得多。
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import contract_check as _cc
        _ok, _rows = _cc.run(verbose=False)
        cc_failed = [n for n, o, _d in _rows if not o]
        cc_ok = _ok
        cc_detail = ("%d 项核对，%s" % (len(_rows),
                                       "全部一致" if _ok
                                       else "不一致 %d 项：%s"
                                       % (len(cc_failed), "、".join(cc_failed[:6]))))
    except Exception as e:                                          # noqa: BLE001
        cc_ok, cc_detail = False, "import/执行失败：%r" % e
    results["consistency"]["api_contract_vs_backend"] = {
        "ok": cc_ok, "detail": cc_detail, "failed": cc_failed}

    # ---- 断言（写进 JSON + 人可读输出；任一失败 → 退出码 1）----
    script_enc_bad = []
    for f in SCRIPTS:
        v = enc.get(f)
        if not v:
            continue
        bad = []
        if v["bom"]:
            bad.append("BOM")
        if v["lf_only"]:
            bad.append("LF-only(%d)" % v["lf_only"])
        if v["crlf"] == 0 and v["bytes"] > 0:
            bad.append("无 CRLF")
        if bad:
            script_enc_bad.append("%s: %s" % (f, ", ".join(bad)))

    vbs_rec = results["consistency"]["run_hidden_vbs"]
    add_assert("no_hardcoded_drive_letters",
               not hard,
               "扫描 %d 个文件（%d .py + %d .bat/.vbs），命中 %d 处%s"
               % (len(scanned), len(FILES), len(SCRIPTS), len(hard),
                  "：" + " | ".join(hard) if hard else "（白名单 %s 除外）"
                  % ", ".join(sorted("%s:%d" % t for t in HARD_PATH_ALLOW))))
    add_assert("interp_single_source",
               not interp,
               "`py -3` / `C:\\Python313` 只出现在 %s；其它脚本命中 %d 处%s"
               % (", ".join(sorted(INTERP_LITERAL_ALLOW)), len(interp),
                  "：" + " | ".join(interp) if interp else ""))
    add_assert("bat_relaunch_form",
               all(v["sentinel"] and v["single_colon_label"] and not v["pseudo_label"]
                   for v in relaunch.values())
               and results["consistency"]["relaunch_sentinels"]["unique"],
               "含 chcp 65001 的 bat %d 个；哨兵唯一=%s；单冒号标签/独立哨兵异常=%s"
               % (len(relaunch),
                  results["consistency"]["relaunch_sentinels"]["unique"],
                  ", ".join(k for k, v in relaunch.items()
                            if not (v["sentinel"] and v["single_colon_label"]
                                    and not v["pseudo_label"])) or "无"))
    rc_rec = results["consistency"]["bat_relaunch_rc"]
    add_assert("bat_relaunch_rc",
               not rc_rec,
               "%d 个含 chcp 自重启的 bat：自重启后必须紧跟 `exit /b %%ERRORLEVEL%%`；"
               "不合规 %d 个%s"
               % (len(relaunch), len(rc_rec),
                  "：" + " | ".join(rc_rec) if rc_rec else ""))
    ib_rec = results["consistency"]["install_bat_no_credentials"]
    add_assert("install_bat_no_credentials",
               not ib_rec,
               "安装.bat 不触碰凭据（无 --set-password/--is-configured/getpass/"
               "登录调用/账号提示词）且保留计划任务+python_path+--watch；"
               "问题 %d 个%s"
               % (len(ib_rec), "：" + " | ".join(ib_rec) if ib_rec else ""))

    add_assert("scripts_crlf_no_bom",
               not script_enc_bad,
               "%d 个 .bat/.vbs：%s" % (len(SCRIPTS),
                                       "; ".join(script_enc_bad) or "全部 CRLF 无 BOM"))
    add_assert("run_hidden_vbs_minimal",
               bool(vbs_rec.get("exists")) and not vbs_rec.get("log_redirect")
               and not vbs_rec.get("hardcoded_drive") and vbs_rec.get("uses_resolver"),
               "存在=%s 日志重定向=%s 硬编码盘符=%s 走 resolver=%s 纯 ASCII=%s"
               % (vbs_rec.get("exists"), vbs_rec.get("log_redirect"),
                  vbs_rec.get("hardcoded_drive"), vbs_rec.get("uses_resolver"),
                  vbs_rec.get("ascii_only")))

    rp_rec = results["consistency"]["resolve_python_bat"]
    rp_exports = set(rp_rec.get("exports") or [])
    el = results["consistency"]["bat_errorlevel_forms"]
    add_assert("bat_errorlevel_forms",
               not el["offenders"],
               "`if errorlevel`（≥ 语义）命中 %d 处%s；白名单 %d 条%s"
               % (len(el["offenders"]),
                  "：" + " | ".join(el["offenders"]) if el["offenders"] else "",
                  len(el["allowlisted"]),
                  "：" + " | ".join(el["allowlisted"]) if el["allowlisted"] else ""))

    add_assert("resolver_callable_anywhere",
               bool(rp_rec.get("exists")) and rp_rec.get("ascii_only")
               and not rp_rec.get("has_chcp")
               and {"PYEXE", "PYW", "CA_PY", "CA_PY_KIND"} <= rp_exports,
               "存在=%s 纯 ASCII=%s 含 chcp 命令=%s；导出含 PYEXE/PYW/CA_PY/CA_PY_KIND=%s"
               % (rp_rec.get("exists"), rp_rec.get("ascii_only"),
                  rp_rec.get("has_chcp"),
                  {"PYEXE", "PYW", "CA_PY", "CA_PY_KIND"} <= rp_exports))


    # 遗留产物（2026-10-01 P0）：旧界面 exe 不许留在 dist/ 冒充当前产品；
    # 若真还在，dist/README.md 必须有"历史产物 / 不再维护"标注。
    ld = results["consistency"]["legacy_dist"]
    add_assert("legacy_exe_not_masquerading",
               (not ld["dist_exe_present"]) or ld["dist_readme_noted"],
               "dist\\CampusAutoLogin.exe 存在=%s（dist\\README.md 有标注=%s）；"
               "archive\\legacy-dist\\ 有归档=%s；dist 下 .py 副本=%s；服务包在=%s"
               % (ld["dist_exe_present"], ld["dist_readme_noted"], ld["archived_exe"],
                  ", ".join(ld["py_sources_in_dist"]) or "无", ld["service_pkg"]))
    add_assert("no_py_sources_in_dist",
               not ld["py_sources_in_dist"],
               "dist/ 下不得出现 .py 源码副本；实有：%s"
               % (", ".join(ld["py_sources_in_dist"]) or "无"))

    # 脱敏覆盖（P0-2）：账号日志点是**唯一**会打印账号的地方，必须过 mask_account
    add_assert("account_masked_at_log_points",
               not mask_leak,
               "cli/main.py 中「账号 %%s」日志点未过 mask_account 的：%s"
               % (" | ".join(mask_leak) if mask_leak else "无"))

    # 分层方向（R5）：core 是基础层，不许反向依赖任何上层
    add_assert("core_no_upward_import",
               not upward,
               "core/ 反向依赖上层：%s" % (" | ".join(upward) if upward else "无"))

    # 分层方向（Phase 1）：application 编排层不许依赖 cli/ui（表现层）——
    # UI/serve 只许调 application 的入口，编排层永不反过来 import 表现层。
    add_assert("application_no_presentation_import",
               not pres_up,
               "application/ 依赖 cli/ui：%s" % (" | ".join(pres_up) if pres_up else "无"))

    # 分层方向（Phase 2）：service/cli/application/portal 一律经 database/repository.py，
    # 禁直连 store.py / sqlite_store.py —— 那是 state.json 与 campus.db 漂移的根因。
    add_assert("no_storage_bypass_in_upper_layers",
               not bypass,
               "绕过 repository 直连存储模块：%s" % (" | ".join(bypass) if bypass else "无"))

    # 唯一数据网关必须真的存在，且四个规范方法齐备（类上与模块级各一份）
    add_assert("repository_gateway_complete",
               repo_ok,
               "database/repository.py：%s" % repo_detail)

    # Phase 3：环境变量只许 core/settings.py 读（引导变量与 winservice 的写入除外）
    add_assert("no_env_read_outside_settings",
               not env_offenders,
               "越界读取 os.environ/os.getenv 的位置 %d 处%s"
               % (len(env_offenders),
                  "：" + " | ".join(env_offenders) if env_offenders else
                  "（白名单：core/settings.py 独占读取；"
                  "core/constants.py 读引导变量 CAMPUS_AUTOLOGIN_ROOT；"
                  "service/winservice.py 的 os.environ 下标写不算读取）"))

    # 阶段 1：domain/ 是纯业务规则层 —— 零 IO / 零 ctypes / 零项目内依赖。
    # 白名单只有标准库 `re`（正则表达式无法避免，且它本身是纯的）。
    add_assert("domain_is_pure",
               not domain_impure,
               "domain/ 越界 import %d 处%s"
               % (len(domain_impure),
                  "：" + " | ".join(domain_impure) if domain_impure else
                  "（白名单只有标准库 re）"))
    # 防"真空通过"：domain/ 被删光的话上面那条会一个文件都扫不到而恒绿。
    add_assert("domain_modules_present",
               not domain_missing,
               "domain/ 缺模块：%s" % (" | ".join(domain_missing) if domain_missing
                                     else "无（results/backoff/guard/policy 齐备）"))

    # Phase 3：配置中枢齐备（五键 + 四级覆盖方式 + 取值/来源/解释三件套）
    add_assert("settings_gateway_complete",
               st_ok,
               "core/settings.py：%s" % st_detail)

    # Phase 4：API 层只许依赖 application / core，不得直连 portal/database/network
    add_assert("api_no_low_level_import",
               not api_bypass,
               "api/ 越层 import %d 处%s"
               % (len(api_bypass),
                  "：" + " | ".join(api_bypass) if api_bypass else
                  "（api/ 只依赖 application 与 core）"))

    # 2026-10-03 验收：「用了没 import」的机器门禁。
    # 本项目已因此出过一次**用户可见**事故（`--set-password` 必然 NameError），
    # 而且是 `cli/main.py` 里第二次犯同一类（上次 `_CREATE_NO_WINDOW` → 停不掉守望）。
    # 两次都靠"记得住"来防，没守住⇒ 这里换成 AST 扫描。
    # ⚠ 判据刻意保守（只报 Load、放过 `_` 前缀、推导式就地豁免）：
    #   **宁漏报不误报** —— 一旦误报，这条文��就会被 ignore，真问题反而看不见了。
    add_assert("no_undefined_names",
               not undefined_names,
               "读了但本模块未绑定（也没 import）的名字 %d 处%s"
               % (len(undefined_names),
                  "：" + " | ".join(undefined_names[:12])
                  + (" …（共 %d 处）" % len(undefined_names) if len(undefined_names) > 12 else "")
                  if undefined_names else "（各模块可见绑定内）"))

    # 2026-10-03 F8：门禁"防真空"的一条 —— **每个包都必须登记进 `_PROJECT_PKGS`**。
    #
    # 登记它是为了验收沙箱：`sandbox_util.load()` 靠给模块属性赋值（`A.BASE_DIR = <沙箱>`）
    # 重定向数据目录，**广播的判据是「名字在该模块 `__dict__` 里」**。漏登记的包
    # 收不到广播 ⇒ 它的路径常量指向**生产** `data/`。
    # "新增包要登记四处"这句注释已经踩坑三次（`sandbox_util.py:57-59` 有记录），
    # 所以这里把它变成机器断言，而不是继续靠人记。
    try:
        import autologin as _A
        _ppkgs = tuple(getattr(_A, "_PROJECT_PKGS", ()))
    except Exception as e:                            # noqa: BLE001 —— 读不到就判红，不真空通过
        _ppkgs = ()
    _pkg_missing = [p for p in PKG_DIRS if p not in _ppkgs]
    add_assert("project_pkgs_complete",
               bool(_ppkgs) and not _pkg_missing,
               "_PROJECT_PKGS 缺 %d 个包%s（这会让沙箱的 BASE_DIR 广播收不到它们，"
               "测试就会写真实 data/）"
               % (len(_pkg_missing), "：" + "、".join(_pkg_missing)
                  if _pkg_missing else "（%d 个包全已登记）" % len(PKG_DIRS)))

    # Phase 4：API 安全边界（只绑 127.0.0.1 · 四端点齐 · 统一前缀）
    add_assert("api_security_boundary",
               api_ok,
               "src/api/：%s" % api_detail)

    # Phase 5：契约（ui/contract.py 第 7 节）↔ 实现（api/）逐项一致。
    # 报红意味着：前端按契约解析会拿到空白/错值，或后端加键没人同步契约。
    add_assert("api_contract_matches_backend",
               cc_ok,
               "ui/contract.py ↔ src/api/：%s" % cc_detail)


# -------------------------------------------------------- 7. 安装器自检
# 2026-10-08：安装完成后要 `schtasks /Run` 拉起守望，而守望是**单实例**的（命名
# 互斥体 CampusNetAutoLogin-Watch）。升级安装时若旧版本 watcher 还在跑（且它来自
# 另一个安装根目录，`--watch-stop` 够不着），安装器会盲等 45 秒才报一句笼统的
# "Backend failed to start"，用户得不到任何可行动的提示。
#
# 安装器是 [Code] Pascal，跑不动单测 —— 这里把它的**结构**钉成断言防回归；
# 行为侧（互斥体真的能探出 absent / held）由 tests/harness/service_unit.py 覆盖。
ISS_PATH = os.path.join(PROD, "scripts", "installer", "campus_link.iss")
MUTEX_HELPER = os.path.join(PROD, "scripts", "installer", "check_watch_mutex.py")


def _iss_stmts(code):
    """把 [Code] 正文按 `;` 切成语句块。

    用来判"某条 SelfCheckMsg 语句里有没有写死日志文件名"—— 必须容忍跨行
    （`... + #13#10 +` 的续行），按 `;` 切正好。中文文案里的分号是全角 `；`，
    不会把语句切断。
    """
    return [s for s in code.split(";") if s.strip()]


def _iss_no_comments(code):
    """丢弃**整行注释**（`//` 开头）后的正文。

    ⚠ 只丢整行注释，**不做**行内 `//` 截断 —— 内嵌 verifier 的字符串字面量里
    有 `http://127.0.0.1`，行内截断会把它的源码切断。注释里可以自由地引用旧
    文案做说明，断言只看会被执行的部分。
    """
    return "\n".join(ln for ln in code.splitlines()
                     if not ln.strip().startswith("//"))


def check_installer():
    if not os.path.isfile(ISS_PATH):
        add_assert("installer_selfcheck_exists", False,
                   "找不到安装器脚本 %s" % ISS_PATH)
        return
    src = open(ISS_PATH, encoding="utf-8", errors="replace").read()
    code = src[src.index("[Code]"):] if "[Code]" in src else src
    code_nc = _iss_no_comments(code)
    stmts = _iss_stmts(code_nc)

    del_i = code.find("DeleteFile(api)")
    run_i = code.find("/Run /TN")
    wait_i = code.find("WaitForApiJson(api, 90)")
    skip_i = code.find("mutexRc <> 4")
    chain_i = code.find("else if not WaitForApiJson(api, 90) then")
    caseb_i = code.find("if mutexRc = 4 then")
    fail_i = code.find("Backend failed to start")

    # ① 启动前清掉陈旧 api.json —— 否则"原地覆盖安装 + 上一版残留的 api.json"
    #    会让 WaitForApiJson（只判 FileExists）**假通过**（本次要修的 D-1）。
    add_assert("installer_clears_stale_api_json_before_start",
               del_i >= 0 and 0 <= del_i < run_i <= wait_i,
               "DeleteFile(api)@%d 必须早于 schtasks /Run@%d 与 WaitForApiJson@%d"
               % (del_i, run_i, wait_i))

    # ② /Run 之前有只读互斥体预检，且助手脚本随包发布（可单测、可用临时名验证）
    helper_ok = os.path.isfile(MUTEX_HELPER)
    pf_i = code.find("mutexRc := ProbeWatchMutex(py)")
    add_assert("installer_has_mutex_preflight_before_run",
               helper_ok and 0 <= pf_i < run_i,
               "scripts/installer/check_watch_mutex.py 存在=%s；"
               "Preflight@%d 早于 /Run@%d" % (helper_ok, pf_i, run_i))

    # ③ 互斥体冲突**不进** 45 秒等待：/Run 被 `mutexRc <> 4` 挡在外面（已有守望时
    #    不 /Run），且 CASE B（mutexRc = 4）分支先于任何 WaitForApiJson。
    add_assert("installer_mutex_conflict_skips_wait",
               0 <= skip_i < run_i and 0 <= caseb_i < wait_i,
               "`mutexRc <> 4`@%d 挡住 /Run@%d；CASE B@%d 先于等待@%d"
               % (skip_i, run_i, caseb_i, wait_i))

    # ④ WaitForApiJson 超时**只**用于 CASE C：全文件只等一次，且那一次挂在
    #    `if mutexRc = 4` 的 else 分支上（= 确实没有互斥体冲突才会走到超时文案）。
    wait_uses = code.count("WaitForApiJson(api, 90)")
    add_assert("installer_wait_timeout_only_for_case_c",
               wait_uses == 1 and 0 <= caseb_i < chain_i <= fail_i,
               "WaitForApiJson(api,90) 调用 %d 次；CASE B@%d → else-if 等待@%d → "
               "'Backend failed to start'@%d" % (wait_uses, caseb_i, chain_i, fail_i))

    # ⑤ 只有日志文件**真的存在**时才向用户推荐 data\autologin.log。
    #    判据：旧的无条件文案已消失；没有任何 SelfCheckMsg 直接写死日志名；
    #    存在一个用 FileExists 把关的 BackendLogHint()。
    old_literal = "日志：data\\autologin.log" in code_nc
    leak = [s.strip().replace("\n", " ")[:90] for s in stmts
            if "SelfCheckMsg :=" in s and "autologin.log" in s]
    guard_ok = ("function BackendLogHint" in code_nc
                and "FileExists(App + '\\data\\autologin.log')" in code_nc)
    add_assert("installer_log_hint_only_if_exists",
               (not old_literal) and (not leak) and guard_ok,
               "旧无条件文案残留=%s；直接写死日志名的 SelfCheckMsg %d 处%s；"
               "BackendLogHint 用 FileExists 把关=%s"
               % (old_literal, len(leak),
                  ("：" + " | ".join(leak)) if leak else "", guard_ok))


def main():
    sys_py = find_system_python()
    check_compile(sys_py)
    check_import(sys_py)
    check_api()
    check_dead_code()
    check_consistency()
    check_installer()

    os.makedirs(EVID, exist_ok=True)
    with open(os.path.join(EVID, "static-audit.json"), "w", encoding="utf-8") as fh:
        json.dump(results, fh, ensure_ascii=False, indent=2)

    L = ["静态审查结果（只读）", "=" * 62, "", "解释器："]
    for k, v in results["interp"].items():
        L.append("  %-7s %s" % (k, v))
    L += ["", "语法编译："]
    for k, v in results["compile"].items():
        L.append("  %-16s %s" % (k, "OK" if v["ok"] else "FAIL %s" % (v["err"] or v["out"])[:200]))
    L += ["", "导入检查："]
    for k, v in results["import"].items():
        L.append("  %-7s %s %s" % (k, "OK" if v.get("ok") else "FAIL",
                                   v.get("out") or v.get("reason") or v.get("err", "")))
        L.append("          依赖=%s" % v.get("deps"))
    L += ["", "契约 ↔ 后端（ui_contract.py vs autologin.py）："]
    for k, v in sorted(results["contract"].items()):
        if k == "_diffs":
            continue
        L.append("  %-34s %s %s" % (k, "OK" if v["ok"] else "不一致!",
                                    "" if v["ok"] else "契约=%s 实现=%s"
                                    % (v.get("contract"), v.get("impl"))))
    if results["contract"]["_diffs"]:
        L.append("  ★ 不一致明细：")
        for d in results["contract"]["_diffs"]:
            L.append("      " + d)
    L.append("  selftest.py 用到的后端接口: %s" % results["autologin_api_selftest"])
    L += ["", "死代码（子串计数 <=1 且不在动态派发白名单）："]
    for k, v in results["dead_code"].items():
        if not isinstance(v, dict) or "never_referenced" not in v:
            continue
        L.append("  %-16s 函数 %d 个；未被引用: %s"
                 % (k, v["functions"], ", ".join(v["never_referenced"]) or "无"))
        if v["dynamic_dispatch_prefixes"]:
            L.append("                   动态派发白名单: %s" % v["dynamic_dispatch_prefixes"])
    L += ["", "一致性："]
    L.append("  目录内 .bat: %s" % ", ".join(results["consistency"]["bats_in_dir"]))
    L.append("  界面交付链路现状: %s" % results["consistency"]["ui_chain"])
    L.append("  契约文件是否纯声明: %s"
             % (results["consistency"]["contract_is_declaration_only"] or "是（无实现）"))
    L.append("  资源存在性: %s" % results["consistency"]["resource_paths"])
    scope = results["consistency"]["hard_path_scan_scope"]
    L.append("  硬编码盘符路径（扫描 %d 个文件 = %d .py + %d .bat/.vbs，白名单 %s）: %s"
             % (len(scope["files_scanned"]), len(FILES), len(SCRIPTS),
                ", ".join(scope["allowlist"]) or "无",
                results["consistency"]["hardcoded_windows_paths"] or "无"))
    L.append("  解释器字面量越界(%s 之外出现 py -3 / C:\\Python313): %s"
             % (", ".join(results["consistency"]["interp_literal_allow"]),
                results["consistency"]["interp_literals_outside_resolver"] or "无"))
    el = results["consistency"]["bat_errorlevel_forms"]
    L.append("  `if errorlevel` 残留（≥ 语义，D10）: %s"
             % (el["offenders"] or "无"))
    L.append("  其中白名单放行: %s" % (el["allowlisted"] or "无"))
    L.append("  chcp bat 重启哨兵: %s"
             % results["consistency"]["relaunch_sentinels"])
    L.append("  自重启返回码传递（应为 `exit /b %%ERRORLEVEL%%`）不合规: %s"
             % (results["consistency"]["bat_relaunch_rc"] or "无"))
    L.append("  run_hidden.vbs: %s" % results["consistency"]["run_hidden_vbs"])
    L.append("  resolve_python.bat: %s" % results["consistency"]["resolve_python_bat"])
    L.append("  遗留产物 dist/: %s" % results["consistency"]["legacy_dist"])
    L.append("  账号日志点未过 mask_account: %s"
             % (results["consistency"]["account_log_points_without_mask"] or "无"))
    L.append("  core 反向依赖上层: %s"
             % (results["consistency"]["core_upward_imports"] or "无"))
    L.append("  阶段 1 domain/ 纯性（白名单只有 re）: %s"
             % (results["consistency"]["domain_impure_imports"] or "无越界 import"))
    L.append("  阶段 1 domain/ 模块齐备: %s"
             % (results["consistency"]["domain_modules_missing"] or "齐备"))
    L.append("  Phase 3 环境变量越界读取: %s"
             % (results["consistency"]["env_reads_outside_settings"] or "无"))
    L.append("  Phase 3 配置中枢: %s" % results["consistency"]["settings_gateway"])
    L.append("  Phase 4 api/ 越层 import: %s"
             % (results["consistency"]["api_low_level_imports"] or "无"))
    L.append("  Phase 4 API 安全边界: %s" % results["consistency"]["api_security"])
    L.append("  Phase 5 契约↔实现: %s" % results["consistency"]["api_contract_vs_backend"])
    L += ["", "编码 / BOM / 行尾（只看异常项）："]
    for name, v in results["consistency"]["encoding"].items():
        flags = []
        if v["bom"]:
            flags.append("有 BOM")
        if v["lf_only"]:
            flags.append("含 LF-only 行(%d)" % v["lf_only"])
        if flags:
            L.append("  %-24s %s" % (name, ", ".join(flags)))
    L.append("  （未列出的文件：无 BOM、全 CRLF 或纯 ASCII）")

    L += ["", "断言（.py + 目录内全部 .bat/.vbs）："]
    failed = [k for k, v in results["assertions"].items() if not v["ok"]]
    for k, v in results["assertions"].items():
        L.append("  [%s] %-28s %s" % ("OK" if v["ok"] else "FAIL", k, v["detail"]))
    L.append("  小结: %d/%d 通过%s"
             % (len(results["assertions"]) - len(failed),
                len(results["assertions"]),
                "；未通过: " + ", ".join(failed) if failed else ""))
    text = "\n".join(str(x) for x in L)

    with open(os.path.join(EVID, "static-audit.txt"), "w", encoding="utf-8") as fh:
        fh.write(text + "\n")
    print(text)
    if not sys_py:
        print("\n[注意] 未找到系统 Python，双解释器对比只跑了 venv 一侧。")
    # 断言失败 = 交付层回归（原来恒返回 0，回归时看不出红）
    if failed:
        print("\n[FAIL] 断言未通过：%s" % ", ".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
