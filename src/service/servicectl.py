"""service/servicectl.py — 服务的安装 / 卸载 / 启动 / 停止 / 重启 / 状态。

同样**纯 ctypes**（advapi32 + SCM API），不依赖 `pywin32`、不依赖 `sc.exe`
（某些受限环境里 `sc.exe` 会被拦）。所有动作都走服务控制管理器，失败时给出
Win32 错误码与中文说明。

## 先问需求，再选机制（2026-10-02 补充，别反过来）

| 你要的 | 用哪个 | 要密码吗 |
|---|---|---|
| **「用户登录 Windows 后开始认证」** | `scripts\安装.bat` 的**计划任务**（`/SC ONLOGON`，`InteractiveToken`） | **不要** —— 用当前用户的交互令牌跑，不存任何凭据；**账户没设密码也能用** |
| 「**没登录**也要自动认证」（半夜断线自己恢复） | Windows 服务（本文件） | 要。见下面「账户模式」 |

**默认需求是第一种**，所以默认该走计划任务 —— 它与密码无关，也避开了本文档下面
这一整节讨论的所有麻烦。只有明确需要"未登录也认证"时才装服务。

两个机制**不能并存**：它们抢同一个 `WATCH_MUTEX`，必有一个静默退出（`autostart_status()`
会把这种情况报成 `mode="both"` 并提示只留一个）。

## 账户模式（本次最关键的设计岔口）

`dpapi_protect()` 用的是**用户作用域**（`dwFlags=0`），密文只有"当初加密它的那个
Windows 用户"能解开。而服务默认以 `LocalSystem` 运行 —— `SYSTEM` 解不开它。
于是只有两条路：

* `--account user`（**默认，推荐**）—— 服务以**你自己的账户**身份运行。
  现有密文直接可用，**认证代码与 config 一个字都不用改**。安装时需要你的
  Windows 登录密码（Windows 服务的标准做法：密码由 SCM 存进 LSA 机密，
  不落明文、不进注册表明文）。服务在会话 0 运行，所以"用户未登录也运行"照常满足。
* `--account system` —— 以 `LocalSystem` 运行，安装不需要密码，但必须把口令
  用**机器作用域**重新加密（本机任何进程都能解密，保护强度下降）。
  出于安全考虑，这条路**必须显式加 `--allow-machine-scope`** 才允许，
  且迁移动作会写进日志，绝不静默降级。

## 与旧计划任务的关系

服务与计划任务会抢同一个命名互斥体（`WATCH_MUTEX`）。所以安装时默认调用
`schtasks /Delete` 注销 `CampusNet-AutoLogin`（`--no-remove-task` 可关掉）。
"""

import ctypes
import getpass
import os
import re
import subprocess
import sys
import time
from ctypes import wintypes

if __package__ in (None, ""):
    # 被直接执行（`python src/service/servicectl.py`）时把 <root>/src 放进 sys.path，
    # 否则 `import core.*` 找不到 —— 本文件在 src/service/ 下，兄弟包在上两级。
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.constants import TASK_NAME
# 2026-10-03 F4：⚠ 这行 import 是**补上的** —— F4 把 `_try_remove_task` 改成用
# `run_windows_text` 却漏了 import，函数里会抛 NameError；而 service_unit 的
# 三处 install 全传 remove_task=False ⇒ 从不调用它 ⇒ 网关照样全绿（零覆盖）。
from core.proc import run_windows_text
# Phase 3：配置中枢 + 环境变量收口。
# 本模块原先有三处 `os.environ.get`（SystemRoot / WINDIR / USERNAME），
# 现在全部改走 core.settings —— 让「全仓只有 core/settings 读 os.environ」
# 这条约定真正成立（static_audit 的 no_env_read_outside_settings 会核）。
# ⚠ 用 `from core import settings as _S` 而**不是** `from core.settings import ...`：
#   后者在 import 期把函数绑死，验收沙箱的 `A.service_enabled = <桩>` 广播打不到
#   （Phase 2 在 purge 转发层踩过同一个坑）。
from core import settings as _S
from service import winservice as WS

# ---------------------------------------------------------------------------
# SCM 常量
# ---------------------------------------------------------------------------
SC_MANAGER_CONNECT = 0x0001
SC_MANAGER_CREATE_SERVICE = 0x0002

SERVICE_QUERY_CONFIG = 0x0001
SERVICE_QUERY_STATUS = 0x0004
SERVICE_START = 0x0010
SERVICE_STOP = 0x0020
SERVICE_DELETE = 0x10000
SERVICE_CHANGE_CONFIG = 0x0002

SERVICE_CONTROL_STOP = 0x00000001
SC_STATUS_PROCESS_INFO = 0

ERROR_SERVICE_EXISTS = 1073
ERROR_SERVICE_ALREADY_RUNNING = 1056
ERROR_SERVICE_NOT_ACTIVE = 1062
ERROR_INVALID_PASSWORD = 1079
ERROR_INVALID_SERVICE_ACCOUNT = 1057
ERROR_SERVICE_MARKED_FOR_DELETE = 1072

_STATE_TEXT = {
    WS.SERVICE_STOPPED: "已停止",
    WS.SERVICE_START_PENDING: "正在启动",
    WS.SERVICE_STOP_PENDING: "正在停止",
    WS.SERVICE_RUNNING: "运行中",
}

_adv = ctypes.WinDLL("advapi32", use_last_error=True)


class SERVICE_DESCRIPTIONW(ctypes.Structure):
    _fields_ = [("lpDescription", wintypes.LPWSTR)]


