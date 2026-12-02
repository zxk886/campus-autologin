# -*- coding: utf-8 -*-
"""沙箱装配（验收专用，只读生产目录）。

为什么需要沙箱：`autologin.main()` 会写 state.json，`save_conf()` 会改 config.json，
`ui.clear_logs()` 会截断 autologin.log。验收要“实测”，又不能碰生产数据，所以：

  1. 把生产目录里**除 .venv / 验收证据 / __pycache__ 之外**的文件复制到
     `%TEMP%\\calogin-accept\\app\\`
  2. 沙箱里的 config.json 是**合成凭据**（用户名占位 + 现造 DPAPI 密文），
     绝不复制真实账号的密码密文到临时目录
  3. 从沙箱副本 import autologin，模块级 BASE_DIR 自然指向沙箱；
     网络函数、sleep、弹窗、os.startfile 一律打桩
  4. 收尾删除整个沙箱目录

真实凭据的“能否解密”只在 readonly_probe / unit_core 里用**内存读取**方式验证
（`json.load(真实 config.json)` → `get_credentials(conf)`），不落盘、不打印明文。
"""

import hashlib
import importlib
import json                                  # 2026-10-01：watcher_info() 要读生产 state.json
import os                                    #（core-batch-d 复核抓到：原先只在函数内 import，
import re                                    #  2026-10-06：explain_self_writes 的行级判定
import shutil                                 #  module 级没定义 → NameError 被宽 except 吞掉）
import sys
import time

PROD = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# 沙箱目录**按进程号隔离**（2026-10-01）：
#   原来所有 harness 共用 %TEMP%\calogin-accept —— 两个 harness 同时在跑时，
#   后启动的那个 `prepare(clean=True)` 会把前一个的沙箱整个 rmtree 掉，
#   于是出现"单跑绿、并行跑红"的假失败（多 agent / 手动并行时会踩到）。
#   加进程号后缀后各跑各的；`cleanup()` 只清自己那份。
SANDBOX_ROOT = os.path.join(os.environ.get("TEMP", "."),
                            "calogin-accept-%d" % os.getpid())
APP = os.path.join(SANDBOX_ROOT, "app")
SANDBOX_PREFIX = "calogin-accept"          # 供清理历史遗留目录用

# 2026-10-01 目录重组后：生产文件分布在 src/ scripts/ data/ assets/ 下，
# 这里按「相对项目根的路径」列出；复制进沙箱时**取 basename 平铺**到 APP/
# （load() 依赖 APP/autologin.py 这个既有约定，沙箱内不重建目录层级）。
# 同日：ui.py / uikit / 打开界面.bat / 打包.bat / ui_config.json 已移除（界面待重设计），
# 故不再纳入复制清单；改由 ui_contract.py 承担"界面视角的接口契约"。
# 2026-10-01 分层重构：autologin.py 变成兼容门面，真实现在 core/ database/
# network/ portal/ service/ cli/ 各包里 —— 沙箱必须**连整棵包树一起复制**
# （保持目录层级，不摊平），否则门面 import 不到 core.constants 直接就挂。
COPY_TREES = ("application", "core", "database", "network", "portal", "service",
              # 2026-10-02 Phase 4：`api` 必须在这里。少了它的症状极具迷惑性 ——
              # 沙箱照样能跑（api 模块从**生产** src 被 import 进来），
              # 但凡是要给 application 打桩再验证 api 行为的用例，
              # 桩会"打不到"（打在了沙箱那份，生产 api 读的是生产那份），
              # 而表现是"用例红了但看不出为什么"。新增包时漏这一处已经发生过三次。
              "api",
              # 2026-10-02 阶段 1：`domain`（纯业务规则层）必须在清单里。
              # 它是 core.constants / core.campus / portal.login / database.store
              # 的共同上游 —— 沙箱少复制它，**所有**套件都会在 import 期直接挂，
              # 而不是像 api 那次那样悄悄用生产副本。
              # 新增包要登记**四处**（已踩过三次，见 static_audit.PKG_DIRS 的注释）：
              #   ① 本文件 COPY_TREES  ② static_audit.PKG_DIRS
              #   ③ autologin._PROJECT_PKGS  ④ scripts/打包服务.bat 的 --hidden-import
              "domain",
              "cli", "ui")

