"""service/watch.py

业务服务层 —— 守望的**常驻骨架**：单实例互斥、watch.pid 原子抢占与核对、
循环计时与优雅停止、运行状态快照（watch_status）。

2026-10-02 Phase 1：守望的**业务决策**（该不该认证 / 阶段机 / 体检触发 / 调度登录）
已迁往 `application/watch_manager.py`，本文件不再直接处理业务 —— do_watch 在
单实例与 pid 抢占之后委托 `run_watch_loop()`。历史搬移说明：本文件由
src/autologin.py 机械搬移而来（2026-10-01 分层重构）。

兼容再导出：parse_ts / watch_should_login / _LoginWorker 等名字历史上住在
本模块（门面与旧调用方按 `service.watch.X` 取用），迁走后在这里原样再导出，
门面 `from service.watch import ...` 一行未改。
"""

import os
import time

from application.watch_manager import (
    _PHASE_BY_RESULT, _LoginWorker, _log_phase, _login_worker_thread,
    _watch_phase, _watch_settle_ip, parse_ts, run_watch_loop, watch_should_login,
)
from core.constants import (BASE_DIR, RC_SKIPPED, WATCH_HEALTH_INTERVAL,
                            WATCH_INTERVAL, WATCH_MUTEX, WATCH_PID_FILE,
                            WATCH_PID_STALE_GRACE, _CREATE_NO_WINDOW)
from core.logio import log
from core.proc import _pid_alive, run_windows_text
from database.repository import load_state


def _single_instance(name=WATCH_MUTEX):
    """命名互斥体做单实例：已有守望在跑时返回 (False, handle)。

    句柄必须显式声明 HANDLE 类型：ctypes 默认按 c_int 取返回值，
    64 位下句柄会被截断成 32 位，句柄可能被误判成"没拿到"。
    """
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL,
                                     wintypes.LPCWSTR]
        k32.CreateMutexW.restype = wintypes.HANDLE
        h = k32.CreateMutexW(None, False, name)
        if not h:
            return True, None                    # 拿不到互斥体也不拦着（宁可真跑）
        if ctypes.get_last_error() == 183:       # ERROR_ALREADY_EXISTS
            return False, h
        return True, h
    except Exception:
        return True, None
def watch_pid_path():
    return os.path.join(BASE_DIR, WATCH_PID_FILE)