class QUERY_SERVICE_CONFIGW(ctypes.Structure):
    _fields_ = [("dwServiceType", wintypes.DWORD),
                ("dwStartType", wintypes.DWORD),
                ("dwErrorControl", wintypes.DWORD),
                ("lpBinaryPathName", wintypes.LPWSTR),
                ("lpLoadOrderGroup", wintypes.LPWSTR),
                ("dwTagId", wintypes.DWORD),
                ("lpDependencies", wintypes.LPWSTR),
                ("lpServiceStartName", wintypes.LPWSTR),
                ("lpDisplayName", wintypes.LPWSTR)]


_adv.OpenSCManagerW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR,
                                wintypes.DWORD]
_adv.OpenSCManagerW.restype = wintypes.HANDLE
_adv.OpenServiceW.argtypes = [wintypes.HANDLE, wintypes.LPCWSTR, wintypes.DWORD]
_adv.OpenServiceW.restype = wintypes.HANDLE
_adv.CreateServiceW.argtypes = ([wintypes.HANDLE, wintypes.LPCWSTR,
                                 wintypes.LPCWSTR, wintypes.DWORD,
                                 wintypes.DWORD, wintypes.DWORD,
                                 wintypes.DWORD, wintypes.LPCWSTR,
                                 wintypes.LPCWSTR, ctypes.c_void_p,
                                 wintypes.LPCWSTR, wintypes.LPCWSTR,
                                 wintypes.LPCWSTR])
_adv.CreateServiceW.restype = wintypes.HANDLE
_adv.DeleteService.argtypes = [wintypes.HANDLE]
_adv.DeleteService.restype = wintypes.BOOL
_adv.StartServiceW.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p]
_adv.StartServiceW.restype = wintypes.BOOL
_adv.ControlService.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p]
_adv.ControlService.restype = wintypes.BOOL
_adv.QueryServiceStatusEx.argtypes = [wintypes.HANDLE, ctypes.c_int,
                                      ctypes.c_void_p, wintypes.DWORD,
                                      ctypes.POINTER(wintypes.DWORD)]
_adv.QueryServiceStatusEx.restype = wintypes.BOOL
_adv.QueryServiceConfigW.argtypes = [wintypes.HANDLE, ctypes.c_void_p,
                                     wintypes.DWORD,
                                     ctypes.POINTER(wintypes.DWORD)]
_adv.QueryServiceConfigW.restype = wintypes.BOOL
_adv.ChangeServiceConfig2W.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                       ctypes.c_void_p]
_adv.ChangeServiceConfig2W.restype = wintypes.BOOL
_adv.CloseServiceHandle.argtypes = [wintypes.HANDLE]
_adv.CloseServiceHandle.restype = wintypes.BOOL
_adv.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                  ctypes.POINTER(wintypes.HANDLE)]
_adv.OpenProcessToken.restype = wintypes.BOOL
_adv.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int,
                                     ctypes.c_void_p, wintypes.DWORD,
                                     ctypes.POINTER(wintypes.DWORD)]
_adv.GetTokenInformation.restype = wintypes.BOOL

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
# ⚠ restype 必须声明成 HANDLE：不声明时 `GetCurrentProcess()` 返回的是 32 位
#   `c_int(-1)`，传进 OpenProcessToken 会被截断成无效句柄（实测 err=6）。同一类
#   64 位句柄截断坑，`service/watch.py::_single_instance` 里已经踩过一次。
_k32.GetCurrentProcess.argtypes = []
_k32.GetCurrentProcess.restype = wintypes.HANDLE
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.CloseHandle.restype = wintypes.BOOL


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------
def log(msg):
    """服务侧动作日志 → `data/service.log`（与守望日志分开，都在 data/ 下）。"""
    try:
        from core.logio import svc_log
        svc_log(msg)
    except Exception:                                        # noqa: BLE001
        pass


def is_admin():
    """当前进程是否已提权。

    走官方支持的令牌查询（`IsUserAnAdmin` 是未文档化接口，不用它）。
    """
    try:
        TOKEN_QUERY, TokenElevation = 0x0008, 20
        tok = wintypes.HANDLE()
        if not _adv.OpenProcessToken(_k32.GetCurrentProcess(), TOKEN_QUERY,
                                     ctypes.byref(tok)):
            return False
        try:
            val = wintypes.DWORD()
            size = wintypes.DWORD()
            if not _adv.GetTokenInformation(tok, TokenElevation,
                                            ctypes.byref(val),
                                            ctypes.sizeof(val),
                                            ctypes.byref(size)):
                return False
            return bool(val.value)
        finally:
            _k32.CloseHandle(tok)
    except Exception:                                        # noqa: BLE001
        return False


def _open_scm(access=SC_MANAGER_CONNECT):
    return _adv.OpenSCManagerW(None, None, access)


def _open_service(name, access):
    scm = _open_scm(SC_MANAGER_CONNECT)
    if not scm:
        return None, None, ctypes.get_last_error()
    h = _adv.OpenServiceW(scm, name, access)
    if not h:
        err = ctypes.get_last_error()
        _adv.CloseServiceHandle(scm)
        return None, None, err
    return scm, h, 0


def resolve_binary(root):
    """服务要跑的二进制：**优先打包好的 exe**，否则退回项目 `.venv` 的 python。

    返回 `(argv 前缀列表, 形态说明)`；两者都找不到返回 `(None, None)`。
    """
    for p in (os.path.join(root, "dist", "CampusAutoLoginService",
                           "CampusAutoLoginService.exe"),
              os.path.join(root, "dist", "CampusAutoLoginService.exe")):
        if os.path.isfile(p):
            return [p], "exe"
    py = os.path.join(root, ".venv", "Scripts", "python.exe")
    script = os.path.join(root, "src", "service", "winservice.py")
    if os.path.isfile(py) and os.path.isfile(script):
        return [py, script], "python"
    return None, None