COPY_NAMES = ("src/autologin.py", "src/selftest.py",
              "scripts/run_hidden.vbs", "scripts/resolve_python.bat",
              "scripts/安装.bat", "scripts/卸载.bat", "scripts/测试.bat",
              "scripts/查看日志.bat", "scripts/安装验证码识别.bat",
              "README.md")
PROD_GUARD = ("data/config.json", "data/state.json", "data/autologin.log",
              # 2026-10-01 补：watch.pid 曾被守望单测删掉（do_watch 退出时会 remove 它），
              # 而 config.json.bak 是保存配置时新产生的备份 —— 两者都该被指纹守卫盯住。
              "data/watch.pid", "data/config.json.bak",
              # 2026-10-01 存储升级：SQLite 库也进指纹守卫（守望会写，归入"守望自有"）
              "data/campus.db")

# 桩里的"当前 SSID"默认给校园网。
# 2026-09-29 起 `main()` 有校园网护栏（非校园 SSID 直接跳过认证），
# 桩要是还报个随便的 SSID，所有走主流程的用例都会被护栏拦掉。
CAMPUS_SSID = "太谷农大-cucc-19343-5G"


# --------------------------------------------------------------------- 工具
def file_fingerprint(path):
    """(大小, mtime_ns, sha256) —— 用于证明生产文件没被验收过程改动。"""
    try:
        st = os.stat(path)
        with open(path, "rb") as fh:
            h = hashlib.sha256(fh.read()).hexdigest()
        return {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "sha256": h}
    except OSError as e:
        return {"error": str(e)}


def prod_guard():
    return {n: file_fingerprint(os.path.join(PROD, n)) for n in PROD_GUARD}


def assert_prod_untouched(before):
    after = prod_guard()
    diffs = [n for n in before if before[n] != after[n]]
    return after, diffs


# ---------------------------------------------------------------------
# 生产侧写者（守护进程）识别 —— 2026-10-01 补
# 为什么需要：`B7.1` / `readonly_probe.R4.2` 断言"生产文件全程未被改动"，但本机
# **可能正跑着守望**：`state.json` 的 `watch.last_tick` 每 15 秒一跳、`autologin.log`
# 会追加 `[守望]` 行 —— 于是同一条用例"3 次连跑 2 绿 1 红"。这不是被测代码的问题，
# 而是**指纹守卫没有区分写者**（整文件 sha256 只答"变了没"，不答"谁写的"）。
#
# 处理原则：**不伪装成通过**。确认守望在跑时，把这类差异显式列出来（含 PID 与
# last_tick），单独归为"守望自有写入"；守望没在跑却在变、或动了 config 之类
# 不该变的东西 → 仍按"未解释差异"报红。要严格验证时先停守望再跑。
# ---------------------------------------------------------------------
WATCHER_OWNED = ("state.json", "autologin.log", "watch.pid",
                 # 2026-10-01 存储升级：守望现在也写 campus.db（每次 save_state 落库）
                 "campus.db")