def do_watch(interval=WATCH_INTERVAL, iterations=None, stop_event=None,
             health_interval=None):
    """守望模式：常驻盯 SSID/IP，符合条件就自动认证（方案 §29/§30）。

    - 启动先跑一次常规认证（`login_manager.ensure_login()`）：保持原来"开机登录后认证一次"的语义。
      **但它跑在后台 worker 里**（方案 §30）—— main 里那段"等网络就绪"最坏 ~90 秒，
      同步做就是守望头 90 秒完全不巡检；
    - 之后每 interval 秒看一次，只有「校园 SSID + IP 变了 + 距上次成功够久」
      才触发认证；触发也丢给 worker，**循环不停**（否则认证期间换的网会被漏掉）；
    - 任何异常都吃掉继续守 —— 常驻进程不能因为一次探测失败就退出；
    - 单实例（两道）：① 命名互斥体；② `watch.pid` + 命令行双校验（防互斥体退化时双开，
      见 `_other_watcher_pid`）。任一判定"已有守望在跑"都直接 `RC_SKIPPED` 退出；
    - `iterations` 只给离线单测用（跑几轮就返回）。
    - `stop_event`（2026-10-01 服务化新增）：**Windows 服务用它优雅停止守望**。
      传 `None`（默认）时行为与以前**逐字一致**（走原来的 `time.sleep`）；传一个
      `threading.Event` 时改用它做可中断等待 —— 服务控制台一按"停止"，等待立刻
      返回，跳出循环并照常走完 `finally`（等认证 worker 收尾 + 删 `watch.pid`）。
      **认证流程本身一行未动**，这里只换了"怎么睡"。
    - `health_interval`（2026-10-01 新增）：两次**网络健康诊断**之间的最小间隔
      （秒，墙钟）。诊断本身每 `WATCH_OFFLINE_EVERY` 轮触发一次，这个参数是
      **下限保险**：`--interval=1` 时轮次门槛会退化成 12 秒一次，加上它就能保证
      真实周期不短于 60 秒（"不要增加高频请求"）。
      ⚠ 默认写 `None` 而不是 `=WATCH_HEALTH_INTERVAL`：**默认参数在 def 时就绑定**，
      写成常量的话，验收沙箱给模块属性赋值（`A.WATCH_HEALTH_INTERVAL = 0`）就失效了
      —— 而全仓的"可打桩"约定靠的正是**调用时**读模块全局。
    """
    if health_interval is None:
        health_interval = WATCH_HEALTH_INTERVAL
    ok, _handle = _single_instance()
    if not ok:
        log("[守望] 已经有一个守望在运行，本次直接退出（无需重复启动）")
        # D7：单实例已在跑 = "没事可做"，不是失败（任务计划程序会记 0x4，
        # README 需要有说明：非 0 不代表守望出错）。
        return RC_SKIPPED

    # 第二道闸门：**原子抢占** `watch.pid`（方案 §8 的双校验 + 同秒竞态，D22 补）。
    # 为什么光有互斥体不够：① `_single_instance()` 拿不到互斥体时**不拦着**
    # （"宁可真跑"）——互斥体一旦退化，两个守望就会同时跑起来，各盯各的 5 秒、
    # 都在写 state.json，而 `--watch-stop` 按 watch.pid 只能停掉其中一个；
    # ② 同秒启动时，"读一下再写"也有两边都读到"没文件"再各自写的窗口。
    # 语义与 D7 一致："已经有一个在跑" = 跳过（4），不是失败（3）。
    # ⚠ 让路时**绝不覆盖** watch.pid：覆盖等于把老守望的踪迹抹掉，之后谁也停不掉它。
    claimed, other, why = _claim_watch_pid()
    if not claimed:
        if other:
            log("[守望] 检测到另一个守望还在跑（PID %d，见 %s）——本次跳过，不重复启动"
                % (other, WATCH_PID_FILE))
        else:
            log("[守望] %s 正被另一个进程抢占（%s）——本次跳过，不重复启动"
                % (WATCH_PID_FILE, why))
        return RC_SKIPPED
    if why != "claimed":
        # 拿不到文件（权限/杀软占用）也别拦着 —— 与 _single_instance 同一个取向，
        # 但必须留痕，不能让降级悄悄发生。
        log("[守望] %s 抢占降级（%s）：本次不加文件锁继续" % (WATCH_PID_FILE, why))

    try:
        # Phase 1（2026-10-02）：单实例 / pid 抢占之后，每轮的业务序列在 application
        # 层执行（application/watch_manager.py::run_watch_loop）；本函数只剩"常驻骨架"
        # —— 业务决策不再住在 service 层。watch.pid 的清理留在骨架层：无论业务循环
        # 怎么结束，pid 文件都要摘掉（与原 finally 相同语义）。
        return run_watch_loop(interval=interval, iterations=iterations,
                              stop_event=stop_event, health_interval=health_interval)
    finally:
        try:
            os.remove(watch_pid_path())
        except OSError:
            pass
def _process_cmdline(pid):
    """取某个 PID 的命令行（PowerShell 优先、wmic 兜底）；读不到返回 None。

    ⚠ 2026-10-03 F4：原来两条命令都走 `text=True` 且**不带 encoding** ⇒ 本机
    `PYTHONUTF8=1` 下按 utf-8 严格解码，而这两条命令的输出可能是 GBK
    ⇒ `UnicodeDecodeError` 被 `except Exception: continue` 吞成"这条命令没结果"
    ⇒ 两条都失败时返回 None，而 `_pid_is_watcher(None)` 是 False（"宁可不杀"，
    方向是安全的）—— 但状态页会因此**误报"残留"**。现在解码交给
    `decode_console_output`（多编码 + latin-1 兜底），永不抛。
    """
    cmds = [
        ["powershell", "-NoProfile", "-NonInteractive", "-Command",
         "(Get-CimInstance Win32_Process -Filter ('ProcessId=%d')).CommandLine" % pid],
        ["wmic", "process", "where", "ProcessId=%d" % pid,
         "get", "CommandLine", "/value"],
    ]
    for cmd in cmds:
        q = run_windows_text(cmd, timeout=20)
        if q is None:
            continue                    # 这条命令起不来/超时 → 换下一条
        for ln in (q.stdout or "").splitlines():
            ln = ln.strip()
            if not ln:
                continue
            if ln.lower().startswith("commandline="):
                ln = ln.split("=", 1)[1].strip()
            if ln:
                return ln
    return None