def status(name=WS.SERVICE_NAME):
    """查询服务现状。**不需要管理员**（只申请 SC_MANAGER_CONNECT）。

    返回 dict：`installed` / `state` / `state_text` / `pid` / `binary` /
    `start_type` / `account` / `display`。
    """
    out = {"installed": False, "name": name}
    scm, h, err = _open_service(name, SERVICE_QUERY_STATUS | SERVICE_QUERY_CONFIG)
    if not h:
        out["error"] = err
        return out
    try:
        buf = WS.SERVICE_STATUS_PROCESS()
        need = wintypes.DWORD()
        if _adv.QueryServiceStatusEx(h, SC_STATUS_PROCESS_INFO,
                                     ctypes.byref(buf), ctypes.sizeof(buf),
                                     ctypes.byref(need)):
            out["installed"] = True
            out["state"] = buf.dwCurrentState
            out["state_text"] = _STATE_TEXT.get(buf.dwCurrentState,
                                                "未知(%d)" % buf.dwCurrentState)
            out["pid"] = buf.dwProcessId if buf.dwCurrentState == \
                WS.SERVICE_RUNNING else 0
            out["accepts_stop"] = bool(buf.dwControlsAccepted
                                       & WS.SERVICE_ACCEPT_STOP)
        need = wintypes.DWORD()
        _adv.QueryServiceConfigW(h, None, 0, ctypes.byref(need))
        if need.value:
            raw = ctypes.create_string_buffer(need.value)
            if _adv.QueryServiceConfigW(h, raw, need.value, ctypes.byref(need)):
                cfg = ctypes.cast(raw, ctypes.POINTER(QUERY_SERVICE_CONFIGW)).contents
                out["binary"] = cfg.lpBinaryPathName
                out["account"] = cfg.lpServiceStartName or "LocalSystem"
                out["display"] = cfg.lpDisplayName
                out["start_type"] = {2: "自动", 3: "手动", 4: "禁用"}.get(
                    cfg.dwStartType, str(cfg.dwStartType))
    finally:
        _adv.CloseServiceHandle(h)
        if scm:
            _adv.CloseServiceHandle(scm)
    return out


def _task_script_target(path):
    """从任务定义 XML 里抠出**要跑的脚本**路径；读不到 / 解析不出 → `None`（不作判定）。

    Task Scheduler 的任务文件是 UTF-16 XML；`<Command>` 是解释器（pythonw.exe），
    真正的脚本在 `<Arguments>` 里（如 `"<项目根>\\autologin.py" --watch`）。
    所以只认「以 `.py` 结尾的 token」，解释器不算。解码顺序 utf-16 → utf-8：
    解不出标签就返回 None，调用方按"未知"处理，**绝不因读不到而误报坏**。

    2026-10-01 全面验收发现的教训：任务文件在 ≠ 任务能跑 —— 目录重组后
    `autologin.py` 搬进 `src/`，任务还指着旧路径，开机必然静默失败。
    """
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError:
        return None
    text = ""
    for enc in ("utf-16", "utf-8-sig", "utf-8"):
        try:
            text = raw.decode(enc)
            break
        except (UnicodeDecodeError, ValueError):
            continue
    if "<Command>" not in text and "<Arguments>" not in text:
        return None                      # 解码成了乱码 / 不是任务 XML → 不判定
    m_arg = re.search(r"<Arguments>(.*?)</Arguments>", text, re.S)
    m_cmd = re.search(r"<Command>(.*?)</Command>", text, re.S)
    tokens = (m_arg.group(1).split() if m_arg else [])
    if m_cmd:
        tokens.append(m_cmd.group(1))
    for tok in tokens:
        cand = tok.strip().strip('"').strip("'")
        if cand.lower().endswith(".py"):
            return cand
    return None


def task_status(name=None):
    """旧计划任务（`CampusNet-AutoLogin`）是否还注册着、**目标脚本还在不在**。不需要管理员。

    `installed` 判据是任务**定义文件**在不在（`%SystemRoot%\\System32\\Tasks\\<名>`）：
    `schtasks /Query` 在受限环境里会被拦（本项目沙箱实测发生过），而
    "文件在不在"既拿得到又不挑环境 —— 与 `selftest.py` 的判定口径一致。

    ⚠ 路径用 `core.settings.system_root()`（Phase 3 收口），**不写死盘符**：
    写死会被 static_audit 当"本机硬编码路径"报出来（那条检查是有意留着的，
    不该为这个开白名单）。

    额外字段（2026-10-01 全面验收补）：`script`（XML 里抠出的 .py 目标，未知为 None）、
    `script_exists`（True/False；相对路径或解析不出为 None）、
    `target_missing`（**绝对路径且不存在**才 True —— 只有能确凿证明坏了才报坏）。
    """
    name = name or TASK_NAME
    root = _S.system_root()
    path = os.path.join(root, "System32", "Tasks", name) if root else ""
    installed = bool(path) and os.path.isfile(path)
    out = {"installed": installed, "name": name, "path": path,
           "script": None, "script_exists": None, "target_missing": False}
    if installed:
        script = _task_script_target(path)
        if script:
            out["script"] = script
            if os.path.isabs(script):
                out["script_exists"] = os.path.isfile(script)
                out["target_missing"] = not out["script_exists"]
    return out