def watcher_info():
    """生产目录里有没有在跑的守望？返回 {pid, alive, last_tick} 或 None。

    注意：这里**只读生产路径**（`PROD/watch.pid`、`PROD/state.json`），不走
    `autologin` 模块里那些会被沙箱重绑定的全局变量（沙箱用例里 A.STATE_PATH 指向
    沙箱，拿它判断生产写者会得到错误答案）。存活判断复用 A._pid_alive()（纯 PID 函数）。
    """
    pid = None
    errors = []
    try:
        with open(os.path.join(PROD, "data", "watch.pid"), encoding="utf-8") as fh:
            pid = int((fh.read() or "").strip() or 0)
    except FileNotFoundError:
        return None                        # 没有 pid 文件 = 守望没在跑，这是**正常**情况
    except (OSError, ValueError) as e:
        errors.append("watch.pid 读不动：%s" % e)
    if not pid:
        return None
    import sys as _sys                      # 调用方（如 gate.py）未必把生产目录加进 sys.path
    if PROD not in _sys.path:
        _sys.path.insert(0, os.path.join(PROD, "src"))
    import autologin as A
    try:
        if not A._pid_alive(pid):
            return None                    # pid 死了 → 认为没守望（差异会按"未解释"报红，保守）
    except Exception as e:                 # noqa: BLE001
        _sys.stderr.write("[sandbox_util] watcher_info：_pid_alive(%s) 失败：%s\n" % (pid, e))
        return None
    # ⚠ 2026-10-02 修（既有缺陷，Phase 0 的 0.4 顺带发现）：
    #   原先只查「PID 存活」就算"守望在跑"。但 PID 会被系统回收给别的程序 ——
    #   实测就撞上了：watch.pid 记 3896，那个 PID 活着**但已经不是守望**
    #   （watch_status 报 is_watcher=False / "是别的进程，watch.pid 是残留"），
    #   而这里仍返回 alive=True。
    #   后果：classify_prod_diffs 会把所有 watch.pid / state.json 的改动归为
    #   "守望自有"而**静默放过** —— 守望明明没在跑，改动本该报红。
    #   那正是"验收网误判，把真问题藏起来"。所以这里必须**同时核对命令行**。
    is_watcher = None
    try:
        is_watcher = bool(A._pid_is_watcher(A._process_cmdline(pid)))
    except Exception as e:                 # noqa: BLE001
        errors.append("命令行核对失败（按「不是守望」保守处理）：%s" % e)
        is_watcher = False
    if not is_watcher:
        return None                        # PID 活着但不是守望 = 残留，同样没人在写
    last_tick = None
    try:
        with open(os.path.join(PROD, "data", "state.json"), encoding="utf-8") as fh:
            last_tick = (json.load(fh).get("watch") or {}).get("last_tick")
    except Exception as e:                 # noqa: BLE001
        # 2026-10-01：这里原来是 `pass` —— 正是它把"module 级没 import json"这个真 bug
        # 藏了一轮（last_tick 永远 None 还不报错）。**宽 except 不许再静默**。
        errors.append("读 state.json 的 watch.last_tick 失败：%s" % e)
    info = {"pid": pid, "alive": True, "last_tick": last_tick, "is_watcher": True}
    if errors:
        info["errors"] = errors
        _sys.stderr.write("[sandbox_util] watcher_info 有 %d 处失败：%s\n"
                          % (len(errors), "；".join(errors)))
    return info


def classify_prod_diffs(diffs):
    """把 `assert_prod_untouched()` 的差异分成 (守望自有, 未解释)。

    - 守望自有：仅 `WATCHER_OWNED` 里的文件，**且**确认守望真在跑；
    - 未解释：其它任何文件（config.json / config.json.bak …），或守望没跑却在变
      —— 这些必须报红。

    ⚠ 名字口径必须归一（2026-10-01 修，既有缺陷）：`PROD_GUARD` / `prod_guard()`
    里的键是**带目录前缀**的（`data/state.json`），而 `WATCHER_OWNED` 写的是
    **裸文件名**（`state.json`）。以前直接 `n in WATCHER_OWNED` 比对，于是
    **永远匹配不上** —— 只要守望恰好在用例窗口内写了盘，`state.json` / `campus.db`
    就被误报成"未解释差异"（unit_core B7.1 因此时红时绿，实测 3 次跑出 1 次红）。
    B7.1b 的负向对照传的是裸名，正好绕过这个口径差，所以缺陷一直藏着。
    现在按 basename 归一，两种写法都能匹配。
    """
    names = list(diffs or [])
    if not names:
        return [], []
    info = watcher_info()
    if not info:
        return [], names
    owned = {os.path.basename((n or "").replace("\\", "/")) for n in WATCHER_OWNED}

    def _owned(n):
        return os.path.basename((n or "").replace("\\", "/")) in owned

    explained = [n for n in names if _owned(n)]
    unexplained = [n for n in names if not _owned(n)]
    return explained, unexplained


