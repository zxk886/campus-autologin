"""service/winservice.py — Windows 服务宿主（**纯 ctypes，不依赖 pywin32**）。

把它做成一个真正的 Windows 服务，而不是计划任务，是为了满足三件事：
① 开机自动启动（SERVICE_AUTO_START）；② **用户未登录也运行**（服务跑在会话 0，
与谁登录无关）；③ 能被 `sc`/服务管理器启动·停止·重启。

## 为什么不用 pywin32

本项目后端一直是纯标准库；`pywin32` 会往 `.venv` 里塞进一批二进制依赖
（且升级时容易把之前瘦身掉的 cv2 之类带回）。服务宿主需要的 advapi32 调用
只有十来个，直接用 `ctypes` 声明一遍即可 —— 实测 13/13 函数可用，且
`StartServiceCtrlDispatcherW` 在普通进程里返回 1063（`ERROR_FAILED_SERVICE_CONTROLLER_CONNECT`），
说明结构体布局与调用约定完全正确（见 `tests/harness/service_unit.py` 的 P/R 组）。

## 与守望的关系

**认证流程一行未动**。这里只做"外层壳"：把 `service.watch.do_watch()` 跑起来，
并给它一个 `stop_event` —— 服务收到 STOP/SHUTDOWN 时置位它，守望的等待随即返回，
照常走完自己的 `finally`（等正在提交的认证收尾 + 删 `watch.pid`）。

## 日志

统一进 `data/`：
  · 本文件（服务启停/状态迁移/异常）→ `data/service.log`
  · 守望与认证（原有）→ `data/autologin.log`
两者都在 `core.constants.BASE_DIR` 下，符合"日志统一进 data 目录"。

## 路径

打包成 exe 后，exe 与项目数据不在同一棵树里（exe 在 `dist/`，`data/` 在项目根），
所以服务宿主接受 `--root <项目根>`，并在**导入本项目任何模块之前**把它写进
`CAMPUS_AUTOLOGIN_ROOT`（`core/constants.py` 读它定位 `data/`）。
本模块在导入期因此**只碰标准库**，项目模块一律延迟到函数内再导。
"""

import ctypes
import os
import sys
import threading
import time
import traceback
from ctypes import wintypes

# ---------------------------------------------------------------------------
# 常量（advapi32 / winsvc.h）
# ---------------------------------------------------------------------------
SERVICE_NAME = "CampusAutoLoginService"
SERVICE_DISPLAY_NAME = "校园网自动登录服务 (CampusAutoLogin)"
SERVICE_DESCRIPTION = (
    "常驻守望校园网（太谷农大-cucc*），出口 IP 一变就自动认证。"
    "等价于 plan 任务版的 autologin.py --watch，但以 Windows 服务方式运行："
    "开机自启、无需登录、可用 服务管理器 / sc 启停。"
)

SERVICE_WIN32_OWN_PROCESS = 0x00000010
SERVICE_AUTO_START = 0x00000002
SERVICE_ERROR_NORMAL = 0x00000001
SERVICE_ACCEPT_STOP = 0x00000001
SERVICE_ACCEPT_SHUTDOWN = 0x00000004

SERVICE_CONTROL_STOP = 0x00000001
SERVICE_CONTROL_INTERROGATE = 0x00000004
SERVICE_CONTROL_SHUTDOWN = 0x00000005

SERVICE_STOPPED = 0x00000001
SERVICE_START_PENDING = 0x00000002
SERVICE_STOP_PENDING = 0x00000003
SERVICE_RUNNING = 0x00000004

NO_ERROR = 0
ERROR_CALL_NOT_IMPLEMENTED = 120
ERROR_SERVICE_SPECIFIC_ERROR = 1066
ERROR_FAILED_SERVICE_CONTROLLER_CONNECT = 1063

#: 停止时最多等认证 worker 收尾多久（与 `WATCH_JOIN_TIMEOUT` 同量级）
STOP_JOIN_TIMEOUT = 35
#: 上报 RUNNING 前的等待提示（毫秒）—— 让 SCM 有耐心等我们把线程拉起来
START_WAIT_HINT_MS = 30000
STOP_WAIT_HINT_MS = 40000