def autostart_conflict_warning(name=WS.SERVICE_NAME):
    """服务与计划任务**并存**时的提醒行（空列表 = 没问题）。

    ## 为什么把文案放在 Python 而不是 `安装.bat`

    `安装.bat` 需要在注册计划任务前判断"是不是已经装了服务"（两者抢同一个
    `WATCH_MUTEX`，并存必有一个**静默退出** —— 最难排查的那种失败）。
    但让批处理去解析 Python 的中文输出太脆（编码 / 空格 / 换行都可能是坑），
    而在 bat 里写 `for /f` 抓 stdout 又要处理 `usebackq`／`^>` 一堆转义。

    所以判定和文案**全部留在这一侧**，脚本只负责调用并原样打印。
    附带好处：这段能像别的纯判定一样被离线断言钉住（`service_unit` 的 I3 组），
    而 bat 里的逻辑永远只能靠肉眼 review。
    """
    st = autostart_status(name)
    if st["mode"] == "both":
        return ["  [注意] 检测到「服务 + 计划任务」同时存在，会有一个静默退出。",
                "         二选一：只需「登录后认证」 → 双击 卸载服务.bat；",
                "                 需要「没登录也认证」 → 双击 卸载.bat。"]
    if st["mode"] == "service":
        # 用户上一次装过服务（或试装过）。这时再注册计划任务就会踩到互斥体冲突。
        return ["  [注意] 检测到已装 Windows 服务 CampusAutoLoginService。",
                "         现在再注册计划任务会让两者并存、抢同一个命名互斥体。",
                "         · 只需要「登录后认证」：先双击 卸载服务.bat，再跑本脚本。",
                "         · 确实要「没登录也认证」：别跑本脚本，直接用 安装服务.bat。"]
    return []


def autostart_status(name=WS.SERVICE_NAME):
    """开机自启现状：Windows 服务 + 旧计划任务（**不需要管理员**）。

    返回 dict：`mode`（`service`/`task`/`both`/`none`）· `ok` · `text` ·
    `service`（`status()` 的结果）· `task`（`task_status()` 的结果）。

    `both` 是**异常态**：服务与计划任务抢同一个 `WATCH_MUTEX`，必有一个静默退出 ——
    所以安装服务时默认会注销旧任务（`_try_remove_task`）。面板如实报出来，
    并给出一句"只留一个"的处置建议。

    `ok` 的含义是"**开机后真的会自动跑起来**"，因此启动类型是"手动"的服务算不 ok
    （能手动起，但开机不会起）；启动类型读不到（查询失败）时**不作否定判断**，
    避免把"查不到"变成"报错"。
    """
    svc = status(name)
    task = task_status()
    if svc.get("installed") and task["installed"]:
        mode = "both"
    elif svc.get("installed"):
        mode = "service"
    elif task["installed"]:
        mode = "task"
    else:
        mode = "none"

    ok = mode in ("service", "task")
    if mode == "service":
        start_type = svc.get("start_type")
        state_text = svc.get("state_text") or "状态未知"
        text = "Windows 服务（%s，启动类型 %s）" % (state_text, start_type or "未知")
        if start_type and start_type != "自动":
            ok = False
            text += " —— 非「自动」启动，开机不会自动跑"
    elif mode == "task":
        script = task.get("script")
        if task.get("target_missing"):
            # 2026-10-01 全面验收：任务文件在 ≠ 任务能跑。目录重组后旧任务还指着
            # `"<root>\autologin.py"`（已搬进 src/）—— 照旧报绿就是骗人。
            #
            # 2026-10-02：**修好它的路不需要任何密码**。以前的文案把"改装 Windows
            # 服务"写成并列的替代方案，等于把用户引到"要向我要登录密码"那条岔路上
            # （而且账户没设密码时那条路根本走不通）。按需求分层重写：
            # 登录后认证 = 计划任务（零密码）；只有"不登录也认证"才需要服务。
            ok = False
            text = ("计划任务指向的脚本不存在（%s）—— 开机不会自动认证；"
                    "以管理员重跑 scripts\\安装.bat 即可修好（**不需要任何密码**）。"
                    "只有在你需要「没登录也自动认证」时才该改用 Windows 服务 —— "
                    "那条路要求该账户设了登录密码" % (script or "未知路径"))
        else:
            text = "计划任务（登录后启动；服务未安装）—— 满足「登录后自动认证」，不需密码"
    elif mode == "both":
        text = ("服务与计划任务**同时存在**（冲突：两者抢同一互斥体，会有一个静默退出）"
                "—— 只留一个：需要「不登录也认证」就注销任务留服务；"
                "只需要「登录后认证」就卸载服务留任务")
    else:
        text = ("未配置开机自启。只需要「登录后自动认证」→ 跑一次 scripts\\安装.bat"
                "（计划任务，**不需要任何密码**）；"
                "需要「没登录也认证」→ 装 Windows 服务（要求账户设了登录密码）")
    return {"mode": mode, "ok": ok, "text": text, "service": svc, "task": task}


