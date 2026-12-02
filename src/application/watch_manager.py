# -*- coding: utf-8 -*-
"""application/watch_manager.py — **守望业务**（Phase 1 新增的应用层）。

## 职责（用户规格）

- 自动检测：SSID/IP 采样判定、网络健康诊断（五项体检）的触发策略；
- 调度登录：把一次认证丢给后台 worker（守望巡检不阻塞）；
- 管理运行状态：阶段机（PHASE_*）、watch 健康心跳、IP 基准（§31）。

`service/watch.py` 从此只保留**常驻骨架**（单实例互斥、watch.pid 原子抢占、
pid 存活/命令行核对、循环计时与优雅停止），业务决策全部走本模块 ——
watch.py 不再直接处理业务。

## 与 service/watch.py 的边界（Phase 1 架构裁定）

- **本模块**（业务）：`watch_should_login` 判定矩阵、阶段机、健康诊断触发、
  worker（调度+执行登录）、`run_watch_loop`（每轮的业务序列）；
- **watch.py**（基础设施）：互斥体/pid/命令行核对、`do_watch` 兼容入口
  （先做单实例与 pid 抢占，再委托 `run_watch_loop`）。
- 依赖方向：`watch.py → 本模块 → login_manager`，**单向**；本模块**不 import**
  service.watch —— 原 `watch.py:180` 的 `from cli.main import main`（service→cli
  倒挂）就此退役，worker 直呼 `login_manager.ensure_login()`。

## 打桩兼容（验收网约定，改前必读）

对下层函数一律**模块级 import**（local_ip / current_ssid / diagnose / load_state /
update_state / log …），门面广播 `A.xxx = 桩` 才能到达本模块 —— W4/W6/W7 的
采样序列与观测全部依赖这一语义。`_login_worker_thread`（线程缝，W18 换回真线程用）
也迁到这里，广播同样覆盖。
"""

import os
import threading
import time

from application.login_manager import ensure_login
from core.campus import campus_ssid_ok
from core.constants import (PHASE_AUTHENTICATING, PHASE_FAILED,
                            PHASE_NETWORK_UNKNOWN, PHASE_NOT_CAMPUS, PHASE_OFFLINE,
                            PHASE_ONLINE, PHASE_STARTING, PHASE_SUCCESS,
                            PHASE_UNCONFIRMED, PHASE_WAITING_BACKOFF, RC_FAILED,
                            RC_OK, RESULT_FAILED, RESULT_LOGIN_OK, RESULT_ONLINE,
                            RESULT_TAKEOVER_NEED, RESULT_UNCONFIRMED,
                            WATCH_HEARTBEAT_INTERVAL, WATCH_JOIN_TIMEOUT, WATCH_MIN_GAP,
                            WATCH_OFFLINE_EVERY, WATCH_SSID_PREFIX,
                            WATCH_SSID_REFRESH)
from core.logio import log
from database.config import load_conf
# Phase 2：状态读写经唯一数据网关 repository（名字逐字不变 → 桩仍可达）
from database.repository import _watch_health, load_state, update_state
from network.health import HEALTH_ONLINE, diagnose
from network.iface import current_ssid, local_ip

__all__ = ["run_watch_loop", "watch_should_login", "parse_ts", "_LoginWorker"]


def parse_ts(s):
    """把 '2026-09-28 22:37:55' 解析成时间戳；解析不了返回 None。"""
    try:
        return time.mktime(time.strptime(str(s), "%Y-%m-%d %H:%M:%S"))
    except Exception:
        return None