# ---------------------------------------------------------------------
# 验收自身写入判定 —— 2026-10-06 补（v1.0.1 释出轮；既有**自有盲点**）
# 为什么需要：只读命令（`--is-configured` / `--dump-portal` / …）在**每进程首次解析
# 凭据来源**时会往 `data/autologin.log` 追加一行固定句式
# `[YYYY-MM-DD HH:MM:SS] Credential source: <来源>`（产品设计：
# src/database/config.py::_note_source —— "首次解析也记"，不含账号/口令的观测行）。
# 本机生产守望**不在本仓库**时（用户从 release 布局安装：守望从 release 跑，
# repo 的 watch.pid 是死 PID），`watcher_info()` 正确地报"没在跑"，
# `classify_prod_diffs` 便不再把 WATCHER_OWNED 当"守望自有" —— 于是**验收自身**
# 只读命令的那行日志被误报成"未解释差异"（2026-10-06 实测：readonly_probe.R4.2
# 与 api_unit.A6.1 双红；守望在 repo 侧跑时它被整文件宽恕，所以以前没暴露）。
#
# 处理原则（**不放松别的断言**）：只认"**纯追加** + 追加的每一行都命中固定句式"
# 的差异（原长度前缀逐字节相同才算），显式列成"探测自身写入"；改内容、删内容、
# 出现其它任何行、或其它文件 —— 一律留在 diffs 里照旧报红。
# ---------------------------------------------------------------------
_SELF_LOG_LINE = re.compile(
    r"^\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\] Credential source: [^\r\n]*$")


def explain_self_writes(before, after, diffs):
    """把验收自身只读命令的**可判定日志追加**从差异里挑出来。

    返回 `(remaining, self_written)`：`self_written = {文件名: [追加行, ...]}`，
    `remaining` 是仍需 classify / 报红的差异（顺序不变）。
    """
    names = list(diffs or [])
    if not names:
        return [], {}
    owned = {os.path.basename((n or "").replace("\\", "/")) for n in WATCHER_OWNED}
    remaining = []
    self_written = {}
    for n in names:
        b = before.get(n) or {}
        a = after.get(n) or {}
        lines = []
        is_log = os.path.basename((n or "").replace("\\", "/")) in owned
        # 本次探测**新建**的日志文件：新 clone 下来 `data/` 还是空的，探测跑一次
        # autologin.py 就会把它建出来。没有"追加前缀"可比，整份内容都是本次写的，
        # 直接逐行按自身日志格式校验。
        new_file = is_log and "size" not in b and "size" in a
        ok = (is_log and "size" in b and "size" in a and a["size"] > b["size"]
              and "sha256" in b)
        if ok or new_file:
            try:
                with open(os.path.join(PROD, n), "rb") as fh:
                    raw = fh.read()
                if new_file:
                    lines = [ln for ln in raw.decode("utf-8", "replace").splitlines()
                             if ln.strip()]
                    ok = bool(lines) and all(_SELF_LOG_LINE.match(ln) for ln in lines)
                elif hashlib.sha256(raw[:b["size"]]).hexdigest() != b["sha256"]:
                    ok = False                       # 不是纯追加（前缀都变了）→ 报红
                else:
                    lines = [ln for ln in
                             raw[b["size"]:].decode("utf-8", "replace").splitlines()
                             if ln.strip()]
                    ok = bool(lines) and all(_SELF_LOG_LINE.match(ln) for ln in lines)
            except OSError:
                ok = False
        if ok:
            self_written[n] = lines
        else:
            remaining.append(n)
    return remaining, self_written