# ---------------------------------------------------------------------------
# 口令：机器作用域迁移（仅 --account system 用）
# ---------------------------------------------------------------------------
def migrate_credential_to_machine_scope(root=None):
    """把用户作用域口令**另存**一份机器作用域密文（`password_dpapi_machine`）。

    为什么不原地替换：原密文留给"以用户身份运行"的路径照样能用，两条路互不影响；
    真要撤销，删掉这个字段即可（`drop_machine_scope_credential`）。

    **必须在以用户身份运行安装程序时执行** —— 只有当前用户能解开
    `password_dpapi`，服务切到 SYSTEM 之后就再也读不出来了。
    """
    import base64
    try:
        # 直接导具体模块而不是 `import autologin`（门面）：服务侧只需要这两个能力，
        # 少一层依赖，打包时也少一个必须显式 collect 的入口。
        from core.crypto import dpapi_protect_machine, dpapi_unprotect
        from database.config import update_conf
        _r = {"err": None}

        def _mutate(conf):                # 读-判-改整段在写锁内（MI-4B）
            if not conf.get("password_dpapi"):
                _r["err"] = "config.json 里没有 password_dpapi，先配置账号密码"
                return False              # 无变更 → 不写盘（与旧的早返回一致）
            try:
                plain = dpapi_unprotect(base64.b64decode(conf["password_dpapi"]))
            except Exception as e:                           # noqa: BLE001
                _r["err"] = ("解不开现有口令（%s）—— 说明当前用户不是当初加密它的那个用户" % e)
                return False
            conf["password_dpapi_machine"] = base64.b64encode(
                dpapi_protect_machine(plain)).decode("ascii")

        changed, _conf = update_conf(_mutate)   # 读-改-写整段在写锁内
        if not changed:
            return False, _r["err"]
        log("[服务] 已生成机器作用域口令（服务以 LocalSystem 运行所需）")
        return True, "已写入机器作用域口令"
    except Exception as e:                                   # noqa: BLE001
        return False, "迁移口令失败：%r" % (e,)


def drop_machine_scope_credential():
    """撤销机器作用域口令（回到纯用户作用域）。"""
    try:
        from database.config import update_conf

        def _mutate(conf):                # 读-判-改整段在写锁内（MI-4B）
            if "password_dpapi_machine" not in conf:
                return False              # 本来就没有 → 不写盘（幂等，与旧的早返回一致）
            conf.pop("password_dpapi_machine", None)

        changed, _conf = update_conf(_mutate)   # 读-改-写整段在写锁内
        if not changed:
            return True, "本来就没有机器作用域口令"
        log("[服务] 已删除机器作用域口令")
        return True, "已删除"
    except Exception as e:                                   # noqa: BLE001
        return False, "删除失败：%r" % (e,)


# ---------------------------------------------------------------------------
# 安装 / 卸载
# ---------------------------------------------------------------------------
def _try_remove_task(print_fn=print):
    """注销旧计划任务（与服务抢互斥体）。失败只提示，不影响服务安装。

    ⚠ 2026-10-03 F4：原来这里是 `text=True` 且**不带 encoding**，而本函数
    **恰恰要把 stderr 拼进日志**（`schtasks` 的错误提示是中文 GBK）⇒ 解码失败
    会把一条"注销失败"变成一句莫名其妙的 `UnicodeDecodeError`。
    同时去掉了硬编码的 `creationflags=0x08000000` —— 全仓其余调用点都用
    `core.constants._CREATE_NO_WINDOW`（值相同，行为不变）。
    """
    # timeout=20：与 `_process_cmdline` 的取值一致。⚠ 下面那句"起不来 / 超时"里的
    # **"超时"此前永远不会发生**（`run_windows_text` 不传 timeout = 不设超时），
    # 本轮把它真正启用 —— 文案承诺的能力与代码行为必须一致。
    r = run_windows_text(["schtasks", "/Delete", "/TN", TASK_NAME, "/F"], timeout=20)
    if r is None:
        log("[服务] 注销计划任务 %s 异常：起不来 / 超时" % TASK_NAME)
        return False, "schtasks 调用失败"
    ok = r.returncode == 0
    log("[服务] 注销计划任务 %s：%s" % (TASK_NAME, "成功" if ok else
                                      "失败 rc=%s %s" % (r.returncode,
                                                         (r.stderr or "").strip()[:120])))
    return ok, (r.stdout or r.stderr or "").strip()