def watch_should_login(ssid, ip, last_ip, last_ok, now=None, min_gap=WATCH_MIN_GAP):
    """该不该因为"IP 变了"而触发一次认证？返回 (是否触发, 原因)。

    抽成纯函数是为了能离线单测（不碰真实网络）。三条同时满足才触发：
      1. 当前 SSID 判定为**校园网**（`campus_ssid_ok`，唯一判据）——
         只在校园网里守；读不到 SSID 一律不触发（未知网络不猜，方案 §7）；
      2. 出口 IP 有值，且和上一次观测到的 IP **不同**
         （换 AP / 重连 / 从热点切进校园网都算）；
      3. 距离上一次成功（state.json 的 last_ok）超过 min_gap 秒，
         避免刚认证完又被同一次切换触发一遍。
    首次观测只做基准、不触发（那时还没有"上一个 IP"可比）。
    """
    if not ip or not ssid:
        return False, "还没拿到 SSID 或 IP"
    if not campus_ssid_ok(ssid):
        return False, "不是校园网（%s）" % ssid
    if last_ip is None:
        return False, "首次观测，先记基准不触发"
    if ip == last_ip:
        return False, "IP 没变（%s）" % ip
    ts = parse_ts(last_ok)
    if ts is not None and now is not None and (now - ts) < min_gap:
        return False, "距上次成功仅 %d 秒（需 ≥ %d 秒）" % (now - ts, min_gap)
    return True, "IP %s → %s（SSID %s）" % (last_ip, ip, ssid)
def _log_phase(prev, phase, detail=""):
    """阶段变化时留一条日志，返回新阶段（调用处写 `phase = _log_phase(phase, …)`）。

    只在**变化**时写：默认 5 秒一轮，每轮都打会把真正的证据淹掉（方案 §29 要的是
    "日志能说清此刻在哪一步"，不是刷屏）。
    """
    if phase == prev:
        return prev
    log("[守望] 阶段 %s → %s%s" % (prev or "-", phase,
                                  ("：" + detail) if detail else ""))
    return phase
def _watch_phase(ssid, why, last_result):
    """"本轮没触发"时守望处在哪个阶段（方案 §29）。

    只映射守望真能判定的东西：SSID / 退避 / 上一次认证结果。
    """
    if not ssid:
        return PHASE_NETWORK_UNKNOWN
    if not campus_ssid_ok(ssid):
        return PHASE_NOT_CAMPUS
    if "退避" in why:
        return PHASE_WAITING_BACKOFF
    if last_result in (RESULT_ONLINE, RESULT_LOGIN_OK):
        return PHASE_ONLINE
    return PHASE_OFFLINE
def _watch_settle_ip(ip_before, ip_after, ip_now, last_ip):
    """认证结束后，守望的 IP 基准怎么走（方案 §31 / W11）。

    只有"结束时身份没变"才把基准推进到当前 IP；认证期间变了就**保留触发时的基准**，
    让下一轮立刻重新判断 —— 否则"认证期间换的网"会被吃掉，该重新提交时不提交。
    `ip_before` 为空 = 启动那次认证（没有触发基准）→ 退回当前基准。
    """
    base = ip_before or last_ip
    ip_after = ip_after or ip_now
    if base and ip_after and ip_after != base:
        log("[守望] 认证期间 IP 变了（%s → %s），保留基准、下一轮重新判断"
            % (base, ip_after))
        return base
    return ip_after or base
_PHASE_BY_RESULT = {
    RESULT_LOGIN_OK: PHASE_SUCCESS,
    RESULT_ONLINE: PHASE_ONLINE,
    RESULT_UNCONFIRMED: PHASE_UNCONFIRMED,
    RESULT_FAILED: PHASE_FAILED,
    RESULT_TAKEOVER_NEED: PHASE_FAILED,     # 等用户确认接管：守望这边算"没成"
}
def _login_worker_thread(target):
    """起一个认证 worker 线程（方案 §30）。

    单独抽成函数是给离线单测留一条**同步替代**的缝：worker 与主循环谁先跑是随机的，
    测试里换成"直接调用"才有确定性顺序（否则 W4/W6/W11 的采样会变成抽奖）。
    异步行为由 W18 专门验证（它把这条缝换回真线程）。
    """
    th = threading.Thread(target=target, name="watch-login", daemon=True)
    th.start()
    return th
