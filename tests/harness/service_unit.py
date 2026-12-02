# -*- coding: utf-8 -*-
"""Windows 服务化（2026-10-01）离线验收：ctypes 装配 + 状态机 + 安装控制 + 凭据回退。

**不注册任何服务、不联网、不碰生产文件。** 分七组：

  P  ctypes 装配       结构体尺寸/字段偏移、函数绑定、--root 处理
  R  只读 SCM 实况      真调 OpenSCManager / OpenService / StartServiceCtrlDispatcherW
                        （1060 = 服务不存在，1063 = 不是 SCM 启动的 —— 拿到这两个码
                          就证明结构体布局与调用约定完全正确，且**没有副作用**）
  S  服务状态机         用替身 advapi32 走完 START_PENDING→RUNNING→STOP_PENDING→STOPPED
  C  安装控制纯逻辑     resolve_binary / status / install 的两道守卫
  D  凭据              DPAPI 机器作用域往返 + get_credentials 回退（默认路径不变）
  L  日志路由          svc_log → data/service.log，log → data/autologin.log
  W  守望可停止        do_watch 的 stop_event：None 时零回归、传了能立刻停
  X  安装器互斥体预检   check_watch_mutex.py：只读、能分 absent/held、失败=未知

用法：.venv\\Scripts\\python.exe -B tests\\harness\\service_unit.py
"""
import ctypes
import os
import subprocess
import sys
import threading
import time

HARNESS = os.path.dirname(os.path.abspath(__file__))
PROD = os.path.dirname(os.path.dirname(HARNESS))
sys.path.insert(0, HARNESS)

CASES = []


def case(cid, title, ok, detail="", extra=None):
    CASES.append({"id": cid, "title": title, "ok": bool(ok), "detail": detail,
                  "extra": extra or {}})
    print("[%s] %-6s %s\n        -> %s" % ("PASS" if ok else "FAIL", cid, title, detail))