def install(account="user", username=None, password=None, root=None,
            allow_machine_scope=False, remove_task=True, start_after=True,
            name=WS.SERVICE_NAME, binary=None, print_fn=print):
    """安装并（默认）启动服务。返回 `(ok, message)`。

    `binary` 是**测试缝**（与 `ServiceHost(worker=…)` 同性质）：允许用一个替身
    二进制把 SCM 注册/启停全链路真跑一遍，而不必把真实守望拉起来去动生产状态。
    生产路径不传它，走 `resolve_binary()`。
    """
    root = os.path.abspath(root or WS._derive_root())
    # Phase 3：`service.enabled` 配置项。关掉以后**拒绝注册新服务**并说清原因，
    # 而不是装一个跑起来却不认证的东西（那比装不上更难排查）。
    # 位置刻意放在 is_admin() 之前 —— 没配置就装不上的话，先说配置的事，
    # 免得用户以为是权限问题去折腾 UAC。
    if not _S.service_enabled():
        return False, ("service.enabled=0，已按配置拒绝安装服务。\n"
                       "  配置来源优先级：--service=1 > CAMPUS_SERVICE_ENABLED=1 > "
                       "config.json 的 settings.service.enabled。\n"
                       "  确实要装的话，显式加 --service=1 覆盖。")
    if not is_admin():
        return False, ("需要管理员权限。请右键用「以管理员身份运行」执行 "
                       "scripts\\安装服务.bat")

    st = status(name)
    if st.get("installed"):
        return False, ("服务 %s 已存在。先卸载：--uninstall（或双击 卸载服务.bat）"
                       % name)

    if binary:
        # 允许传单个路径或 argv 前缀列表（python.exe + 脚本 需要后者）
        prefix = binary if isinstance(binary, (list, tuple)) else [binary]
        argv_prefix, form = [os.path.abspath(b) for b in prefix], "替身（测试）"
    else:
        argv_prefix, form = resolve_binary(root)
    if not all(os.path.isfile(b) for b in argv_prefix):
        return False, ("服务二进制不存在：%s\n"
                       "  （CreateServiceW 不会校验路径，装上去也只会在启动时失败）"
                       % " ".join(argv_prefix))
        return False, ("找不到可用的服务二进制：既没有打包好的 "
                       "dist\\CampusAutoLoginService\\CampusAutoLoginService.exe，"
                       "也没有 .venv\\Scripts\\python.exe + src\\service\\winservice.py。"
                       "先跑 scripts\\打包服务.bat，或确认 .venv 完好。")
    binpath = subprocess.list2cmdline(list(argv_prefix) + ["--root", root])

    if account == "system":
        if not allow_machine_scope:
            return False, (
                "以 LocalSystem 运行必须显式加 --allow-machine-scope。\n"
                "  原因：SYSTEM 解不开用户作用域的 DPAPI 口令，必须把它改用\n"
                "  「机器作用域」重新加密 —— 那意味着**本机任何进程都能解开它**，\n"
                "  保护强度低于现在。如果你只是想省下输入密码，用默认的\n"
                "  --account user（服务以你自己的账户运行）就没有这个问题。")
        start_name, pwd = None, None
    else:
        win_user = _S.current_user()
        start_name = "." + chr(92) + (username or win_user or "")
        if not username and not win_user:
            return False, "拿不到当前用户名，请显式传 --user <账户名>"
        pwd = password
        if not pwd:
            print_fn("以账户 %s 运行服务，需要该账户的 Windows 登录密码"
                     "（由服务控制管理器存进 LSA 机密，不落明文）：" % start_name)
            pwd = getpass.getpass("  密码：")
        if not pwd:
            return False, "没有提供密码，已取消"

    scm = _open_scm(SC_MANAGER_CREATE_SERVICE)
    if not scm:
        return False, "打开服务控制管理器失败（err=%d），确认已提权" % ctypes.get_last_error()

    h = None
    try:
        h = _adv.CreateServiceW(
            scm, name, WS.SERVICE_DISPLAY_NAME,
            SERVICE_QUERY_CONFIG | SERVICE_QUERY_STATUS | SERVICE_START
            | SERVICE_STOP | SERVICE_DELETE | SERVICE_CHANGE_CONFIG,
            WS.SERVICE_WIN32_OWN_PROCESS, WS.SERVICE_AUTO_START,
            WS.SERVICE_ERROR_NORMAL, binpath, None, None, None,
            start_name, pwd)
        if not h:
            err = ctypes.get_last_error()
            hint = {ERROR_SERVICE_EXISTS: "服务名已被占用",
                    ERROR_INVALID_PASSWORD: (
                        "账户密码不对，**或者该账户根本没有设密码**。\n"
                        "     · 要的是「本机账户的登录密码」，不是 PIN / 指纹 / 头像；\n"
                        "     · 如果这个账户没设密码：Windows 默认策略 "
                        "`LimitBlankPasswordUse=1` 会拒绝空密码的非控制台登录，"
                        "服务这条路**走不通**（本机实测该策略 = 1）。\n"
                        "       只需要「登录后自动认证」的话，用 scripts\\安装.bat 的"
                        "计划任务即可 —— **不需要任何密码**，这才是默认该走的路；\n"
                        "       确实需要「没登录也认证」才改用 --account system "
                        "--allow-machine-scope（免密码，但口令改为机器作用域，"
                        "本机任何进程都能解开）。"),
                    ERROR_INVALID_SERVICE_ACCOUNT: "账户名不对"}.get(err, "")
            return False, "CreateServiceW 失败：err=%d %s" % (err, hint)
        log("[服务] 已创建服务 %s（二进制=%s，账户=%s，启动=%s）"
            % (name, binpath, start_name or "LocalSystem", form))

        # 描述
        desc = SERVICE_DESCRIPTIONW(WS.SERVICE_DESCRIPTION)
        _adv.ChangeServiceConfig2W(h, WS.SERVICE_CONFIG_DESCRIPTION,
                                   ctypes.byref(desc))
        # 崩溃自动重启（3 次，各隔 10 秒）：长期运行的服务不该因为一次异常就
        # 永久停摆 —— 守望本身已吃掉绝大多数异常，这层兜的是进程级崩溃。
        actions = (WS.SC_ACTION * 3)()
        for i in range(3):
            actions[i].Type = WS.SC_ACTION_RESTART
            actions[i].Delay = 10000
        fa = WS.SERVICE_FAILURE_ACTIONSW(86400, None, None, 3, actions)
        _adv.ChangeServiceConfig2W(h, WS.SERVICE_CONFIG_FAILURE_ACTIONS,
                                   ctypes.byref(fa))

        if account == "system":
            ok, msg = migrate_credential_to_machine_scope(root)
            if not ok:
                _adv.DeleteService(h)
                return False, "迁移口令失败，已回滚服务注册：%s" % msg

        if remove_task:
            ok, detail = _try_remove_task(print_fn)
            if not ok:
                print_fn("  ⚠ 注销计划任务未成功，请手工执行："
                         "schtasks /Delete /TN \"%s\" /F" % TASK_NAME)
    finally:
        if h:
            _adv.CloseServiceHandle(h)
        _adv.CloseServiceHandle(scm)

    if start_after:
        ok, msg = start(name)
        if not ok:
            return False, "服务已装好但启动失败：%s" % msg

    st = status(name)
    return True, ("服务已安装并启动：%s（%s，账户 %s）"
                  % (name, st.get("state_text"), st.get("account")))