# --------------------------------------------------------------------- 装配
def prepare(clean=True):
    """复制生产文件到沙箱，并写入合成 config/state/log。返回沙箱 app 目录。"""
    if clean and os.path.isdir(SANDBOX_ROOT):
        shutil.rmtree(SANDBOX_ROOT, ignore_errors=True)
    os.makedirs(APP, exist_ok=True)

    for name in COPY_NAMES:
        src = os.path.join(PROD, name.replace("/", os.sep))
        if not os.path.isfile(src):
            continue
        # 沙箱内平铺：load() 依赖 APP/autologin.py 这一既有约定
        shutil.copy2(src, os.path.join(APP, os.path.basename(name)))

    # 包树：连目录层级一起复制（APP/core/...），门面靠 APP 在 sys.path 上找到它们
    for pkg in COPY_TREES:
        src_dir = os.path.join(PROD, "src", pkg)
        if not os.path.isdir(src_dir):
            continue
        dst_dir = os.path.join(APP, pkg)
        if os.path.isdir(dst_dir):
            shutil.rmtree(dst_dir, ignore_errors=True)
        shutil.copytree(src_dir, dst_dir,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

    # 合成 config.json：用户名沿用（非敏感），密码用**新造的**DPAPI 密文
    import base64
    import ctypes
    import ctypes.wintypes as wt

    class _Blob(ctypes.Structure):
        _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    def _blob(data):
        buf = ctypes.create_string_buffer(data, len(data))
        return _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))

    def dpapi(data):
        out = _Blob()
        if not ctypes.windll.crypt32.CryptProtectData(
                ctypes.byref(_blob(data)), None, None, None, None, 0, ctypes.byref(out)):
            raise ctypes.WinError()
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            ctypes.windll.kernel32.LocalFree(out.pbData)

    import json
    with open(os.path.join(APP, "config.json"), "w", encoding="utf-8") as fh:
        json.dump({
            "username": "sandbox-user",
            "password_dpapi": base64.b64encode(dpapi(b"sandbox-password")).decode("ascii"),
            "source_ip": "",
        }, fh, ensure_ascii=False, indent=2)

    with open(os.path.join(APP, "state.json"), "w", encoding="utf-8") as fh:
        json.dump({"last_ok": "2026-01-01 00:00:00", "last_result": "online",
                   "history": [], "login_count": 0}, fh)
    open(os.path.join(APP, "autologin.log"), "w", encoding="utf-8").close()
    return APP