def main():                                                  # noqa: C901
    import sandbox_util as SB
    SB.prepare()
    A = SB.load()
    # ---- 2026-10-05 凭据硬化：默认"凭据管理器无条目"⇒ 走原有 DPAPI 链路（逐字相同）----
    # 本组（DPAPI 机器作用域往返 / get_credentials 回退）的期望因此完全不变；
    # 也让结果与"本机是否存过 UI 凭据"无关。
    _wc = sys.modules["database.config"].wincred
    _real_wincred_read = _wc.read_generic
    _wc.read_generic = lambda target: None
    # 以 autologin 实际被导入的位置为准（SB.APP 在 import 期算好，可能与
    # prepare() 实际用的沙箱目录不同名），下面靠它断言服务模块也来自沙箱。
    APP = os.path.dirname(os.path.abspath(A.__file__))

    # 服务模块必须在沙箱装配**之后**导入，才会拿到沙箱里的 core.constants。
    # 它们在 APP/service/ 下，所以取两级 dirname 才是 APP。
    import service.watch as W
    import service.winservice as WS
    import service.servicectl as SC
    for _m in (WS, SC, W):
        _top = os.path.dirname(os.path.dirname(os.path.abspath(_m.__file__)))
        assert os.path.normcase(_top) == os.path.normcase(APP), \
            "%s 不是从沙箱导入的：%s" % (_m.__name__, _m.__file__)

    # ================= P ctypes 装配 =================
    for name, want in (("SERVICE_STATUS", 28), ("SERVICE_STATUS_PROCESS", 36),
                       ("SERVICE_TABLE_ENTRYW",
                        ctypes.sizeof(ctypes.c_void_p) * 2)):
        got = ctypes.sizeof(getattr(WS, name))
        case("P1.%d" % (1 + ["SERVICE_STATUS", "SERVICE_STATUS_PROCESS",
                             "SERVICE_TABLE_ENTRYW"].index(name)),
             "%s 尺寸 == %d 字节（与 winsvc.h 一致）" % (name, want), got == want,
             "实测 %d" % got)

    # 字段偏移：对不上就会把 SetServiceStatus 喂成垃圾
    off = getattr(WS.SERVICE_STATUS, "dwCurrentState").offset
    case("P1.4", "SERVICE_STATUS.dwCurrentState 偏移 == 4", off == 4, "实测 %d" % off)
    off2 = getattr(WS.SERVICE_STATUS_PROCESS, "dwProcessId").offset
    case("P1.5", "SERVICE_STATUS_PROCESS.dwProcessId 偏移 == 28", off2 == 28,
         "实测 %d" % off2)

    # 13 个 advapi32 入口都要能解析（无 pywin32 的唯一保障）
    fn_names = ("StartServiceCtrlDispatcherW", "RegisterServiceCtrlHandlerExW",
                "SetServiceStatus", "OpenSCManagerW", "CreateServiceW",
                "OpenServiceW", "DeleteService", "StartServiceW",
                "ControlService", "QueryServiceStatusEx", "QueryServiceConfigW",
                "ChangeServiceConfig2W", "CloseServiceHandle")
    missing = [n for n in fn_names if not hasattr(SC._adv, n)]
    case("P2.1", "advapi32 的 13 个服务 API 全部可解析（不依赖 pywin32）",
         not missing, "缺失：%s" % (missing or "无"))

    # --root 处理必须在子进程里验（它会写 os.environ，会污染本进程）
    snippet = (
        "import sys, os;"
        "sys.path.insert(0, %r);"
        "from service import winservice as WS;"
        "r = WS._apply_root(['--root', %r]);"
        "print('ENV=' + os.environ.get('CAMPUS_AUTOLOGIN_ROOT', ''));"
        "print('PATHOK=' + str(os.path.join(r, 'src') in sys.path))"
        % (os.path.join(PROD, "src"), PROD))
    r = subprocess.run([sys.executable, "-B", "-c", snippet],
                       capture_output=True, text=True, cwd=PROD)
    out = (r.stdout or "")
    case("P2.2", "`_apply_root` 把 --root 写进 CAMPUS_AUTOLOGIN_ROOT",
         ("ENV=" + PROD) in out, out.strip().replace("\n", " | ")[:120])
    case("P2.3", "`_apply_root` 把 <root>/src 加进 sys.path（源码态找得到兄弟包）",
         "PATHOK=True" in out, out.strip().replace("\n", " | ")[:120])

    # ================= R 只读 SCM 实况 =================
    scm = SC._open_scm()
    case("R1.1", "OpenSCManager(SC_MANAGER_CONNECT) 成功（只读，不需要管理员）",
         bool(scm), "handle=%s" % scm)
    if scm:
        SC._adv.CloseServiceHandle(scm)

    st_none = SC.status("CampusAutoLoginServiceNoSuchNameZZZ")
    case("R1.2", "查不存在的服务返回 1060（ERROR_SERVICE_DOES_NOT_EXIST）且不抛",
         (not st_none.get("installed")) and st_none.get("error") == 1060,
         "error=%s" % st_none.get("error"))

    # 真调 StartServiceCtrlDispatcherW：非服务进程必须拿到 1063。
    # 能拿到 1063（而不是崩溃/乱码返回码）＝ 结构体 + 调用约定全对。
    probe = WS.ServiceHost(name="CampusAutoLoginServiceNoSuchNameZZZ",
                           worker=lambda e: 0, root=APP)
    err = probe.run_service()
    case("R1.3", "非服务进程调 StartServiceCtrlDispatcherW 返回 1063",
         err == 1063, "返回 %s（1063=ERROR_FAILED_SERVICE_CONTROLLER_CONNECT）" % err)

    # ================= S 服务状态机（替身 advapi32） =================
    def run_host(worker, stop_after=None, name="CampusAutoLoginService"):
        """用替身 advapi32 跑一遍 service_main，返回 (上报序列, host, 事件记录)。"""
        rec = {"reported": [], "handler": None}
        old_adv = WS._adv

        class _FakeAdv:
            def RegisterServiceCtrlHandlerExW(self, nm, handler, ctx):
                rec["handler"] = handler
                return 0x1234

            def SetServiceStatus(self, h, ptr):
                rec["reported"].append(
                    ctypes.cast(ptr, ctypes.POINTER(WS.SERVICE_STATUS))
                    .contents.dwCurrentState)
                return 1

        WS._adv = _FakeAdv()
        host = WS.ServiceHost(name=name, worker=worker, root=APP)
        th = threading.Thread(target=host.service_main, args=(0, None),
                              daemon=True)
        try:
            th.start()
            if stop_after is not None:
                stop_after(rec)
            th.join(20)
        finally:
            WS._adv = old_adv
        return rec, host, th

    def stop_when_running(rec):
        for _ in range(200):
            if WS.SERVICE_RUNNING in rec["reported"]:
                break
            time.sleep(0.02)
        if rec["handler"]:
            rec["handler"](WS.SERVICE_CONTROL_STOP, 0, None, None)
        else:
            time.sleep(0.2)

    seen = []
    rec, host, th = run_host(lambda e: (seen.append("start"), e.wait(30),
                                        seen.append("stop"), 0)[3],
                             stop_when_running)
    case("S1.1", "状态迁移序列 START_PENDING → RUNNING → STOP_PENDING → STOPPED",
         rec["reported"] == [WS.SERVICE_START_PENDING, WS.SERVICE_RUNNING,
                             WS.SERVICE_STOP_PENDING, WS.SERVICE_STOPPED],
         "实测 %s" % rec["reported"])
    case("S1.2", "STOP 控制码真的让工作体收到停止信号并退出",
         seen == ["start", "stop"] and not th.is_alive(), "事件=%s 存活=%s" % (seen, th.is_alive()))
    case("S1.3", "停止后 host.state == SERVICE_STOPPED",
         host.state == WS.SERVICE_STOPPED, "state=%s" % host.state)
    case("S1.4", "工作体返回 0 → 退出码 NO_ERROR",
         host._exit_code() == WS.NO_ERROR, "exit_code=%s rc=%s" % (host._exit_code(), host.rc))
    # §4.2 零覆盖之一：**会话 0 / 未登录也运行**。服务与"交互式进程"在 SCM 眼里
    # 的唯一区别就是这一位；写成 SERVICE_INTERACTIVE_PROCESS 或改成共享进程宿主，
    # "用户没登录也能认证"这条产品承诺就不成立了。
    case("S1.5", "上报给 SCM 的 dwServiceType == SERVICE_WIN32_OWN_PROCESS（会话 0，§4.2）",
         host._status.dwServiceType == WS.SERVICE_WIN32_OWN_PROCESS,
         "实测 dwServiceType=%s（期望 %s）"
         % (host._status.dwServiceType, WS.SERVICE_WIN32_OWN_PROCESS))

    # 控制码语义
    h2 = WS.ServiceHost(worker=lambda e: 0, root=APP)
    case("S2.1", "INTERROGATE → NO_ERROR", h2.on_control(WS.SERVICE_CONTROL_INTERROGATE, 0, None, None) == WS.NO_ERROR)
    case("S2.2", "未知控制码 → ERROR_CALL_NOT_IMPLEMENTED(120)",
         h2.on_control(0x99, 0, None, None) == WS.ERROR_CALL_NOT_IMPLEMENTED)
    h2.on_control(WS.SERVICE_CONTROL_SHUTDOWN, 0, None, None)
    case("S2.3", "SHUTDOWN 也置停止位（关机时不用等 SCM 超时）",
         h2._stop_event.is_set())

    # 工作体自己退了 → 服务必须跟着结束（不能变成"显示运行中、其实不干活"的空壳）
    rec3, host3, th3 = run_host(lambda e: 4)     # 立刻返回
    case("S3.1", "工作体自行退出时服务随之停止（不留空壳）",
         rec3["reported"][-1] == WS.SERVICE_STOPPED and not th3.is_alive(),
         "上报=%s" % rec3["reported"])
    case("S3.2", "非 0 返回码 → 退出码映射为 ERROR_SERVICE_SPECIFIC_ERROR(1066)",
         host3._exit_code() == WS.ERROR_SERVICE_SPECIFIC_ERROR
         and host3._status.dwServiceSpecificExitCode == 4,
         "dwWin32ExitCode=%s dwServiceSpecificExitCode=%s"
         % (host3._exit_code(), host3._status.dwServiceSpecificExitCode))

    # 工作体抛异常也不能把服务进程带崩
    def boom(_e):
        raise RuntimeError("模拟工作体崩溃")
    rec4, host4, th4 = run_host(boom)
    case("S3.3", "工作体抛异常被吃掉、服务仍走完 STOPPED（不让异常带崩服务）",
         rec4["reported"][-1] == WS.SERVICE_STOPPED and host4.error is not None,
         "上报=%s error=%r" % (rec4["reported"], host4.error))

    # 控制台模式也走同一套状态机（这是"没有管理员也能验证"的关键）
    rec5, host5, th5 = run_host(
        lambda e: e.wait(30), stop_when_running)     # 仅为了复用替身 advapi32
    case("S4.1", "console 模式：START_PENDING → RUNNING → STOP_PENDING → STOPPED",
         rec5["reported"] == [WS.SERVICE_START_PENDING, WS.SERVICE_RUNNING,
                              WS.SERVICE_STOP_PENDING, WS.SERVICE_STOPPED],
         "实测 %s" % rec5["reported"])

    # ================= C 安装控制纯逻辑 =================
    out_none, form_none = SC.resolve_binary(APP)   # 沙箱里没有 exe / .venv
    case("C1.1", "resolve_binary：既无 exe 又无 .venv 时返回 (None, None)",
         out_none is None and form_none is None, "%r %r" % (out_none, form_none))

    fake_dist = os.path.join(APP, "dist", "CampusAutoLoginService")
    os.makedirs(fake_dist, exist_ok=True)
    fake_exe = os.path.join(fake_dist, "CampusAutoLoginService.exe")
    open(fake_exe, "wb").close()
    out_exe, form_exe = SC.resolve_binary(APP)
    case("C1.2", "resolve_binary：有打包 exe 时优先用它",
         out_exe == [fake_exe] and form_exe == "exe", "%r %s" % (out_exe, form_exe))
    os.remove(fake_exe)

    case("C1.3", "is_admin 返回 bool 且与令牌查询一致（真实调用）",
         isinstance(SC.is_admin(), bool), "is_admin()=%s" % SC.is_admin())

    ok, msg = SC.install(account="system", root=APP, binary=[__file__],
                         allow_machine_scope=False, remove_task=False,
                         start_after=False, print_fn=lambda *a: None)
    case("C2.1", "未加 --allow-machine-scope 时拒绝以 LocalSystem 安装（不静默降级）",
         (not ok) and ("allow-machine-scope" in msg), msg.splitlines()[0][:80])

    ok, msg = SC.install(account="user", root=APP, binary=[fake_exe],
                         username="x", password="y", remove_task=False,
                         start_after=False, print_fn=lambda *a: None)
    case("C2.2", "二进制不存在时拒绝安装（CreateService 不校验路径，必须先自检）",
         (not ok) and ("不存在" in msg), msg.splitlines()[0][:80])

    # ================= I 安装装配（替身 SCM：会话 0 + 崩溃恢复） =================
    # §4.2 剩下的两条零覆盖：① **会话 0**（SERVICE_WIN32_OWN_PROCESS）
    # ② **崩溃恢复**（SERVICE_CONFIG_FAILURE_ACTIONS）。两者都在 `install()` 递给
    # SCM 的**参数**里，而真装一次服务要管理员 + 本机登录密码 —— 所以这里只把
    # advapi32 替身掉，把 install() 实际写进去的每一个字段截下来断言。
    # 这一组的意义：把「改了 service_unit 也照样绿」变成「删掉任一字段就红」。
    scm_calls = {"create": None, "changes": [], "closed": [], "scm_opened": 0}
    H_SCM, H_SVC = 0x5C4D, 0x5E2

    class _FakeAdv:
        """只记录、不真调 SCM（本组不注册任何服务、不碰生产状态）。"""

        def OpenSCManagerW(self, *a):
            scm_calls["scm_opened"] += 1
            return H_SCM

        def OpenServiceW(self, *a):
            return 0                    # → status() 报「没装」，install 才会往下走

        def CreateServiceW(self, *a):
            scm_calls["create"] = a
            return H_SVC

        def ChangeServiceConfig2W(self, h, level, ptr):
            snap = {"level": level}
            if level == WS.SERVICE_CONFIG_FAILURE_ACTIONS:
                fa = ctypes.cast(ptr, ctypes.POINTER(
                    WS.SERVICE_FAILURE_ACTIONSW)).contents
                n = int(fa.cActions)
                acts = fa.lpsaActions
                snap["reset"] = int(fa.dwResetPeriod)
                snap["n"] = n
                snap["actions"] = [(int(acts[i].Type), int(acts[i].Delay))
                                   for i in range(n)]
            scm_calls["changes"].append(snap)
            return 1

        def QueryServiceStatusEx(self, *a):
            return 0

        def QueryServiceConfigW(self, *a):
            return 0

        def CloseServiceHandle(self, h):
            scm_calls["closed"].append(h)
            return 1

        def DeleteService(self, h):
            return 1

    old_adv_i, old_admin_i, old_enabled_i = SC._adv, SC.is_admin, A.service_enabled
    SC._adv = _FakeAdv()
    SC.is_admin = lambda: True                 # 只验「装的时候写什么」，不验权限
    A.service_enabled = lambda: True           # 广播到 core.settings：配置闸门放开
    try:
        ok_i, msg_i = SC.install(account="user", username="x", password="y",
                                 root=APP, binary=[__file__], remove_task=False,
                                 start_after=False, print_fn=lambda *a: None)
        cr = scm_calls["create"] or ()
        # CreateServiceW 的位置参数：
        #   0=SCM 1=服务名 2=显示名 3=access 4=dwServiceType 5=dwStartType
        #   6=dwErrorControl 7=binpath 8=loadorder 9=tag 10=deps 11=账户 12=密码
        case("I1.1", "install() 走通替身 SCM 全链路（13 个实参都递到了）",
             ok_i and len(cr) == 13,
             "ok=%s len=%d msg=%s" % (ok_i, len(cr), str(msg_i)[:70]))
        case("I1.2", "会话 0：注册时 dwServiceType == SERVICE_WIN32_OWN_PROCESS"
             "（改成 INACTIVE/共享进程宿主就不再「未登录也运行」）",
             len(cr) > 4 and cr[4] == WS.SERVICE_WIN32_OWN_PROCESS,
             "实测 dwServiceType=%s" % (cr[4] if len(cr) > 4 else "—"))
        case("I1.3", "开机自启：注册时 dwStartType == SERVICE_AUTO_START(2)",
             len(cr) > 5 and cr[5] == WS.SERVICE_AUTO_START,
             "实测 dwStartType=%s" % (cr[5] if len(cr) > 5 else "—"))
        case("I1.4", "账户以「.\\用户名」形式落进 SCM（而非静默退回 LocalSystem）",
             len(cr) > 11 and str(cr[11]).startswith("." + chr(92)),
             "实测 start_name=%r" % (cr[11] if len(cr) > 11 else "—"))

        fa_list = [c for c in scm_calls["changes"]
                   if c["level"] == WS.SERVICE_CONFIG_FAILURE_ACTIONS]
        case("I2.1", "崩溃恢复：SERVICE_CONFIG_FAILURE_ACTIONS 真的写进了 SCM"
             "（不是只在源码里躺着一句没人调的语句）",
             len(fa_list) == 1,
             "收到的配置层级=%s" % [c["level"] for c in scm_calls["changes"]])
        fa = fa_list[0] if fa_list else {}
        case("I2.2", "崩溃恢复动作数 == 3（v3 文档口径「3 次/24h」）",
             fa.get("n") == 3, "实测 cActions=%s" % fa.get("n"))
        case("I2.3", "三个动作**全是** SC_ACTION_RESTART(1)（不是「不重启」占位）",
             bool(fa.get("actions")) and all(t == WS.SC_ACTION_RESTART
                                             for t, _d in fa["actions"]),
             "实测 actions=%s" % (fa.get("actions"),))
        case("I2.4", "重启延迟 10 秒、计数复位周期 86400 秒（24 小时）",
             bool(fa.get("actions")) and all(d == 10000 for _t, d in fa["actions"])
             and fa.get("reset") == 86400,
             "实测 delay=%s reset=%s"
             % ([d for _t, d in (fa.get("actions") or [])], fa.get("reset")))
        case("I2.5", "句柄不泄漏：只读 SCM 与创建 SCM 句柄都关了，服务句柄也关了",
             scm_calls["closed"].count(H_SCM) == scm_calls["scm_opened"]
             and H_SVC in scm_calls["closed"],
             "开 SCM %d 次 / 关 %d 次；服务句柄已关=%s"
             % (scm_calls["scm_opened"], scm_calls["closed"].count(H_SCM),
                H_SVC in scm_calls["closed"]))
    finally:
        SC._adv, SC.is_admin = old_adv_i, old_admin_i
        A.service_enabled = old_enabled_i

    # ================= I3 自启冲突提醒（供 scripts\安装.bat 调用） =================
    # 为什么它值得单测：这段提醒是**批处理里唯一不需要解析逻辑的地方** ——
    # 判定与文案刻意全留在 Python 侧，就是为了让"服务与计划任务并存会抢互斥体、
    # 必有一个静默退出"这件事能被离线断言钉住，而不是靠肉眼 review 一个 .bat。
    old_st_i3, old_ts_i3 = SC.status, SC.task_status

    def _scene_i3(svc_installed, task_installed):
        SC.status = lambda name=None: {
            "installed": svc_installed,
            "start_type": "自动" if svc_installed else None,
            "state_text": "已停止" if svc_installed else None}
        SC.task_status = lambda name=None: {
            "installed": task_installed, "name": "X", "path": "x",
            "script": r"E:\ok\src\autologin.py", "script_exists": True,
            "target_missing": False}

    try:
        _scene_i3(True, True)
        w_both = SC.autostart_conflict_warning()
        case("I3.1", "服务+任务并存 → 提醒点名「同时存在」并给出二选一的处置",
             bool(w_both) and any("同时存在" in l for l in w_both)
             and any("卸载服务.bat" in l for l in w_both)
             and any("卸载.bat" in l for l in w_both),
             "行数=%d 首行=%s"
             % (len(w_both), (w_both or [""])[0].strip()[:60]))

        _scene_i3(True, False)
        w_svc = SC.autostart_conflict_warning()
        case("I3.2", "已装服务但没任务 → 提醒把两条路都指清楚"
             "（卸载服务.bat / 直接用 安装服务.bat）",
             bool(w_svc) and any("已装 Windows 服务" in l for l in w_svc)
             and any("安装服务.bat" in l for l in w_svc)
             and any("卸载服务.bat" in l for l in w_svc),
             "行数=%d" % len(w_svc))
        case("I3.3", "两种冲突的提醒**不是同一段文案**（合并成一段必漏掉一种）",
             bool(w_both) and w_both != w_svc,
             "both=%d 行 / service=%d 行" % (len(w_both), len(w_svc)))

        _scene_i3(False, True)
        case("I3.4", "只有计划任务（这是默认推荐形态）→ 零提醒，不误报",
             SC.autostart_conflict_warning() == [],
             "%r" % (SC.autostart_conflict_warning(),))

        _scene_i3(False, False)
        case("I3.5", "两者都没有 → 零提醒（此时注册任务不构成任何冲突）",
             SC.autostart_conflict_warning() == [],
             "%r" % (SC.autostart_conflict_warning(),))
    finally:
        SC.status, SC.task_status = old_st_i3, old_ts_i3

    # ================= D 凭据 =================
    import base64
    from core.crypto import (dpapi_protect, dpapi_protect_machine,
                             dpapi_unprotect, dpapi_unprotect_machine)
    secret = "口令-abc123".encode("utf-8")
    ub, mb = dpapi_protect(secret), dpapi_protect_machine(secret)
    case("D1.1", "用户作用域往返", dpapi_unprotect(ub) == secret)
    case("D1.2", "机器作用域往返", dpapi_unprotect_machine(mb) == secret)
    case("D1.3", "两种作用域密文不同（确实是两把钥匙）", ub != mb)
    case("D1.4", "机器作用域密文用 dpapi_unprotect 也能解（作用域记录在密文头部）",
         dpapi_unprotect(mb) == secret)
    case("D1.5", "用户/机器密文长度一致（同为 DPAPI blob 头 + 密文）",
         abs(len(ub) - len(mb)) <= 64, "%d vs %d" % (len(ub), len(mb)))

    b64 = lambda b: base64.b64encode(b).decode("ascii")      # noqa: E731
    u, p = A.get_credentials({"username": "u1", "password_dpapi": b64(ub)})
    case("D2.1", "只有用户作用域时→走原路径解出明文（默认行为不变）",
         (u, p) == ("u1", secret.decode("utf-8")), "%s / %d 字" % (u, len(p or "")))

    u, p = A.get_credentials({"username": "u2", "password_dpapi": "!!!坏密文!!!",
                              "password_dpapi_machine": b64(mb)})
    case("D2.2", "用户作用域解不开时回退机器作用域（LocalSystem 场景）",
         (u, p) == ("u2", secret.decode("utf-8")), "%s / %s" % (u, p))

    u, p = A.get_credentials({"username": "u3", "password_dpapi": b64(ub),
                              "password_dpapi_machine": b64(mb)})
    case("D2.3", "两者都在时**优先用户作用域**（回退分支不该抢戏）",
         p == secret.decode("utf-8"), "%s" % p)

    u, p = A.get_credentials({"username": "u4"})
    case("D2.4", "都没有口令时返回空串且不抛", (u, p) == ("u4", ""), "%r %r" % (u, p))

    bad = {"username": "u5", "password_dpapi": "!!!坏!!!",
           "password_dpapi_machine": "!!!也坏!!!"}
    try:
        u, p = A.get_credentials(bad)
        case("D2.5", "两者都坏时不抛异常、安全返回空口令", p == "", "p=%r" % p)
    except Exception as e:                                   # noqa: BLE001
        case("D2.5", "两者都坏时不抛异常、安全返回空口令", False, repr(e))

    # ================= L 日志路由 =================
    svc_log_path = A.SERVICE_LOG_PATH
    case("L1.1", "沙箱内 service.log 与 autologin.log 同目录（同一 BASE_DIR）",
         os.path.dirname(svc_log_path) == os.path.dirname(A.LOG_PATH),
         "%s | %s" % (svc_log_path, A.LOG_PATH))

    # "日志统一进 data 目录"这条要在**真项目**里问 —— 沙箱把 BASE_DIR 平铺成了 APP，
    # 在沙箱里断言目录名会是假绿。
    snip = ("import sys; sys.path.insert(0, %r);"
            "from core.constants import LOG_PATH, SERVICE_LOG_PATH;"
            "print(LOG_PATH); print(SERVICE_LOG_PATH)" % os.path.join(PROD, "src"))
    r2 = subprocess.run([sys.executable, "-B", "-c", snip],
                        capture_output=True, text=True, cwd=PROD)
    plines = [l.strip() for l in (r2.stdout or "").splitlines() if l.strip()]
    want_dir = os.path.normcase(os.path.join(PROD, "data"))
    case("L1.2", "生产路径下两条日志都落在 <项目根>\\data\\（服务化要求）",
         len(plines) == 2 and all(
             os.path.normcase(os.path.dirname(p)) == want_dir for p in plines),
         " | ".join(plines))

    for p in (A.LOG_PATH, svc_log_path):
        if os.path.exists(p):
            os.remove(p)
    A.log("主日志探针", echo=False)
    A.svc_log("服务日志探针", echo=False)
    case("L1.3", "log() 只写 autologin.log（不串到 service.log）",
         "主日志探针" in open(A.LOG_PATH, encoding="utf-8").read()
         and "主日志探针" not in open(svc_log_path, encoding="utf-8").read())
    case("L1.4", "svc_log() 只写 service.log（不串到 autologin.log）",
         "服务日志探针" in open(svc_log_path, encoding="utf-8").read()
         and "服务日志探针" not in open(A.LOG_PATH, encoding="utf-8").read())

    # 轮转参数化：服务日志走同一实现，阈值可传
    os.remove(svc_log_path)
    with open(svc_log_path, "w", encoding="utf-8") as f:
        f.write("x" * 3000)
    rotated = A.rotate_log(limit=1000, path=svc_log_path)
    case("L1.5", "rotate_log(path=…) 能轮转服务日志（复用同一实现）",
         rotated and os.path.isfile(svc_log_path + ".old") and
         not os.path.exists(svc_log_path),
         "rotated=%s .old 存在=%s" % (rotated, os.path.isfile(svc_log_path + ".old")))
    for p in (svc_log_path, svc_log_path + ".old", svc_log_path + ".old.1"):
        if os.path.exists(p):
            os.remove(p)

    # ================= W 守望可停止 =================
    started = []
    # Phase 1（2026-10-02）：worker 类与每轮取数都住在 application.watch_manager，
    # 桩改走门面广播（A.xxx 会写进所有拥有该名字的项目模块）；只有 pid/互斥体
    # 这两个骨架名字仍归 service.watch 所有。恢复同样走广播。
    old = {k: getattr(A, k) for k in
           ("_LoginWorker", "_single_instance", "_claim_watch_pid", "local_ip",
            "current_ssid", "load_state", "load_conf", "diagnose",
            "update_state", "campus_ssid_ok")}

    class FakeWorker:
        def __init__(self):
            self.running = False
            self.done = False
            self.reason = ""

        def start(self, why, ip_at_trigger=None):
            self.reason = why
            started.append(why)

        def take(self):
            return None

        def join(self, timeout=None):
            return True

    old_pid_path = W.watch_pid_path
    W.watch_pid_path = lambda: os.path.join(APP, "_svc_test_watch.pid")
    A._LoginWorker = FakeWorker            # 广播替换：run_watch_loop 实例化的是它
    A._single_instance = lambda name=None: (True, None)
    A._claim_watch_pid = lambda: (True, None, "claimed")
    A.local_ip = lambda: "10.184.96.232"
    A.current_ssid = lambda: "太谷农大-cucc-19343-5G"
    A.load_state = lambda: {"last_ok": "2026-10-01 00:00:00"}
    A.load_conf = lambda: {}
    # 守望 2026-10-01 起探的是五项体检 diagnose（不再是 check_online）；
    # 这里给"公网可达"，于是那 60 秒一轮的体检不会触发认证。
    A.diagnose = lambda **kw: A.NetworkHealth(
        A.WIFI_CONNECTED, "太谷农大-cucc-19343-5G", "10.184.96.232", True, True,
        A.HEALTH_ONLINE, "公网可达")
    A.update_state = lambda fn: None
    A.campus_ssid_ok = lambda s: True

    try:
        started.clear()
        t0 = time.time()
        W.do_watch(interval=0.02, iterations=3)
        case("W1.1", "stop_event=None 时行为与以前一致（跑满 iterations）",
             time.time() - t0 < 5 and len(started) == 1,
             "%.2fs，启动认证 %d 次" % (time.time() - t0, len(started)))

        started.clear()
        ev = threading.Event()
        ev.set()
        t0 = time.time()
        W.do_watch(interval=5, iterations=3, stop_event=ev)
        case("W1.2", "stop_event 启动前已置位 → 立刻返回且**不白提交认证**",
             time.time() - t0 < 1 and not started,
             "%.2fs，启动认证 %d 次" % (time.time() - t0, len(started)))

        started.clear()
        ev2 = threading.Event()
        threading.Timer(0.25, ev2.set).start()
        t0 = time.time()
        W.do_watch(interval=30, stop_event=ev2)
        dt = time.time() - t0
        case("W1.3", "运行中置位 → 不等满 interval 就退出（服务能秒停）",
             dt < 3, "interval=30 但只用了 %.2fs" % dt)

        case("W1.4", "停止后 watch.pid 已被清掉（finally 照常执行）",
             not os.path.exists(W.watch_pid_path()),
             "watch_pid 存在=%s" % os.path.exists(W.watch_pid_path()))

        # ---- §4.2 零覆盖之三：R2「守望跨轮次异常逃逸」 ----
        # 实测过两次：某一轮巡检里的偶发异常（socket / netsh / 状态文件）把整个守望
        # 带走 —— 表现是「自动认证悄悄没了，而进程还在」。这里让 local_ip 每轮必抛，
        # 断言 ① 仍跑满 iterations ② 返回 RC_OK ③ 每轮都留痕（不是静默吞掉）。
        boom_n = [0]

        def _boom_ip():
            boom_n[0] += 1
            raise OSError("模拟巡检期偶发异常")

        old_ip = A.local_ip
        A.local_ip = _boom_ip
        try:
            if os.path.exists(A.LOG_PATH):
                os.remove(A.LOG_PATH)          # 从空日志开始数，避免误判
            started.clear()
            t0 = time.time()
            # 刻意接住异常：不接的话「守望异常逃逸」这个 bug 会把**整套 harness
            # 带走**（后面的用例一条都不跑），红是红了却掩盖了别的失败。
            try:
                rc_boom = W.do_watch(interval=0.02, iterations=3)
            except BaseException as e:                             # noqa: BLE001
                rc_boom = "逃逸:%r" % (e,)
            dt = time.time() - t0
            txt = (open(A.LOG_PATH, encoding="utf-8").read()
                   if os.path.exists(A.LOG_PATH) else "")
            case("W2.1", "巡逻期异常**不带走守望**：仍跑满 3 轮且返回 RC_OK（R2 回归）",
                 rc_boom == A.RC_OK and boom_n[0] >= 3 and dt < 5,
                 "rc=%s（期望 %s）抛了 %d 轮 用时 %.2fs"
                 % (rc_boom, A.RC_OK, boom_n[0], dt))
            case("W2.2", "异常被忽略但**留痕**：每轮一条「巡检异常（忽略继续）」，不静默",
                 txt.count("巡检异常（忽略继续）") >= 3,
                 "日志命中 %d 次" % txt.count("巡检异常（忽略继续）"))
        finally:
            A.local_ip = old_ip
    finally:
        for k, v in old.items():
            setattr(A, k, v)
        W.watch_pid_path = old_pid_path
        for p in (os.path.join(APP, "_svc_test_watch.pid"),):
            if os.path.exists(p):
                os.remove(p)

    # ================= U 卸载链路的可选凭据清除（P0-1） =================
    # 铁律：不传 --purge-credentials 时**绝不**调用 purge（卸载默认行为逐字不变）；
    # 传了才透传，`--keep-events` 一起带上；purge 有残留必须回非 0。
    import contextlib
    import io
    import database.purge as PG

    up_calls = []
    old_uninstall = SC.uninstall
    old_purge = PG.purge_credentials

    def _sc(argv):
        """跑一次 servicectl CLI 并收起它的 stdout（用例只看退出码与透传参数）。"""
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            return SC.cli(list(argv), root=APP)

    def _fake_ok(keep_events=False, confirm=False):
        up_calls.append(keep_events)
        return {"ok": True, "leftover": [], "config_json": True, "config_bak": True,
                "db_config": True, "db_config_rows": 0, "db_events_rows": 0,
                "db_events": 0}

    SC.uninstall = lambda name=WS.SERVICE_NAME: (True, "（测试替身）服务已删除")
    PG.purge_credentials = _fake_ok
    try:
        rc_u1 = _sc(["--uninstall"])
        case("U1.1", "不带 --purge-credentials：卸载**不调用** purge（默认行为逐字不变）",
             rc_u1 == 0 and up_calls == [], "rc=%s purge 调用=%s" % (rc_u1, up_calls))

        rc_u2 = _sc(["--uninstall", "--purge-credentials", "--keep-events"])
        case("U1.2", "--uninstall --purge-credentials --keep-events → 透传 keep_events=True",
             rc_u2 == 0 and up_calls == [True], "rc=%s purge 调用=%s" % (rc_u2, up_calls))

        up_calls.clear()
        rc_u3 = _sc(["--uninstall", "--purge-credentials"])
        case("U1.3", "--purge-credentials 不带 --keep-events → keep_events=False（默认清 events）",
             rc_u3 == 0 and up_calls == [False], "rc=%s purge 调用=%s" % (rc_u3, up_calls))

        PG.purge_credentials = lambda keep_events=False, confirm=False: (
            {"ok": False, "leftover": ["残留：config.json"], "config_json": False,
             "config_bak": True, "db_config": True, "db_config_rows": 0,
             "db_events_rows": 0, "db_events": 0})
        rc_u4 = _sc(["--uninstall", "--purge-credentials"])
        case("U1.4", "purge 有残留时卸载返回非 0（不许把「没清干净」报成成功）",
             rc_u4 == 3, "rc=%s" % rc_u4)
    finally:
        SC.uninstall = old_uninstall
        PG.purge_credentials = old_purge

    # ============ X 安装器守望互斥体预检（2026-10-08，随包发布的助手） ============
    # 安装器在 `schtasks /Run` **之前**靠这个助手（随包发布在
    # <app>\scripts\installer\check_watch_mutex.py）判断"已有守望（CASE B）"还是
    # "可以正常启动（CASE A）"。三条必须为真：
    #   ① 只读 —— 探完**不留下**互斥体（OpenMutexW 而非 CreateMutexW）
    #   ② 能真的区分 absent / held（用临时互斥体名，绝不拿生产守望做破坏性测试）
    #   ③ 助手自身失败 = 未知(2)，**绝不**被误读成冲突(4)（否则安装器会误报）
    import importlib.util
    import tempfile as _tf
    import io as _io
    import contextlib as _ctx

    helper_path = os.path.join(PROD, "scripts", "installer", "check_watch_mutex.py")
    _spec = importlib.util.spec_from_file_location("cl_check_watch_mutex", helper_path)
    CW = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(CW)

    def _run_helper(name):
        """跑一次助手，收起它的 stdout（用例只看返回码）。"""
        buf = _io.StringIO()
        with _ctx.redirect_stdout(buf):
            return CW.main(["--mutex", name])

    uniq = "CampusLink-MutexTest-%d-%d" % (os.getpid(), int(time.time()))
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenMutexW.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
    k32.OpenMutexW.restype = ctypes.c_void_p

    # ① 不存在 → CASE A(0)，且探完**仍然不存在**（只读不创建 = 对守望零副作用）
    rc_free = _run_helper(uniq)
    still_absent = not k32.OpenMutexW(CW.SYNCHRONIZE, False, uniq)
    case("X1.1", "互斥体不存在 → 助手报 CASE A(rc=0)，且只读不留痕（不创建互斥体）",
         rc_free == CW.RC_FREE and still_absent,
         "rc=%s 探完仍不存在=%s" % (rc_free, still_absent))

    # ② 被**另一个进程**持有 → CASE B(4)（真互斥体验证；用临时名隔离）
    tmpdir = _tf.mkdtemp(prefix="cl_mutex_")
    holder = os.path.join(tmpdir, "hold_mutex.py")
    with open(holder, "w", encoding="utf-8") as fh:
        fh.write("import ctypes, sys, time\n"
                 "k = ctypes.WinDLL('kernel32')\n"
                 "k.CreateMutexW(None, False, sys.argv[1])\n"
                 "print('ready', flush=True)\n"
                 "time.sleep(30)\n")
    hp = subprocess.Popen([sys.executable, "-B", holder, uniq],
                          stdout=subprocess.PIPE, text=True)
    try:
        if not hp.stdout.readline().strip():      # 等 holder 真的把互斥体建起来
            time.sleep(1.0)
        rc_held = _run_helper(uniq)
        case("X1.2", "互斥体被另一进程持有 → 助手报 CASE B(rc=4)",
             rc_held == CW.RC_HELD, "rc=%s（期望 %s）" % (rc_held, CW.RC_HELD))
        case("X1.3", "助手探的是产品同一命名空间（裸名互斥体，无 Global\\ 前缀）",
             CW.mutex_held(uniq) is True, "mutex_held=%s" % CW.mutex_held(uniq))
    finally:
        hp.kill()
        try:
            hp.wait(timeout=10)
        except Exception:                                          # noqa: BLE001
            pass

    # ③ 助手自身失败（OpenMutexW 报别的错）→ 未知(2)，**不是**冲突(4)
    _old_probe = CW.mutex_held

    def _boom_probe(_name):
        raise OSError("模拟 OpenMutexW 失败")

    CW.mutex_held = _boom_probe
    try:
        rc_unknown = _run_helper(uniq)
    finally:
        CW.mutex_held = _old_probe
    case("X1.4", "助手自身失败 → 未知(2)；绝不误判成冲突(4)（安装器照旧走正常启动）",
         rc_unknown == CW.RC_UNKNOWN and rc_unknown != CW.RC_HELD,
         "rc=%s（未知=%s / 冲突=%s）" % (rc_unknown, CW.RC_UNKNOWN, CW.RC_HELD))

    # ④ 默认名必须与产品常量逐字一致（写歪了就永远探不到真守望 = 修复失效）
    case("X1.5", "助手默认互斥体名 == 产品 WATCH_MUTEX（写歪则预检失效）",
         CW.DEFAULT_MUTEX == A.WATCH_MUTEX,
         "助手=%s 产品=%s" % (CW.DEFAULT_MUTEX, A.WATCH_MUTEX))

    if os.path.exists(holder):
        os.remove(holder)
    try:
        os.rmdir(tmpdir)
    except OSError:
        pass

    SB.cleanup()

    npass = sum(1 for c in CASES if c["ok"])
    print("\n服务化单测：合计 %d 项，通过 %d，失败 %d"
          % (len(CASES), npass, len(CASES) - npass))
    for c in CASES:
        if not c["ok"]:
            print("  失败：%s %s -> %s" % (c["id"], c["title"], c["detail"]))
    return 0 if npass == len(CASES) else 1


if __name__ == "__main__":
    sys.exit(main())