class _LoginWorker(object):
    """把一次认证编排放到后台跑，守望继续每 5 秒巡检（方案 §30）。

    为什么必须非阻塞：一次认证最坏几十秒（复查预算 + 取码 + 重试），同步执行时守望
    整段停摆 —— 而"换 AP / 漫游"恰恰爱发生在这段时间，于是漏判（方案 §1 第 9 条）。
    重复提交由两层挡：跨进程 `LOGIN_MUTEX`，进程内这里的 `running`。

    Phase 1：执行体从 `cli.main.main([])` 换成 `login_manager.ensure_login()` ——
    两者对 worker 而言等价（ensure_login 自带 sweep/建库自举，见其 docstring），
    但不再穿透到 CLI 入口层。
    """

    def __init__(self):
        self._thread = None
        self.running = False         # 认证进行中
        self.done = False            # 跑完了、结果还没被主循环取走
        self.reason = ""
        # ⚠ `started_at` 是**墙钟**，它经 `_drain_worker` 写进 state 的
        # `last_trigger`，而契约要求那是 Unix 秒（`ui/contract.py`）。**绝不能**
        # 把它换成 monotonic —— 会写出 1970 级别的时间戳，界面「上次触发时间」直接错。
        self.started_at = 0.0
        # 下面两个是**单调钟**，**只能用来做差算耗时**（2026-10-03 F7 新增，
        # 全仓首例）。为什么不用墙钟算耗时：取结果的时机是每 5 秒轮询的顶部，
        # 墙钟相减会被量化到 5 秒的倍数（历史上 13 条「用时」只有 5 和 20 两个值）。
        self.started_mono = 0.0
        self.finished_mono = 0.0
        self.ip_at_trigger = None    # 触发那次的 IP（§31 的"基准"）
        self.ip_after = None         # 认证结束时的 IP
        self.rc = None

    def start(self, reason, ip_at_trigger=None):
        self.reason = reason
        self.ip_at_trigger = ip_at_trigger
        self.started_at = time.time()
        self.started_mono = time.monotonic()
        # ⚠ 下面这行清零是**防御性**的，当前**没有黑盒测试能观测到它**
        # （`_run` 的 finally 必然在 `take()` 之前把 `finished_mono` 重写一遍，
        #   所以"不清零"在现有流程里读不出来）。它防的是将来重构后
        #   `take()` 读到上一轮终点算出负值耗时 —— 与 F1 的教训同源：
        #   `start()` 本来就会把上一次结果**静默抹掉**（下面 `self.rc = None`）。
        #   变异验证时删掉它不会转红，这是**已知且接受**的。
        self.finished_mono = 0.0
        self.rc = None
        self.ip_after = None
        self.done = False
        self.running = True
        self._thread = _login_worker_thread(self._run)

    def _run(self):
        # 2026-10-02 Phase 1：认证编排已提炼到 application 层（login_manager），
        # 这里直呼 ensure_login() —— 原 watch.py:180 的
        # `from cli.main import main`（service→cli 倒挂的延迟导入）退役。
        try:
            self.rc = ensure_login()
        except Exception as e:  # noqa: BLE001 —— 常驻进程不能因为一次认证异常退出
            log("[守望] 认证 worker 异常（忽略继续）：%s" % e)
            self.rc = RC_FAILED
        finally:
            try:
                self.ip_after = local_ip()
            finally:
                # ⚠⚠ **顺序是承重的**：`finished_mono` 必须写在 `running = False`
                # / `done = True` **之前**。跨线程可见性靠的是"主循环读到
                # `done == True` 才往下读 `finished_mono`"这个 happens-before
                # 关系（GIL 保证单个属性赋值原子）；写在 `done` 之后，主循环可能
                # 拿到上一轮的旧终点。`unit_core`/`watch_unit` 的 W22.5 用
                # ast 比行号把这条钉住。
                self.finished_mono = time.monotonic()
                self.running = False
                self.done = True

    def take(self):
        """取走一次"刚结束"的结果：`(rc, 触发时IP, 结束时IP, 开始墙钟, 真实耗时秒)`；
        没结束返回 None。"""
        if not self.done:
            return None
        self.done = False
        spent = (self.finished_mono - self.started_mono
                 if self.started_mono and self.finished_mono else 0.0)
        return (self.rc, self.ip_at_trigger, self.ip_after, self.started_at, spent)

    def join(self, timeout=None):
        """等 worker 收尾；返回是否已结束（daemon 线程，等不到也能随本进程退出）。"""
        th = self._thread
        if th is not None:
            try:
                th.join(timeout)
            except Exception as e:  # noqa: BLE001
                log("[守望] 等待认证 worker 时异常：%s" % e)