def load(silent=True):
    """从沙箱副本 import autologin 并打好离线桩（不联网、不弹窗、不弹浏览器）。"""
    assert os.path.isfile(os.path.join(APP, "autologin.py")), "先调用 prepare()"
    # 2026-10-01 分层重构：`core.constants` 这类模块若已被**生产目录**的副本占用，
    # 沙箱里的 autologin 会继续用生产模块 —— 于是"沙箱用例"实际写的是生产文件。
    # 所以先把本项目模块整族从 sys.modules 里清掉，再 import，保证全部来自 APP。
    for _n in [k for k in list(sys.modules)
               if k.split(".")[0] in ("autologin",) + COPY_TREES]:
        sys.modules.pop(_n, None)
    importlib.invalidate_caches()
    # 保证沙箱副本优先于任何其它路径
    sys.path.insert(0, APP)
    import autologin as A
    assert os.path.normcase(os.path.dirname(os.path.abspath(A.__file__))) == os.path.normcase(APP), \
        "autologin 不是从沙箱副本导入的：%s" % A.__file__

    # 路径常量：模块级已指向沙箱，再显式钉一遍防止被别的 import 复用
    A.BASE_DIR = APP
    A.ROOT_DIR = APP          # 重组后代码用 ROOT_DIR 定位 .venv / scripts；沙箱里 root 就是 APP
    A.CONF_PATH = os.path.join(APP, "config.json")
    A.STATE_PATH = os.path.join(APP, "state.json")
    A.LOG_PATH = os.path.join(APP, "autologin.log")
    # 服务生命周期日志（2026-10-01 服务化）：单独一路，也得钉到沙箱里，
    # 否则 `svc_log()` 会写到沙箱外（常量在 import 期按 __file__ 算的路径）。
    A.SERVICE_LOG_PATH = os.path.join(APP, "service.log")

    # 等待类参数归零 + sleep 打桩，离线用例毫秒级完成
    A.WAIT_NET_MAX = 0
    A.WAIT_NET_STEP = 0
    A.OFFLINE_CONFIRM_TRIES = 3
    A.OFFLINE_CONFIRM_STEP = 0
    A.MANUAL_PROMPT_COOLDOWN = 0

    class _TimeShim:
        def __init__(self):
            self.sleeps = []

        def sleep(self, s):
            self.sleeps.append(s)

        def __getattr__(self, k):
            return getattr(time, k)

    shim = _TimeShim()
    A.time = shim
    A._time_shim = shim

    if silent:
        raw_log = A.log

        def quiet_log(msg, echo=True, level="info"):
            # 2026-10-02 Phase 3：`log()` / `svc_log()` 新增了可选的 `level` 关键字
            # （日志级别过滤，默认 "info" = 改造前行为）。**替换 log 的桩必须原样
            # 接受这个参数** —— 否则生产代码里任何 `log(msg, level="debug")`
            # 都会在沙箱里 TypeError，而报错点离原因十万八千里。
            return raw_log(msg, echo=False, level=level)

        A.log = quiet_log

    # 弹出浏览器/外部程序一律打桩
    A._startfile_calls = []
    A.os.startfile = lambda p: A._startfile_calls.append(p)
    A._prompt_calls = []
    raw_prompt = A.prompt_manual_login
    A.prompt_manual_login = lambda url: (A._prompt_calls.append(url), True)[1]
    A._raw_prompt = raw_prompt

    return A