def _pid_is_watcher(cmdline):
    """纯函数：这条命令行是不是"本项目的守望"（防 PID 复用误杀，方案 §8 / W10）。

    必须同时含 `autologin.py` 与 `--watch`，而且不能是 `--watch-stop` 自己。
    读不到命令行（None）→ False：**宁可不杀**，也不要误杀别人的 Python 进程。
    """
    if not cmdline:
        return False
    low = str(cmdline).lower()
    if "autologin.py" not in low or "--watch" not in low:
        return False
    if "--watch-stop" in low:
        return False
    return True
def _other_watcher_pid():
    """`watch.pid` 里记的**另一个**存活守望的 PID；没有 / 过期 / 不是守望 → None。

    与 `cmd_watch_stop()` 同一套判据（方案 §8）：PID 存活**且**命令行确实是
    `autologin.py --watch`（`_pid_is_watcher` 已排除 `--watch-stop` 自己）。
    额外排除"就是本进程"（PID 复用/自己写过的痕迹）。

    读不到命令行（权限不足 / 工具缺失）→ `_pid_is_watcher(None)` = False → 返回 None：
    **宁可不拦**，与"宁可不杀"同一个取向 —— 兜底不能让守望彻底起不来。
    被 `do_watch()` 调用（定义顺序在后，运行时解析，无前向引用问题）。
    """
    try:
        with open(watch_pid_path(), encoding="utf-8") as fh:
            pid = int((fh.read() or "").strip() or 0)
    except (OSError, ValueError):
        return None
    if pid <= 0 or pid == os.getpid():
        return None
    if not _pid_alive(pid):
        return None
    if not _pid_is_watcher(_process_cmdline(pid)):
        return None
    return pid
def _watch_pid_mid_write(path):
    """`watch.pid` 存在但**内容读不出来**：是"别人刚创建、还没写内容"还是"崩溃残留"？

    两条判据，顺序不能反：
      1. 内容能读成一个正数 PID → **不算"正在写"**：对方已经落盘了。哪怕这个 PID 已死、
         或命令行不是守望（PID 复用），那也属于明确的"陈旧"，调用方会立刻接管；
      2. 只有内容读不出一个正数 PID（空文件 / 不是数字），才按文件年龄宽限：
         比 `WATCH_PID_STALE_GRACE` 新 → 当作"别人刚创建、还没写"让路；
         已经放旧了 → 残留，可以接管。
    文件已经不存在 → False（不算正在写）。

    ⚠ 第 1 条是 2026-10-01 补的。原来只看年龄，于是"守望被强杀后 10 秒内再启动"会被
    它自己刚留下的 pid 文件挡住：新守望直接 `skipped` 退出，表面看是"已有守望在跑"，
    实际一个都没跑 —— 与方案 §8"陈旧的要能被接管，不能拦住正常启动"相反。
    """
    try:
        with open(path, encoding="utf-8") as fh:
            raw = (fh.read() or "").strip()
        if raw.isdigit() and int(raw) > 0:
            return False                   # 内容完整：陈旧（死 PID / PID 复用），可接管
    except OSError:
        return False
    try:
        age = time.time() - os.path.getmtime(path)
    except OSError:
        return False
    return age < WATCH_PID_STALE_GRACE