def _fmt_elapsed(seconds):
    """把一次认证的真实耗时格式化成「x.x 秒（yyyy 毫秒）」。

    **未知就说未知**：假 worker / 异常路径拿不到测量值时输出「耗时未知」，
    而不是伪装成 0 秒 —— 0 会被误读成"一瞬间就完成了"。

    抽成模块级函数是为了让单测能**直接断言真实产出**（F6 的教训：拿测试自己手写的
    字面量去测，等于什么都没测）。
    """
    try:
        s = float(seconds)
    except (TypeError, ValueError):
        s = 0.0
    if s <= 0:
        return "耗时未知"
    return "%.1f 秒（%d 毫秒）" % (s, int(round(s * 1000)))


def _backoff_reason(last_result, left):
    """本轮被退避闸门挡住时，**为什么**（人可读的一句话）。

    2026-10-03 F6 抽成模块级函数：原先这段文案内联在循环里，导致"文案对不对"
    只能靠手写两个字面量去测（那种断言是**恒真**的 —— 它测的是测试自己写的字符串，
    不是生产代码真正产出的）。抽出来之后 `unit_core` 的 B6.35/B6.36 直接断言
    本函数的**真实输出**。

    ## ⚠ 两种文案都必须含"退避"二字

    `_watch_phase`（本文件下方）靠 `if "退避" in why` 映射到
    `PHASE_WAITING_BACKOFF`。去掉这两个字，阶段会**静默**退化成 `PHASE_OFFLINE` ——
    用户界面上看不出"在等退避"。`unit_core` B6.36 钉住这一条。

    区分的判据是 `last_result`：state 里 `next_attempt_at` 只有一个值、区分不出来源，
    而 `last_result` 与它是**同一次 `finish()` 一起写的**（`unit_core` B6.38 钉住
    这个前提：全仓所有 `next_attempt_at` 赋值点都在 `database/store.py`）。
    """
    if last_result == RESULT_TAKEOVER_NEED:
        return ("接管退避中（takeover backoff，还剩 %d 秒）—— "
                "等你在门户点确认；换了网络会立即重试" % left)
    return "失败退避中（还剩 %d 秒）" % left