def uninstall(name=WS.SERVICE_NAME, print_fn=print):
    """停止并删除服务。**配置文件与数据不动**。"""
    if not is_admin():
        return False, "需要管理员权限（请以管理员身份运行 scripts\\卸载服务.bat）"
    st = status(name)
    if not st.get("installed"):
        return True, "服务 %s 本来就没装" % name
    if st.get("state") in (WS.SERVICE_RUNNING, WS.SERVICE_START_PENDING,
                           WS.SERVICE_STOP_PENDING):
        ok, msg = stop(name, print_fn=print_fn)
        if not ok:
            print_fn("  ⚠ 停止失败（%s），仍继续尝试删除" % msg)
    scm, h, err = _open_service(name, SERVICE_DELETE | SERVICE_STOP)
    if not h:
        return False, "打开服务失败：err=%d" % err
    try:
        if not _adv.DeleteService(h):
            e = ctypes.get_last_error()
            if e == ERROR_SERVICE_MARKED_FOR_DELETE:
                return True, "服务已被标记删除（等它完全退出后自然消失）"
            return False, "DeleteService 失败：err=%d" % e
    finally:
        _adv.CloseServiceHandle(h)
        if scm:
            _adv.CloseServiceHandle(scm)
    log("[服务] 已删除服务 %s" % name)
    return True, "服务 %s 已删除（config.json / data/ 未改动）" % name


# ---------------------------------------------------------------------------
# 启停
# ---------------------------------------------------------------------------
def start(name=WS.SERVICE_NAME, print_fn=print, timeout=30):
    scm, h, err = _open_service(name, SERVICE_QUERY_STATUS | SERVICE_START)
    if not h:
        return False, "服务不存在？err=%d" % err
    try:
        ctypes.set_last_error(0)
        if not _adv.StartServiceW(h, 0, None):
            e = ctypes.get_last_error()
            if e == ERROR_SERVICE_ALREADY_RUNNING:
                return True, "服务本来就在运行"
            return False, "StartServiceW 失败：err=%d" % e
        log("[服务] 已下发启动指令")
        t0 = time.time()
        while time.time() - t0 < timeout:
            buf = WS.SERVICE_STATUS_PROCESS()
            need = wintypes.DWORD()
            _adv.QueryServiceStatusEx(h, SC_STATUS_PROCESS_INFO,
                                      ctypes.byref(buf), ctypes.sizeof(buf),
                                      ctypes.byref(need))
            if buf.dwCurrentState == WS.SERVICE_RUNNING:
                return True, "已启动（pid=%d，用了 %.1f 秒）" % (buf.dwProcessId,
                                                               time.time() - t0)
            if buf.dwCurrentState == WS.SERVICE_STOPPED:
                return False, ("服务启动后立刻退出了 —— 看 data\\service.log 找原因"
                               "（常见：已有另一个守望在跑，或账号没配置）")
            time.sleep(0.3)
        return False, "等待启动超时（%d 秒）" % timeout
    finally:
        _adv.CloseServiceHandle(h)
        if scm:
            _adv.CloseServiceHandle(scm)


def stop(name=WS.SERVICE_NAME, print_fn=print, timeout=60):
    scm, h, err = _open_service(name, SERVICE_QUERY_STATUS | SERVICE_STOP)
    if not h:
        return False, "服务不存在？err=%d" % err
    try:
        buf = WS.SERVICE_STATUS_PROCESS()
        need = wintypes.DWORD()
        _adv.QueryServiceStatusEx(h, SC_STATUS_PROCESS_INFO, ctypes.byref(buf),
                                  ctypes.sizeof(buf), ctypes.byref(need))
        if buf.dwCurrentState == WS.SERVICE_STOPPED:
            return True, "服务本来就是停的"
        status_buf = WS.SERVICE_STATUS()
        if not _adv.ControlService(h, SERVICE_CONTROL_STOP,
                                   ctypes.byref(status_buf)):
            e = ctypes.get_last_error()
            if e == ERROR_SERVICE_NOT_ACTIVE:
                return True, "服务本来就是停的"
            return False, "ControlService(STOP) 失败：err=%d" % e
        log("[服务] 已下发停止指令（等守望把正在提交的认证收尾）")
        t0 = time.time()
        while time.time() - t0 < timeout:
            _adv.QueryServiceStatusEx(h, SC_STATUS_PROCESS_INFO,
                                      ctypes.byref(buf), ctypes.sizeof(buf),
                                      ctypes.byref(need))
            if buf.dwCurrentState == WS.SERVICE_STOPPED:
                return True, "已停止（用了 %.1f 秒）" % (time.time() - t0)
            time.sleep(0.3)
        return False, "等待停止超时（%d 秒）—— 可能正在等认证收尾，稍后再看状态" % timeout
    finally:
        _adv.CloseServiceHandle(h)
        if scm:
            _adv.CloseServiceHandle(scm)


def restart(name=WS.SERVICE_NAME, print_fn=print):
    ok, msg = stop(name, print_fn=print_fn)
    if not ok and "本来就是停的" not in msg:
        print_fn("  停止时：%s" % msg)
    time.sleep(0.5)
    ok, msg2 = start(name, print_fn=print_fn)
    return ok, "停止：%s；启动：%s" % (msg, msg2)