# ---------------------------------------------------------------------------
# 结构体
# ---------------------------------------------------------------------------
class SERVICE_STATUS(ctypes.Structure):
    _fields_ = [("dwServiceType", wintypes.DWORD),
                ("dwCurrentState", wintypes.DWORD),
                ("dwControlsAccepted", wintypes.DWORD),
                ("dwWin32ExitCode", wintypes.DWORD),
                ("dwServiceSpecificExitCode", wintypes.DWORD),
                ("dwCheckPoint", wintypes.DWORD),
                ("dwWaitHint", wintypes.DWORD)]


class SERVICE_STATUS_PROCESS(ctypes.Structure):
    _fields_ = SERVICE_STATUS._fields_ + [("dwProcessId", wintypes.DWORD),
                                          ("dwServiceFlags", wintypes.DWORD)]


class SERVICE_TABLE_ENTRYW(ctypes.Structure):
    _fields_ = [("lpServiceName", wintypes.LPWSTR),
                ("lpServiceProc", ctypes.c_void_p)]


class SC_ACTION(ctypes.Structure):
    _fields_ = [("Type", ctypes.c_int), ("Delay", wintypes.DWORD)]


class SERVICE_FAILURE_ACTIONSW(ctypes.Structure):
    _fields_ = [("dwResetPeriod", wintypes.DWORD),
                ("lpRebootMsg", wintypes.LPWSTR),
                ("lpCommand", wintypes.LPWSTR),
                ("cActions", wintypes.DWORD),
                ("lpsaActions", ctypes.POINTER(SC_ACTION))]


SC_ACTION_RESTART = 1
# ChangeServiceConfig2W 的 dwInfoLevel（服务域常量统一由本模块持有，
# servicectl 通过 `WS.xxx` 引用，避免两处各写一份）
SERVICE_CONFIG_DESCRIPTION = 1
SERVICE_CONFIG_FAILURE_ACTIONS = 2

#: 回调类型 —— **必须保持引用**，被 GC 掉就会在 SCM 回调时崩溃
_HANDLER_EX = ctypes.WINFUNCTYPE(wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                                 ctypes.c_void_p, ctypes.c_void_p)
_SERVICE_MAIN = ctypes.WINFUNCTYPE(None, wintypes.DWORD,
                                   ctypes.POINTER(wintypes.LPWSTR))

_adv = ctypes.WinDLL("advapi32", use_last_error=True)
_adv.StartServiceCtrlDispatcherW.argtypes = [ctypes.c_void_p]
_adv.StartServiceCtrlDispatcherW.restype = wintypes.BOOL
_adv.RegisterServiceCtrlHandlerExW.argtypes = [wintypes.LPCWSTR, _HANDLER_EX,
                                               ctypes.c_void_p]
_adv.RegisterServiceCtrlHandlerExW.restype = wintypes.HANDLE
_adv.SetServiceStatus.argtypes = [wintypes.HANDLE,
                                  ctypes.POINTER(SERVICE_STATUS)]
_adv.SetServiceStatus.restype = wintypes.BOOL