def _drain_worker(worker, ip, state, last_ip, phase):
    """取走一次认证的结果并处理。返回 `(新基准IP, 新阶段, 是否真的收到了结果)`。

    收三件事（与 2026-10-02 之前的内联版本**逐字一致**）：
      ① 留一条"认证结束"日志 —— 用户唯一的现场证据
      ② `_watch_health(last_trigger=…)` —— 状态里的"上次触发时间"
      ③ **按 §31 推进 IP 基准**（认证期间换过网就保留触发时的基准）

    ## 为什么抽成模块级函数

    审计 F1 的竞态窗口在"一轮之内"，用真实循环复现要靠时序抽奖；抽出来才能被
    离线单测**直接调用**验证。

    ## ⚠ 2026-10-03 审计 F1：同一轮里可能要收**两次**

    轮首那一次是正常路径。但 worker 可能在轮内（SSID 刷新 / 五项体检那段可达数秒）
    才结束 —— 此时若直接 `worker.start()`，`_LoginWorker.start()` 里的
    `self.done = False` / `self.rc = None` 会把上一次结果**静默抹掉**：
    ① 丢了、③ 不执行 ⇒ IP 基准不推进 ⇒ 下一轮仍判"IP 变了" ⇒ **重复触发认证**。
    所以起新 worker 之前必须再收一次；第三项返回值就是让调用方知道收没收到。
    """
    taken = worker.take()
    if not taken:
        return last_ip, phase, False
    rc_done, ip_before, ip_after, t0, spent = taken
    log("[守望] 认证结束：返回码 %s，用时 %s（%s）"
        % (rc_done, _fmt_elapsed(spent), worker.reason))
    # ⚠ `last_trigger` 仍用**墙钟** `t0`（契约：Unix 秒），不要改成 monotonic
    update_state(lambda s: _watch_health(s, last_trigger=int(t0)))
    settled = _watch_settle_ip(ip_before, ip_after, ip, last_ip)
    res_now = (state or {}).get("last_result")
    new_phase = _log_phase(phase, _PHASE_BY_RESULT.get(res_now, phase),
                           "认证结果 %s" % (res_now or "?"))
    return settled, new_phase, True