def _claim_watch_pid():
    """第二道闸门：**原子**抢占 `watch.pid`（启动即写自己的 PID）。

    返回 `(是否抢到, 对方 PID 或 None, 原因)`；原因取值：`claimed` / `alive` /
    `claiming` / `busy` / `degraded:<异常>`。

    为什么必须是"原子抢占"而不是"读一下再写"：两个守望同秒启动时，两边都可能先读到
    "没有文件 / 内容陈旧"再各自写入 —— 那就是放行两个。这里用 `O_CREAT|O_EXCL`
    （Windows 的 CreateFile CREATE_NEW）让**创建文件本身**成为判定：并发的两个进程里
    只有一个能创建成功，另一个必然拿到 `FileExistsError`。

    已有文件时怎么判（陈旧的要能被接管，**不能**拦住正常启动）：
      · 内容里的 PID 存活 **且** 命令行确实是守望 → 有人在跑 → 让路（`alive`）；
      · 内容里的 PID 已死 / 命令行不是守望（PID 复用）→ 陈旧 → 改名清掉后重抢；
      · 内容读不出来（空 / 半截）→ 文件很新就当"别人正在抢"让路（`claiming`），
        放旧了就按残留清掉重抢（`_watch_pid_mid_write`）。
    清陈旧用 **rename** 而不是直接删：同一个文件只有一个进程能改名成功，
    避免"两个都删 → 两个都建"互相踩。拿不到文件（权限/杀软占用）→ `degraded`，
    不拦着（与 `_single_instance` 同一个取向），调用方会留痕。
    """
    path = watch_pid_path()
    for _attempt in range(2):                 # 第 2 轮 = 清掉陈旧文件之后重抢
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            other = _other_watcher_pid()
            if other:
                return False, other, "alive"
            if _watch_pid_mid_write(path):
                return False, None, "claiming"
            try:
                os.replace(path, path + ".stale")     # 抢占式清理（谁改名成功谁负责）
            except OSError:
                continue                              # 别人也刚动过 → 重来一轮
            try:
                os.remove(path + ".stale")
            except OSError:
                pass
            continue
        except OSError as e:                  # noqa: BLE001 —— 文件锁不可用
            return True, None, "degraded:%s" % e
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(str(os.getpid()))
        return True, None, "claimed"
    return False, None, "busy"