# ---------------------------------------------------------------------------
# 路径准备（必须在导入项目模块之前跑）
# ---------------------------------------------------------------------------
def _derive_root():
    """没有 `--root` 时的兜底：源码态上溯 3 级（本文件在 <root>/src/service/），
    frozen 态取 exe 所在目录。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))


def _apply_root(argv):
    """把 `--root <项目根>` 写进环境变量，并让 `import core.xxx` 能解析。

    **必须在任何 `import core.*` 之前调用** —— `core/constants.py` 在导入期就读
    这个环境变量来定位 `data/`，晚一步就会把日志写到 exe 旁边去。
    """
    root = None
    for i, a in enumerate(argv):
        if a == "--root" and i + 1 < len(argv):
            root = argv[i + 1]
        elif a.startswith("--root="):
            root = a.split("=", 1)[1]
    root = os.path.abspath(root) if root else _derive_root()
    os.environ["CAMPUS_AUTOLOGIN_ROOT"] = root
    if not getattr(sys, "frozen", False):
        # 源码态：本文件在 <root>/src/service/，`service` / `core` 包在 <root>/src 下。
        # 直接双击/被服务调用时 sys.path[0] 是 src/service，导入不到兄弟包。
        src = os.path.join(root, "src")
        if os.path.isdir(src) and src not in sys.path:
            sys.path.insert(0, src)
    return root


def default_worker(stop_event):
    """默认工作体：跑**现有守望循环**，只额外把 `stop_event` 传进去。

    认证流程未做任何改动 —— `do_watch(interval, stop_event=…)` 是本次新增的
    可选参数，`stop_event` 只影响"怎么睡"，不影响任何一次认证的提交。

    Phase 3：间隔改由配置中枢给（CLI/环境变量/config.json 都能调），
    取代原先直接读 `WATCH_INTERVAL` 常量。
    """
    from core import settings as _S
    from service.watch import do_watch
    return do_watch(_S.watch_interval(), stop_event=stop_event)


# ---------------------------------------------------------------------------
# 服务宿主
# ---------------------------------------------------------------------------
class ServiceHost:
    """Windows 服务的骨架：状态上报 + 控制码处理 + 工作体线程。

    `worker` 可注入（签名 `worker(stop_event) -> rc`），所以整套状态机可以
    **脱离 SCM 离线测试**（`tests/harness/service_unit.py` S 组），
    也可以在 `--console` 模式下真的跑起来看日志。
    """

    def __init__(self, name=SERVICE_NAME, worker=None, root=None):
        self.name = name
        self.root = root
        self._worker = worker or default_worker
        self._stop_event = threading.Event()
        self._status = SERVICE_STATUS()
        self._status_handle = None
        self._handler_ref = None          # 防 GC
        self._main_ref = None             # 防 GC
        self._thread = None
        self.rc = None
        self.error = None
        self.state = SERVICE_STOPPED
        self.checkpoint = 0

    # ---------------- 状态上报 ----------------
    def report(self, state, wait_hint=0, checkpoint=0, exit_code=0):
        st = self._status
        st.dwServiceType = SERVICE_WIN32_OWN_PROCESS
        st.dwCurrentState = state
        # START_PENDING 期间也接受 STOP：装完立刻被停是常见情形，
        # 不接的话只能等 SCM 超时杀进程。
        st.dwControlsAccepted = (SERVICE_ACCEPT_STOP | SERVICE_ACCEPT_SHUTDOWN
                                 if state in (SERVICE_START_PENDING,
                                              SERVICE_RUNNING) else 0)
        st.dwWin32ExitCode = exit_code
        st.dwServiceSpecificExitCode = (self.rc or 0) if exit_code == \
            ERROR_SERVICE_SPECIFIC_ERROR else 0
        st.dwCheckPoint = checkpoint
        st.dwWaitHint = wait_hint
        if self._status_handle:
            _adv.SetServiceStatus(self._status_handle, ctypes.byref(st))
        self.state = state
        self.checkpoint = checkpoint
        return st

    def _exit_code(self):
        """把工作体的返回码翻译成 SCM 能看的退出码。

        0 → `NO_ERROR`；非 0 → `ERROR_SERVICE_SPECIFIC_ERROR(1066)` +
        `dwServiceSpecificExitCode = rc`（服务管理器里能直接看到 rc）。
        """
        return NO_ERROR if not self.rc else ERROR_SERVICE_SPECIFIC_ERROR

    # ---------------- 控制码 ----------------
    def on_control(self, control, event_type, event_data, context):
        """HandlerEx 回调：STOP / SHUTDOWN 置停止位，其余原样放行。"""
        if control in (SERVICE_CONTROL_STOP, SERVICE_CONTROL_SHUTDOWN):
            self._stop_event.set()
            return NO_ERROR
        if control == SERVICE_CONTROL_INTERROGATE:
            return NO_ERROR          # SCM 例行问状态，SetServiceStatus 已是最新
        return ERROR_CALL_NOT_IMPLEMENTED

    # ---------------- 工作体 ----------------
    def _run_worker(self):
        try:
            self.rc = int(self._worker(self._stop_event) or 0)
        except BaseException as e:                           # noqa: BLE001
            self.error = e
            self.rc = -1
            self._svc_log("[服务] 工作体异常退出：%r" % (e,))
            for line in traceback.format_exc().splitlines()[-6:]:
                self._svc_log("[服务]   %s" % line)
        finally:
            self._svc_log("[服务] 工作体结束，返回码 %s" % self.rc)

    @staticmethod
    def _svc_log(msg):
        """延迟导入 + 失败静默：日志绝不能成为服务挂掉的原因。"""
        try:
            from core.logio import svc_log
            svc_log(msg)
        except Exception:                                    # noqa: BLE001
            pass

    # ---------------- SCM 路径 ----------------
    def service_main(self, argc, argv):
        """由 `StartServiceCtrlDispatcherW` 回调进来（跑在 SCM 起的线程里）。"""
        self._handler_ref = _HANDLER_EX(self.on_control)
        handle = _adv.RegisterServiceCtrlHandlerExW(self.name, self._handler_ref,
                                                    None)
        if not handle:
            err = ctypes.get_last_error()
            self._svc_log("[服务] RegisterServiceCtrlHandlerExW 失败，err=%d" % err)
            return
        self._status_handle = handle
        self.report(SERVICE_START_PENDING, wait_hint=START_WAIT_HINT_MS,
                    checkpoint=1)
        self._svc_log("[服务] 开始启动：exe=%s 根目录=%s 日志=%s"
                      % (sys.executable, self.root or "(未指定)", self._log_dir()))
        try:
            self._thread = threading.Thread(target=self._run_worker,
                                            name="campus-watch", daemon=True)
            self._thread.start()
            self.report(SERVICE_RUNNING, checkpoint=0)
            self._svc_log("[服务] 已进入运行状态（守望在后台线程）")

            # 等停止信号；同时盯着工作体 —— 它自己退了（例如"已有另一个守望在跑"
            # 直接返回 RC_SKIPPED）就得让服务跟着结束，否则会变成一个
            # "显示运行中、实际什么都不干"的空壳。
            while not self._stop_event.is_set():
                if self._stop_event.wait(1.0):
                    break
                if not self._thread.is_alive():
                    self._svc_log("[服务] 守望线程已自行结束（返回码 %s），服务随之停止"
                                  % self.rc)
                    break

            self.report(SERVICE_STOP_PENDING, wait_hint=STOP_WAIT_HINT_MS,
                        checkpoint=1)
            self._svc_log("[服务] 正在停止…（最多等认证收尾 %d 秒）"
                          % STOP_JOIN_TIMEOUT)
            self._thread.join(STOP_JOIN_TIMEOUT)
            if self._thread.is_alive():
                self._svc_log("[服务] 守望线程未在 %d 秒内结束（daemon 线程，"
                              "随进程退出）" % STOP_JOIN_TIMEOUT)
        finally:
            self.report(SERVICE_STOPPED, exit_code=self._exit_code(),
                        checkpoint=0)
            self._svc_log("[服务] 已停止（返回码 %s）" % self.rc)

    def run_service(self):
        """走 SCM：`StartServiceCtrlDispatcherW` 会阻塞到服务停止。

        返回 SCM 的错误码；**1063** 表示"不是由服务控制管理器启动的"
        （即用户直接双击运行），调用方据此给出友好提示。
        """
        self._main_ref = _SERVICE_MAIN(self.service_main)
        entries = (SERVICE_TABLE_ENTRYW * 2)()
        entries[0].lpServiceName = self.name
        entries[0].lpServiceProc = ctypes.cast(self._main_ref, ctypes.c_void_p)
        entries[1].lpServiceName = None
        entries[1].lpServiceProc = None
        ctypes.set_last_error(0)
        if not _adv.StartServiceCtrlDispatcherW(
                ctypes.cast(entries, ctypes.c_void_p)):
            return ctypes.get_last_error() or ERROR_FAILED_SERVICE_CONTROLLER_CONNECT
        return NO_ERROR

    # ---------------- 控制台路径（调试 / 自检） ----------------
    def run_console(self):
        """不走 SCM 直接跑，Ctrl+C 停止。

        存在的意义：**服务注册需要管理员**，而"这套状态机到底对不对"必须能
        在普通权限下验证。`--console` 让同一份工作体在控制台里跑，日志照写
        `data/service.log`，行为与 SCM 模式只差状态上报。
        """
        self._svc_log("[服务] 控制台模式启动（不经过 SCM，Ctrl+C 停止）"
                      "：根目录=%s" % (self.root or "(未指定)"))
        # 走同一套状态上报（此时没有 SCM 句柄，report() 只记录不调用 SetServiceStatus），
        # 于是"状态机对不对"能在普通权限下断言，不必真的注册服务。
        self.report(SERVICE_START_PENDING, wait_hint=START_WAIT_HINT_MS,
                    checkpoint=1)
        self._thread = threading.Thread(target=self._run_worker,
                                        name="campus-watch", daemon=True)
        self._thread.start()
        self.report(SERVICE_RUNNING, checkpoint=0)
        try:
            while self._thread.is_alive():
                time.sleep(0.2)
        except KeyboardInterrupt:
            self._svc_log("[服务] 收到 Ctrl+C，正在停止…")
            self.request_stop()
        self.report(SERVICE_STOP_PENDING, checkpoint=1)
        self._thread.join(STOP_JOIN_TIMEOUT)
        self.report(SERVICE_STOPPED, exit_code=self._exit_code())
        self._svc_log("[服务] 控制台模式结束（返回码 %s）" % self.rc)
        return self.rc or 0

    def _log_dir(self):
        try:
            from core.constants import LOG_PATH, SERVICE_LOG_PATH
            return "%s | %s" % (SERVICE_LOG_PATH, LOG_PATH)
        except Exception:                                    # noqa: BLE001
            return "(未初始化)"

    def request_stop(self):
        """给测试/控制台用：等价于收到一次 STOP 控制码。"""
        self._stop_event.set()


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------
_HELP = """用法：
  CampusAutoLoginService.exe --install [--account user|system] [--user U] [--password P]
                              [--allow-machine-scope] [--no-remove-task]
  CampusAutoLoginService.exe --uninstall
  CampusAutoLoginService.exe --start | --stop | --restart | --status
  CampusAutoLoginService.exe --console [--root <项目根>]   # 不经 SCM 直接跑（调试）

  --root <项目根>   数据（data/）与源码所在的项目根；打包成 exe 后**建议显式指定**，
                    否则数据会落在 exe 边上而不是项目的 data/。

不带参数时按 Windows 服务方式启动（须由服务控制管理器调用）。
"""


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    root = _apply_root(argv)          # ← 必须早于任何 import core.*

    if "--help" in argv or "-h" in argv:
        print(_HELP)
        return 0
    if "--console" in argv:
        return ServiceHost(root=root).run_console()

    actions = ("--install", "--uninstall", "--start", "--stop", "--restart",
               "--status")
    if any(a in argv for a in actions):
        from service.servicectl import cli
        return cli(argv, root=root)

    err = ServiceHost(root=root).run_service()
    if err == ERROR_FAILED_SERVICE_CONTROLLER_CONNECT:
        sys.stderr.write(
            "\n本程序是 Windows 服务，必须由服务控制管理器启动。\n"
            "  安装并启动：%s --install\n"
            "  只想起来看一眼：%s --console\n"
            "  查看状态：%s --status\n\n"
            % (sys.argv[0], sys.argv[0], sys.argv[0]))
        return 2
    return 0 if err == NO_ERROR else err


if __name__ == "__main__":
    sys.exit(main())