def run_watch_loop(interval, iterations=None, stop_event=None, health_interval=None):
    """守望主循环的**业务序列**（由 watch.py::do_watch 在单实例/pid 抢占之后调用）。

    逐字保持原 do_watch 循环体的行为（2026-10-02 Phase 1 只搬不改）：
    每轮 = 收 worker 结果 → 定基准 → 按需刷新 SSID → 判定要不要认证
    （IP 变化 / 五项体检疑似认证失效）→ 后台调度 → 写 watch 健康心跳。
    计时/停止/迭代数仍由本函数处理；pid 与互斥体不归这里管。
    """
    watch_started = int(time.time())
    worker = _LoginWorker()
    if stop_event is not None and stop_event.is_set():
        # 服务模式下 SCM 可能"刚启动就要求停止"（装完立刻被停、或上次关机没停干净）。
        # 这时不该再发起认证；下面的 finally 照常执行，watch.pid 一样会被清掉。
        log("[守望] 启动即收到停止信号，本轮不提交认证。")
    else:
        log("[守望] 启动：先做一次常规检查/认证（后台跑，不阻塞巡检），之后每 %d 秒"
            "盯一次「IP 变化」（只认 %s… 开头的 SSID）" % (interval, WATCH_SSID_PREFIX))
        worker.start("启动常规检查")
    last_ip = None                     # 基准交给第一轮观测建立（首轮只记基准、不触发）
    log("[守望] 基准：由第一轮观测建立（启动认证在后台跑）")

    n = 0
    ssid = None
    ssid_age = 10 ** 9                 # 让第一轮就查一次
    next_health_at = 0.0               # 网络健康诊断的墙钟下限（首次不拦，随轮次触发）
    hb_at = 0.0                        # 上次写心跳的墙钟（0 = 还没写过，第一轮必写）
    phase = PHASE_STARTING
    try:
        while iterations is None or n < iterations:
            if iterations is None or n < iterations - 1:
                if stop_event is not None:
                    # 可中断等待（服务化）：收到 STOP 立刻返回，不必等满一个 interval。
                    if stop_event.wait(interval):
                        log("[守望] 收到停止信号，结束守望。")
                        break
                else:
                    time.sleep(interval)   # 原路径：行为与重构前逐字一致
            n += 1
            try:
                ip = local_ip()        # 纯 socket，实测 ~0 ms，可以每轮都查
                st_now = load_state()  # ~0.02 ms
                st_now = st_now if isinstance(st_now, dict) else {}

                # ① 上一轮认证结束了 → 收结果 + 按 §31 决定基准（方案 §30/§31）
                last_ip, phase, _got = _drain_worker(worker, ip, st_now, last_ip, phase)

                # ② SSID 走 netsh 子进程（~131 ms），按需刷新：
                #   ① 还没有（第一轮）② 过了 WATCH_SSID_REFRESH 轮 ③ IP 变了（判定要最新值）
                if ssid is None or ssid_age >= WATCH_SSID_REFRESH \
                        or (last_ip is not None and ip != last_ip):
                    ssid = current_ssid()
                    ssid_age = 0
                else:
                    ssid_age += 1
                last_ok = st_now.get("last_ok")
                next_at = int(st_now.get("next_attempt_at") or 0)
                now_ts = time.time()
                fire, why = watch_should_login(ssid, ip, last_ip, last_ok, now=now_ts)
                # 失败退避（方案 §4）——"不重复提交"的硬闸门。
                # 以前只看 last_ok 冷却，而失败分支**不更新 last_ok**，
                # 于是"一直离线 + 密码错"会每 60 秒重发一次认证（用户还看不到）。
                if fire and next_at and now_ts < next_at:
                    left = int(next_at - now_ts)
                    why_back = _backoff_reason(st_now.get("last_result"), left)
                    fire, why = False, why_back
                    # 每 WATCH_OFFLINE_EVERY 轮（默认 60 秒）留一条，别每 5 秒刷屏；
                    # 这条是"为什么没认证"的现场证据（方案 §29 的可观测性要求）
                    if n % WATCH_OFFLINE_EVERY == 0:
                        log("[守望] %s，本轮不提交" % why_back)
                if (not fire) and ssid and n % WATCH_OFFLINE_EVERY == 0 \
                        and campus_ssid_ok(ssid) and now_ts >= next_health_at \
                        and (not next_at or now_ts >= next_at):
                    # ---- 网络健康诊断（WiFi 状态 / SSID / IP / DNS / HTTPS 五项）----
                    # 为什么需要它：BRAS 会话过期时 IP 常常**保持不变**，只看"IP 变
                    # 没变"必然漏掉。这里**替换**掉原来的"探一次 check_online" ——
                    # 同一时间窗口（默认 60 秒）内**请求频率没有增加**（旧的一行也是
                    # 每 60 秒探一次外网），但一次体检能拿到 5 个信号；而且 WiFi 没
                    # 连上 / 没拿到 IP 时**一个网络包都不发**。
                    # `next_health_at` 是**墙钟下限**：`--interval` 调小时轮次门槛会
                    # 退化成十几秒一次，加上它才能保证真实周期不短于 health_interval。
                    next_health_at = now_ts + health_interval
                    src = (load_conf() or {}).get("source_ip") or None
                    health = diagnose(ssid_hint=ssid, ip_hint=ip, source_ip=src)
                    if health.ssid and health.ssid != ssid:
                        ssid, ssid_age = health.ssid, 0     # 复用这次 netsh 的结果
                    if health.should_authenticate:
                        # 用户给的规则：WiFi 正常 + IP 存在 + 公网不可访问 →
                        # 疑似认证失效 → 走**原有**的触发路径（认证流程没动）
                        ts = parse_ts(last_ok)
                        if ts is None or (now_ts - ts) >= WATCH_MIN_GAP:
                            fire, why = True, ("WiFi/IP 正常但公网不可达"
                                               "（%s）——疑似认证失效" % health.signals())
                        else:
                            log("[守望] 疑似认证失效，但距上次成功仅 %d 秒"
                                "（需 ≥ %d 秒）——本轮先不提交"
                                % (int(now_ts - ts), WATCH_MIN_GAP))
                    elif health.verdict != HEALTH_ONLINE:
                        # WiFi 断开 / 没拿到 IP 这类"认证也没用"的情形：留一条现场
                        # 证据（60 秒才一次，不会刷屏）但不触发，省一次白提交。
                        # 公网可达时**不写日志** —— 与"在线时不刷日志"的既有取向一致。
                        log("[守望] 网络体检未通过，本轮不认证：%s（%s）"
                            % (health.detail, health.signals()))
                if worker.running:
                    # ③ 认证还在后台跑：这一轮只巡检、**不提交、也不动基准** ——
                    #    动基准就会把"认证期间换的网"吃掉（§31），那正是非阻塞的意义。
                    phase = _log_phase(phase, PHASE_AUTHENTICATING,
                                       "已认证 %d 秒（%s）"
                                       % (int(now_ts - worker.started_at), worker.reason))
                elif fire:
                    # ⚠ 2026-10-03 审计 F1：起新 worker 之前**再收一次结果**。
                    #   worker 可能在本轮中途（SSID 刷新 / 五项体检，可达数秒）才结束，
                    #   此刻 `worker.running` 已是 False 而 `done` 还没被取走；
                    #   直接 `start()` 会把那个结果静默抹掉（rc 丢 + §31 基准不推进
                    #   → 下一轮仍判"IP 变了" → 重复触发认证）。
                    #   `state` 重读一次：轮首那份 `st_now` 是 worker 结束**之前**读的。
                    last_ip, phase, _got2 = _drain_worker(
                        worker, ip, load_state() or {}, last_ip, phase)
                    log("[守望] %s → 开始自动认证（后台）" % why)
                    worker.start(why, ip_at_trigger=ip)
                    phase = _log_phase(phase, PHASE_AUTHENTICATING, why)
                    # 基准**不在这里动**：等 worker 收尾时由 _watch_settle_ip 按 §31 决定
                else:
                    if n % 720 == 0:             # 默认约每小时留一条心跳
                        log("[守望] 心跳：%s" % why)
                    last_ip = ip
                    phase = _log_phase(
                        phase, _watch_phase(ssid, why, st_now.get("last_result")), why)
                # 守望健康信息（方案 §17/§29）：界面 / 自检据此显示"守望在不在跑、在哪一步"
                # ⚠ 2026-10-03 改成**按墙钟**（原为 `n % WATCH_HEALTH_EVERY == 0` 的轮数口径）：
                #   按轮数时，每轮的巡检耗时（netsh 等）会把真实间隔拖到 31 秒，而
                #   `service/watch.py` 的卡死阈值是 30 秒 → **余量为负、会间歇误报卡死**
                #   （实测：心跳年龄峰值 29.6 s、间隔 [31, 30]）。墙钟口径与轮造价解耦，
                #   而且 `--interval` 调大时心跳也不会跟着变成几分钟一次。
                now_hb = time.time()
                if hb_at == 0.0 or (now_hb - hb_at) >= WATCH_HEARTBEAT_INTERVAL:
                    hb_at = now_hb
                    update_state(lambda s: _watch_health(
                        s, pid=os.getpid(), started_at=watch_started,
                        last_tick=int(now_hb), interval=interval, running=True,
                        phase=phase, authenticating=bool(worker.running)))
            except Exception as e:  # noqa: BLE001
                log("[守望] 巡检异常（忽略继续）：%s" % e)
    except KeyboardInterrupt:
        log("[守望] 收到中断，退出。")
    finally:
        # 认证 worker 收尾（方案 §30）：常驻进程退出前给它一点时间，
        # 别把正在提交的认证砍在半路（门户那边可能已经收下了）。
        if worker.running:
            log("[守望] 等待正在进行的认证收尾（最多 %d 秒）…" % WATCH_JOIN_TIMEOUT)
            if not worker.join(WATCH_JOIN_TIMEOUT):
                log("[守望] 认证 worker 仍未结束：daemon 线程，随本进程一起退出")
    return RC_OK