def print_status(name=WS.SERVICE_NAME):
    st = status(name)
    print("=" * 64)
    print("  服务状态：%s" % name)
    print("=" * 64)
    if not st.get("installed"):
        print("  未安装（err=%s）" % st.get("error"))
        print("  安装：双击 scripts\\安装服务.bat（需管理员）")
        return st
    print("  显示名    : %s" % st.get("display"))
    print("  状态      : %s" % st.get("state_text"))
    if st.get("pid"):
        print("  进程号    : %d" % st["pid"])
    print("  启动类型  : %s" % st.get("start_type"))
    print("  运行账户  : %s" % st.get("account"))
    print("  二进制    : %s" % st.get("binary"))
    print("  接受停止  : %s" % ("是" if st.get("accepts_stop") else "否"))
    return st


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
_HELP = """用法：
  安装服务.bat                       以当前账户安装（推荐，需管理员）
  安装服务.bat --account system --allow-machine-scope
                                    以 LocalSystem 安装（口令改机器作用域）
  CampusAutoLoginService.exe --install [--account user|system] [--user U]
                              [--password P] [--allow-machine-scope]
                              [--no-remove-task] [--no-start]
  CampusAutoLoginService.exe --uninstall [--purge-credentials [--keep-events]]
                                     # 卸载服务；可选**同时彻底清除**已保存的账号密码
                                     # （与 `--purge-credentials` 命令共用同一实现）
  CampusAutoLoginService.exe --drop-machine-scope   # 撤销机器作用域口令（可逆）
  CampusAutoLoginService.exe --start | --stop | --restart | --status
  CampusAutoLoginService.exe --autostart-check    # 打印自启形态 + 并存冲突提醒
                                     # （供 scripts\安装.bat 调用；bat 不做解析）
"""


def _purge_lines(res, keep_events):
    """把 `database/purge.py` 的结果渲染成几行（与 `--purge-credentials` 同口径）。"""
    out = ["  凭据清除结果：",
           "    config.json         : %s" % ("已删除" if res["config_json"] else "未达成"),
           "    config.json.bak     : %s" % ("已删除" if res["config_bak"] else "未达成"),
           "    campus.db config 表 : %s（删了 %d 行）"
           % ("已清空" if res["db_config"] else "未达成", res["db_config_rows"])]
    out.append("    campus.db events 表 : %s"
               % (("已保留（现 %s 行）" % res["db_events"]) if keep_events
                  else ("已清空（删了 %d 行）" % res["db_events_rows"])))
    for item in res.get("leftover") or []:
        out.append("    ✗ 残留：%s" % item)
    return out


def cli(argv, root=None):
    argv = list(argv)
    name = WS.SERVICE_NAME

    def flag(k):
        return k in argv

    def opt(k, default=None):
        for i, a in enumerate(argv):
            if a == k and i + 1 < len(argv):
                return argv[i + 1]
            if a.startswith(k + "="):
                return a.split("=", 1)[1]
        return default

    if "--help" in argv or "-h" in argv:
        print(_HELP)
        return 0

    if flag("--status"):
        print_status(name)
        return 0

    # 只打印一个机器可读的词，给**安装脚本**判断"该不该继续"用。
    # 为什么需要它：`安装.bat`（计划任务）与 `安装服务.bat`（服务）抢同一个
    # `WATCH_MUTEX`，两者并存时必有一个静默退出 —— 而"静默"正是最难排查的那种。
    # 解析 `--status` 的中文输出太脆，所以单开一个只吐一个词的模式。
    # 给**安装脚本**用：打印当前自启形态，并在"服务与计划任务并存/已装服务"时
    # 直接打出提醒。刻意做成"调用即打印"而不是"输出一个词让 bat 自己解析" ——
    # 批处理解析中文/多行输出太脆，判定与文案留在 Python 侧可被离线断言钉住。
    if flag("--autostart-check"):
        st = autostart_status(name)
        print("当前自启形态：%s" % st["mode"])
        for ln in autostart_conflict_warning(name):
            print(ln)
        return 0

    # 撤销机器作用域口令（回到纯用户作用域）—— 与 install --account system 配对，
    # 让"降级"始终可逆，而不是只能在配置里手工删字段。
    if flag("--drop-machine-scope"):
        ok, msg = drop_machine_scope_credential()
        print(("✓ " if ok else "✗ ") + msg)
        return 0 if ok else 3

    if flag("--uninstall"):
        ok, msg = uninstall(name)
        print(("✓ " if ok else "✗ ") + msg)
        rc = 0 if ok else 3
        # 可选的凭据清除（P0-1）：**默认什么都不做** —— 不传 --purge-credentials 时
        # 卸载行为逐字不变（脚本侧默认也是"不清"，由用户显式答 y 才加这个开关）。
        # 实现只有一份：`database/purge.py`，与 `--purge-credentials` 命令完全同源。
        if ok and flag("--purge-credentials"):
            from database.repository import purge_credentials
            keep_events = flag("--keep-events")
            res = purge_credentials(keep_events=keep_events, confirm=True)
            for line in _purge_lines(res, keep_events):
                print(line)
            if res["ok"]:
                print("  凭据已清除：重新安装服务后需要再录一次账号"
                      "（scripts\\安装.bat，或 --set-password）")
            else:
                rc = 3
        return rc

    if flag("--start"):
        ok, msg = start(name)
        print(("✓ " if ok else "✗ ") + msg)
        return 0 if ok else 3

    if flag("--stop"):
        ok, msg = stop(name)
        print(("✓ " if ok else "✗ ") + msg)
        return 0 if ok else 3

    if flag("--restart"):
        ok, msg = restart(name)
        print(("✓ " if ok else "✗ ") + msg)
        return 0 if ok else 3

    if flag("--install"):
        ok, msg = install(
            account=(opt("--account", "user") or "user").lower(),
            username=opt("--user"),
            password=opt("--password"),
            root=root,
            allow_machine_scope=flag("--allow-machine-scope"),
            remove_task=not flag("--no-remove-task"),
            start_after=not flag("--no-start"),
            name=name)
        print(("✓ " if ok else "✗ ") + msg)
        if ok:
            print_status(name)
        return 0 if ok else 3

    print(_HELP)
    return 0


if __name__ == "__main__":
    sys.exit(cli(sys.argv[1:]))