def watch_status(verify_cmdline=None):
    """守望运行状态快照（**只读本地**：pid 文件 + 进程 + state 心跳；不发网络请求）。

    返回 dict：`running` / `pid` / `pid_file` / `pid_valid` / `process_alive` /
    `is_watcher` / `phase` / `last_tick` / `started_at` / `interval` / `stale` /
    `stale_file` / `text`。

    ⚠ `stale_file`（2026-10-02 Phase 0 的 0.4 新增）：`watch.pid` 存在但**不对**
    （PID 已死 / 命令行不是守望 / 内容读不出来）。它是**只读诊断** ——
    本函数**不会**去删那个文件。

    为什么"只标记不删除"：状态查询被 `--status` / API 首屏 / 验收探针高频调用，
    在读操作里删文件等于让**读**变成**写**。实测后果：`readonly_probe` 的
    生产文件指纹守卫会把它算成"未解释差异"而报红（守望没跑时尤其明显）。
    清理只发生在两个**明确的写路径**里：`do_watch` 启动时的抢占
    （`_claim_watch_pid`）与 `cmd_watch_stop()`。

    用途：UI 读到这个字段就能提示"有残留 pid 文件，可运行 --watch-stop 清理"，
    **不用去解析 `text` 里的中文**（文案会变，字段不会）。

    ⚠ 判"在不在跑"**必须同时**满足两条：PID 存活 **且** 命令行确实是守望。
    只看其中一条都会被骗过 ——
      · 只看 `state.json` 的 `watch.running`：进程被强杀时那个字段会**残留为 true**；
      · 只看 watch.pid 里的 PID 活着：系统回收 PID 后可能落到别的 Python 进程上。
    （前者是 2026-10-01 复盘过的真实误判，后者是 `cmd_watch_stop()` 防误杀的理由。）

    `verify_cmdline=False` 跳过命令行核对（那要起一个 PowerShell，约 0.5 秒）：
    浅探测/界面首屏用。此时只能信 `process_alive`，**不要**看 `running` 的严格语义；
    `stale_file` 在浅探测下也判不了（不知道命令行），此时它只反映"PID 死了吗"。
    """
    verify = True if verify_cmdline is None else bool(verify_cmdline)
    path = watch_pid_path()
    out = {"running": False, "pid": 0, "pid_file": path, "pid_valid": False,
           "process_alive": False, "is_watcher": False, "phase": "",
           "last_tick": 0, "started_at": 0, "interval": int(WATCH_INTERVAL or 5),
           "stale": False, "stale_file": False, "text": ""}
    pid = 0
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as fh:
                raw = (fh.read() or "").strip()
            pid = int(raw) if raw.isdigit() else 0
        except (OSError, ValueError):
            pid = 0
    out["pid"], out["pid_valid"] = pid, pid > 0
    if pid > 0:
        out["process_alive"] = bool(_pid_alive(pid))
        if out["process_alive"] and verify:
            out["is_watcher"] = bool(_pid_is_watcher(_process_cmdline(pid)))
    out["running"] = bool(out["process_alive"] and (out["is_watcher"] or not verify))
    # 残留判定：**有文件、但它记的 PID 无法确认是"正在跑的守望"**。
    # 刻意不在这删文件（见 docstring 的"只标记不删除"）。
    #
    # ⚠ 浅探测（verify=False）下 `running` 只看 PID 存活，它**分不清**
    #   "守望在跑"与"PID 被复用"。实测就撞上了：PID 3896 活着但已经是别的程序，
    #   浅探测仍报 running=True / text="运行中…" —— 而 UI 首屏走的正是浅探测，
    #   那会让用户看到"守望在运行"却实际上没有（实测 2026-10-02）。
    #   这种情况下 `stale_file` **必须报 True**：宁可在首屏多提示一句
    #   "无法确认"，也不能让 UI 把它当"一切正常"。
    out["stale_file"] = bool(out["pid_valid"] and not (out["running"] and verify))

    # state.json 的 `watch`：阶段与心跳（进程被杀时这段会停止更新 → stale）
    try:
        st = load_state() or {}
    except Exception:                                    # noqa: BLE001 —— 读状态失败不致命
        st = {}
    wh = st.get("watch") if isinstance(st.get("watch"), dict) else {}
    out["phase"] = str(wh.get("phase") or "")
    for key in ("last_tick", "started_at", "interval"):
        try:
            val = int(wh.get(key) or 0)
        except (TypeError, ValueError):                  # 历史数据出现过字符串/浮点
            continue
        if val:
            out[key] = val
    now = time.time()
    if out["last_tick"] and out["interval"]:
        # 卡死判据：心跳**停止更新**这么久就算"进程活着但主循环卡住"。
        # ⚠ 2026-10-03 修：原为 `max(3 * interval, 30)`（= 30 秒），而当时心跳是
        #   **按轮数**写的（6 轮 × 每轮实际 5.2 秒 ≈ **31 秒**）→ 阈值比心跳周期还短，
        #   余量为负 ⇒ 每 31 秒有约 1 秒窗口**误报卡死**（进程其实活着）。
        #   现在两头都改了：心跳按墙钟每 15 秒写（`WATCH_HEARTBEAT_INTERVAL`），
        #   阈值放宽到 60 秒 → 余量约 40 秒。
        #   放宽阈值**不影响**"进程死了"的检出速度 —— 那一路走 `process_alive` /
        #   `stale_file`（PID 存活检查，立刻能判）；这里只管"活着但循环卡住"。
        out["stale"] = (now - out["last_tick"]) > max(6 * out["interval"], 60)

    if out["running"] and verify:
        # 深探测且确认了命令行 → 可以断言"在跑"
        bits = []
        if out["phase"]:
            bits.append("阶段 %s" % out["phase"])
        if out["stale"]:
            bits.append("心跳停在 %s（疑似卡死）"
                        % time.strftime("%H:%M:%S", time.localtime(out["last_tick"])))
        out["text"] = "运行中（PID %d%s）" % (pid, ("，" + "，".join(bits)) if bits else "")
    elif out["running"] and not verify:
        # ⚠ 浅探测：PID 活着但**没核对命令行**，无法区分"守望在跑"与"PID 被复用"
        #   （实测 2026-10-02 就撞上了：PID 3896 活着但已是别的程序）。
        #   这里**不说"运行中"** —— 那是谎报，会让用户以为一切正常而不去查。
        #   也不说"是别的进程"（没证据）。如实说"无法确认" + 给一个可执行的下一步。
        out["text"] = ("未运行（PID %d 存活但未核对命令行，无法确认是不是本项目的守望；"
                       "运行 --watch-stop 可确认并清理）" % pid)
    elif out["process_alive"]:
        # 深探测确认了：活着但命令行不是守望 → PID 被复用，watch.pid 是残留
        out["text"] = "未运行（PID %d 是别的进程，watch.pid 是残留）" % pid
    elif pid > 0:
        out["text"] = "未运行（PID %d 已不存在，watch.pid 是残留）" % pid
    elif os.path.isfile(path):
        out["text"] = "未运行（watch.pid 存在但读不出 PID）"
    else:
        out["text"] = "未运行（没有 %s）" % WATCH_PID_FILE
    return out