class Stubs(object):
    """把网络/登录结果换成可编程的假实现。"""

    def __init__(self, A):
        self.A = A
        self.calls = {"check_online": [], "do_login": [], "resolve_portal": []}
        self._orig = {}

    def install(self, online_seq=None, portal=None, do_login_result=("登录成功", False, False),
                params=None, ident_seq=None, login_succeeds=True, ssid=CAMPUS_SSID,
                has_response=True, probe_ms=0):
        """`has_response`：桩要对外宣称「探针有没有拿到过真实响应」。

        ⚠ 2026-04 新增。生产侧 `check_online(src, timeout, with_evidence=True)` 会返回
        携带 `has_response` 的证据对象，`login_manager` 的离线复查退避据此决定
        「三址全黑洞时提前收口」。桩必须**同时支持两种调用形态**，否则生产代码
        一加关键字就 `TypeError`：
          · 不带 `with_evidence` ⇒ 返回 `(bool, url)`，**与本桩历史行为逐字相同**；
          · 带 `with_evidence=True` ⇒ 返回带 `as_pair()` / `has_response` /
            `elapsed_ms` 的对象。
        ⚠ **默认 `True` 是保守值**：既有调用方拿到的行为完全不变，
        新逻辑（提前收口）在默认桩下**不生效** ⇒ 不可能悄悄改变任何现有断言。
        要测新逻辑就显式 `has_response=False`。

        `probe_ms`：2026-10-06 Phase 2-A 新增。生产侧 `ProbeEvidence.elapsed_ms`
        （门户探测耗时，口径 B）现在被 `portal_state` 接出来当 `probe_ms` 用，
        桩必须也提供它 —— **桩少一个生产真正读的属性就是"掩盖错误的桩"**
        （本项目已因此返工过）。默认 0 与 `ProbeEvidence.elapsed_ms` 的默认值一致。
        """
        A = self.A
        self._orig = {"check_online": A.check_online, "do_login": A.do_login,
                      "resolve_portal": A.resolve_portal, "net_identity": A.net_identity,
                      "local_ip": A.local_ip, "current_ssid": A.current_ssid,
                      "get_captcha_token": A.get_captcha_token,
                      "get_captcha_image": A.get_captcha_image,
                      "ocr_captcha": A.ocr_captcha}

        portal_url = portal if portal is not None else \
            "http://portal.test/index.wlan?wlanuserip=10.0.0.2&wlanacname=TEST-AC&ssid=TEST-SSID"
        online_list = list(online_seq or [])
        self.state = {"online_n": 0, "after_login_online": login_succeeds,
                      "has_response": has_response, "probe_ms": probe_ms}

        class _StubEvidence(object):
            """`check_online(..., with_evidence=True)` 的替身证据。

            ⚠ 只实现生产侧真正用到的那三个面
            （`as_pair()` / `has_response` / `elapsed_ms`），不模拟别的属性 ——
            桩要保持最小。**生产读什么就必须有什么**：少了 `elapsed_ms`
            会让 `portal_state` 直接 AttributeError，而不是"少一个字段"。
            """

            def __init__(self, pair, has_response, elapsed_ms):
                self._pair = pair
                self.has_response = has_response
                self.elapsed_ms = elapsed_ms

            def as_pair(self):
                return self._pair

        def check_online(src=None, timeout=None, with_evidence=False):
            i = self.state["online_n"]
            self.state["online_n"] += 1
            self.calls["check_online"].append(i)
            if online_list:
                pair = (online_list[min(i, len(online_list) - 1)],
                        (None if online_list[min(i, len(online_list) - 1)] else portal_url))
            else:
                pair = (False, portal_url)
            if with_evidence:
                return _StubEvidence(pair, self.state["has_response"],
                                     self.state["probe_ms"])
            return pair

        p = dict(params if params is not None else {
            "wlanuserip": "10.0.0.2", "wlanacname": "TEST-AC",
            "wlanacip": "1.2.3.4", "ssid": "TEST-SSID"})

        def resolve_portal(src=None, probe=None):
            self.calls["resolve_portal"].append(src)
            return "http://portal.test", dict(p)

        def do_login(base, params, user, pwd, src=None):
            self.calls["do_login"].append({"base": base, "params": params, "user": user})
            return do_login_result

        ident_list = list(ident_seq or [])
        ident_state = {"n": 0}

        def net_identity(src=None, ssid=None):
            # `ssid` 是 2026-10-01 新增的可选入参（main() 复用本轮已读到的 SSID，
            # 省一次 netsh，方案 P2-2）——桩必须接受它，否则调用方 TypeError。
            i = ident_state["n"]
            ident_state["n"] += 1
            if ident_list:
                return ident_list[min(i, len(ident_list) - 1)]
            return ("TEST-SSID", "10.0.0.2")

        A.check_online = check_online
        A.resolve_portal = resolve_portal
        A.do_login = do_login
        A.net_identity = net_identity
        A.local_ip = lambda: "10.0.0.2"
        A.current_ssid = lambda: ssid
        A.get_captcha_token = lambda *a, **k: "token"
        A.get_captcha_image = lambda *a, **k: b"fake-jpeg"
        A.ocr_captcha = lambda img: "1381" if img else None

    def restore(self):
        for k, v in self._orig.items():
            setattr(self.A, k, v)


def read_state(A):
    import json
    try:
        with open(A.STATE_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def read_log(A):
    try:
        with open(A.LOG_PATH, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except Exception:
        return ""


def cleanup():
    shutil.rmtree(SANDBOX_ROOT, ignore_errors=True)
