"""database/store.py

数据持久层：JSON 状态/配置的原子读写、跨进程锁、残留临时文件清理。

由 src/autologin.py 机械搬移而来（2026-10-01 分层重构），
**函数体未做任何改写**；跨模块依赖由工具按 AST 引用自动生成。
"""

import json
import os
import re
import time

from core.constants import BACKOFF_STEPS, BASE_DIR, RC_FAILED, RESULT_ALWAYS_RECORD, RESULT_FAILED, RESULT_LOGIN_OK, RESULT_ONLINE, RESULT_TAKEOVER_NEED, RESULT_TO_RC, RESULT_UNCONFIRMED, SCHEMA_VERSION, STATE_LOCK_TIMEOUT, STATE_MUTEX, STATE_PATH
from core.logio import log
from core.mask import mask_account
from core.atomic import write_json_atomic
from core.proc import _pid_alive
from database import sqlite_store          # 2026-10-01：状态存储升级为 SQLite
# 2026-10-03 F5：摘要算法在 `database/digest.py`（同包，无反向依赖）——
# 写路径要算一次"两侧是否真的一致"，而它原先在 repository（网关层）里，那是下游。
from database.digest import canonical_digest, drift_consistent
from network.iface import _ssid_for_record, local_ip


#: 事件流水里被视为"账号"的字段名 —— 入盘前一律走 `mask_account()`（P0-2）。
_ACCOUNT_KEYS = ("account", "username", "user")


def _load_json(path, tries=5):
    """读 JSON；内容坏了就返回 {}，**瞬时占用则小步重试**。

    Windows 上另一个写者刚 os.replace、或杀软/索引器正扫这个文件时，
    `open()` 会瞬间抛 PermissionError。以前一次失败就当"没有状态"，
    结果 last_ok 丢失 → 守望的冷却判断失效（容易连环提交）。
    """
    for i in range(tries):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            # Windows 的 os.replace 是"删除 + 改名"，读端可能撞上一瞬"文件不存在"；
            # 首次运行时文件本来就不存在。两种都按"再试两次"处理，禁止无限等待：
            # 以前首轮就直接 return {}，于是"瞬时不存在"这条主路径根本没重试过（方案 §19）。
            if i >= min(tries, 3) - 1:
                return {}
            time.sleep(0.02)
            continue
        except json.JSONDecodeError:
            return {}                       # 内容坏了，重试也没用
        except OSError:
            if i == tries - 1:
                return {}
            time.sleep(0.02 * (i + 1))
    return {}
def _read_state_json():
    """读 state.json 并**区分三种状态**：ok / missing / corrupt。

    为什么必须区分（2026-10-01 实测教训）：`load_state()` 原本只看到"结果是不是空 dict"，
    于是把"文件里就是 `{}`"和"文件不在/读坏了"混为一谈 —— 兜底逻辑一旦启动，
    就会把 SQLite 里的**旧**状态端出来。验收用例 `_reset_state()` 正是
    `save_state({})`（有意清空），紧随其后的用例就会读到上一条用例遗留的
    `next_attempt_at` → 被退避闸门挡掉（B6.24 实测由成功变成 rc=4）。
    """
    if not os.path.isfile(STATE_PATH):
        return {}, "missing"
    try:
        with open(STATE_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return {}, "missing"
    except (json.JSONDecodeError, OSError):
        return {}, "corrupt"
    return (data if isinstance(data, dict) else {}), "ok"


def load_state():
    """读状态；**state.json 优先（兼容读取语义一字未改），缺失/损坏时才用 SQLite 兜底**。

    ⚠ 为什么不是"DB 优先"（2026-10-01 实测后的决定）：
      · 全仓有 20+ 处（验收用例、自检、运维手工修）**直接播种/清空 state.json**；
        DB 优先会让库里的旧值盖过刚写进去的 JSON → 状态在用例之间串味
        （实测 unit_core 的 B6.24 因此拿到 rc=4 而不是成功）。
      · 需求里的"保留 JSON 兼容读取"也正是要保证这条路径不变。
      SQLite 承担的是**全量事件台账 + 状态副本 + 恢复源**，不是读入口。
    """
    data, status = _read_state_json()
    if status == "ok":
        return data                      # 文件有效就完全信任它（哪怕是 {}）
    db = sqlite_store.load_state_db()    # 只有"文件不在"或"文件坏了"才动库
    if isinstance(db, dict) and db:
        return db
    return data


def _atomic_write_json(path, obj, **dump_kw):
    """原子写 JSON。**实现已下沉到 `core/atomic.py`（2026-10-03 F8）**，这里只做转发。

    为什么下沉：`api/server.py` 要写"端口发现文件"，而 `api/` **不能** import
    `database/`（`static_audit.py::api_no_low_level_import` 的黑名单含 `database`，
    `api_unit.py` 里还有同一判据的独立副本）。于是原子写需要一份下层实现，
    而 `core/` 层做文件 IO 早有先例（`core/logio.py`）。

    ⚠ 语义与下沉前**逐字一致**（失败抛、成功清临时名、独占 `<目标>.<pid>.<tid>.tmp`）。
    本函数**必须保留**同名同签名：`repository` 在再导出它、`__all__` 里有它、
    `check_dead_code` 也要能看到一个真实函数。
    """
    return write_json_atomic(path, obj, **dump_kw)
def _drift_of(json_state, db_state):
    """`(是否一致, json摘要, db摘要, 只在 JSON 侧的键)` —— **纯函数**，不读不写。

    两侧任一拿不到就返回 `(None, "", "", [])`：诊断辅助，**"看不出来"必须比
    "看起来不一致"更轻**，否则一次读失败会被当成漂移、刷出假警报。
    """
    if not isinstance(json_state, dict) or not isinstance(db_state, dict):
        return (None, "", "", [])
    dj = canonical_digest(json_state)
    dd = canonical_digest(db_state)
    # ⚠ 一致性用 （标量键相等 + history 子集），**不是**摘要相等：
    #   DB 是全量台账、JSON 是 20 条滚动窗口，两者本就是不同的窗口（F12）。
    #   两个摘要字段仍然返回 —— 它们不同**不是缺陷**，只是诊断信息。
    return (drift_consistent(json_state, db_state), dj, dd,
            sorted(k for k in set(json_state) - set(db_state)))


def _current_drift():
    """读两侧算一次漂移（只读、不写、**不抛**）。给 `finish()` 记 history extra 用。

    ⚠ 语义是"**此刻盘上**的状态是否一致"，也就是**上一笔写完之后**的漂移 ——
    调用点在 `record_event` 之前，而 `record_event` 之后才 `save_state`。
    """
    try:
        st_json = _read_state_json()[0]
        return _drift_of(st_json, sqlite_store.load_state_db())
    except Exception:                                   # noqa: BLE001 —— 诊断不许打断认证
        return (None, "", "", [])


def _log_write_drift(st):
    """刚写完两落点，核对一次；不一致就留一行现场证据。**绝不抛**。

    ⚠ 整段必须包 try：`update_state()` 靠 `save_state()` 抛 `OSError` 来做退避
    重试（见本文件 `except OSError` 那段），这里抛出去会被误判成"写盘失败"，
    让一次本来成功的状态更新被白白重试三次。

    ⚠ 2026-10-03 降为 **debug 级**：实测发现 `events` 表有重复事件且 `id` 不同序
    （审计 F12，未修）⇒ `drift_status()` 结构性恒为 `consistent=False` ⇒ 这行日志
    会在**每一次写状态时都打**，把真证据淹掉（实测 15:59 那两分钟就打了好几条）。
    在 F12 修好之前，它只在 `log.level=debug` 时可见 —— **一个恒为真的诊断不该
    比它诊断的东西更吵**。
    """
    try:
        ok, dj, dd, only_json = _drift_of(st, sqlite_store.load_state_db())
        if ok is False:
            log("[状态] 双写漂移：state.json=%s / campus.db=%s（只在 JSON 侧的键：%s）"
                % (dj or "读不到", dd or "读不到", "、".join(only_json) or "无"),
                echo=False, level="debug")
    except Exception:                                   # noqa: BLE001
        pass


def save_state(st):
    """写状态：**SQLite 落库 + state.json 镜像**（2026-10-01 存储升级）。

    - `data/campus.db` 是权威存储：标量进 `state` 表，`history` 追加进 `events` 表
      （全量台账，不再像 JSON 那样只留 20 条）。
    - `state.json` 继续原子写一份**镜像** —— 这是"保留 JSON 兼容读取"的落点：
      自检、验收 harness 的 `read_state()`、以及任何直接看这个文件的工具行为不变。
    - **DB 写失败绝不影响 JSON**：SQLite 只是增强，不是单点；它坏了顶多"查不到历史"，
      不能让校园网登不上。所以这里不检查返回值、也不把异常抛出去。

    2026-10-03 F5 追加（**三条自律**，都写在这里以免被后人"顺手优化掉"）：
      ① 写完调 `_log_write_drift()` 留现场证据，但它**绝不抛**、**绝不改返回值**
         —— 上面的契约（DB 失败不影响 JSON）比诊断重要；
      ② **不新增任何顶层状态键**。`sqlite_store._STATE_KEYS` 是白名单，
         新顶层键只进 JSON 不进 DB ⇒ 摘要永久不一致 ⇒ 制造"永远在漂"的噪声。
         诊断证据要挂就挂 `history` 条目的 `extra`（`_canonical` 只比 `(t, r)`
         ⇒ 对摘要零影响）；
      ③ 不改 `state.json` 的**权威读取源**地位（读路径仍先 JSON、坏了才用 DB 兜底）。
    """
    sqlite_store.save_state_db(st)
    _atomic_write_json(STATE_PATH, st)
    _log_write_drift(st)
STALE_TMP_AGE = 300                                        # 秒
TMP_NAME_RE = re.compile(r"^.+\.(\d+)\.\d+\.tmp$")         # <目标>.<pid>.<tid>.tmp
def sweep_stale_tmp(base_dir=None, max_age=STALE_TMP_AGE):
    """清掉数据目录里**残留**的原子写临时文件；返回被删的文件名列表。

    为什么会有残留：`_atomic_write_json` 走「独占临时名 + `os.replace`」，
    正常路径由 `finally` 负责把临时文件删掉。但如果**进程在 replace 之前被杀**
    （崩溃 / 任务管理器强杀 / 断电），`finally` 根本没机会执行，临时文件就留在原地。

    2026-10-01 实测抓到过一个：守望进程 18:42:51 写 state 写到一半被杀，
    留下 `data/state.json.10528.34904.tmp`（2388 字节），而 pid 10528 那时已不存在。
    留着它既污染数据目录，也容易被当成"另一个状态文件"看错。

    判定条件（**两个都满足才删**，宁可漏删也不误删）：
      ① 文件名里带的 pid **已经不存在**（`_pid_alive`）；
      ② mtime 比 `max_age` 秒更早。
    只看 mtime 不看 pid：跨进程 PID 复用时有极小概率误删活文件；
    只看 pid 不看 mtime：会撞上"进程刚起来、临时文件刚建好还没写完"的窗口。
    """
    d = base_dir or BASE_DIR
    removed = []
    try:
        names = os.listdir(d)
    except OSError:
        return removed
    now = time.time()
    for n in names:
        m = TMP_NAME_RE.match(n)
        if not m:
            continue
        p = os.path.join(d, n)
        try:
            st = os.stat(p)
        except OSError:
            continue
        if now - st.st_mtime < max_age:      # 还可能正在被写
            continue
        if _pid_alive(int(m.group(1))):      # 写者还活着 → 不是残留
            continue
        try:
            os.remove(p)
            removed.append(n)
        except OSError:
            pass
    if removed:
        log("清理残留临时文件 %d 个：%s" % (len(removed), ", ".join(removed)))
    return removed
def record_event(st, result, **extra):
    """在 state.json 里留一条事件流水，用来事后判断"是脚本干的还是网络自己放行的"。

    去重规则（2026-10-01 起）：结果与上一条相同就只留一条；但 `login-ok` /
    `failed` / `takeover-need` **每次都记** —— 它们代表"确实发生了动作"，
    重复出现本身就是信息（例如被退避挡住之前连续失败过几次）。
    history 形如 [{"t": "...", "r": "online"}, {"t": "...", "r": "login-ok", ...}]，
    只保留最近 20 条。
    """
    hist = st.get("history")
    if not isinstance(hist, list):
        hist = []
    last = hist[-1] if hist else {}
    if last.get("r") != result or result in RESULT_ALWAYS_RECORD:
        entry = {"t": time.strftime("%Y-%m-%d %H:%M:%S"), "r": result}
        entry.update(extra)
        # 脱敏（P0-2）：`extra` 里的账号类字段一律掩码后再入流水。
        # 这条流水会**同时**落到 state.json 与 campus.db 的 events 表，所以脱敏放在
        # 这里等于两个落点一起覆盖。当前调用方并没有往里塞账号（只有 reason /
        # next_attempt_at / was / now 这类），这一层是**防未来新增**的守卫。
        for _k in _ACCOUNT_KEYS:
            if _k in entry:
                entry[_k] = mask_account(entry[_k])
        hist.append(entry)
        del hist[:-20]
        st["history"] = hist
# 2026-10-02 阶段 1：退避曲线 `next_backoff` 已搬去 `domain/backoff.py`
# （它是纯函数，却和 SQLite 写盘住同一个模块；搬走后本模块只剩"怎么落盘"）。
# 保留再导出：`autologin` 门面与 watch_unit 都按 `A.next_backoff` 用，
# 而验收 harness 的 `A.next_backoff = <桩>` 广播也要求这个名字在本模块里。
# 2026-10-03 F6：接管退避的两个纯函数也从这里进（同样为了让 `A.<名>=桩` 能打到）。
from domain.backoff import (identity_changed, next_backoff,       # noqa: E402,F401
                            takeover_backoff_seconds)
# 2026-10-06 Phase 3-B MI-4A：`_NamedMutex` 的**定义**已搬去 `core/atomic.py`
# （全仓唯一实现 —— 配置写入口 `database/config.py::save_conf` 也要用它）。
# 这里保留**同名再导出**：`autologin` 门面（`A._NamedMutex`）、`database/repository.py`
# 以及 `application/login_manager.py`（登录锁）都按这个名字取它，
# `tools/` 与性能基准还有 `L._NamedMutex = <桩>` 那样的打桩注入 ——
# 改名或删除会静默打断那些路径（它们是按名字在模块字典里找的）。
from core.atomic import _NamedMutex                      # noqa: E402,F401
def update_state(mutator, retries=3, timeout=STATE_LOCK_TIMEOUT):
    """**唯一的状态写入口**：加锁 → 重读 → 改 → 原子写。

    为什么要有它（方案 §5）：守望进程、界面进程、CLI 各自 `load_state() → 改 →
    save_state()` 会互相覆盖 —— 原子写只保证"读不到半截 JSON"，不保证不丢更新
    （甲读到旧副本 → 乙写入 login_count+1 → 甲回写自己那份 → 乙的更新没了）。
    `last_ok` 被吞掉尤其坏：守望的冷却判断会跟着失真。

    `mutator(state)` 只负责改字段，不要自己写盘。返回写盘后的 state；
    拿不到锁或写失败返回 None（调用方继续跑，不要因此崩）。
    """
    tries = max(int(retries), 1)
    for attempt in range(tries):
        lock = _NamedMutex(STATE_MUTEX, timeout)
        with lock:
            if not lock.acquired and not lock.degraded:
                if attempt < tries - 1:
                    time.sleep(0.05 * (attempt + 1))
                    continue
                log("状态更新没抢到锁（%s，%d 次），本次不写 state.json"
                    % (STATE_MUTEX, tries))
                return None
            st = load_state()
            st = st if isinstance(st, dict) else {}
            st["schema_version"] = SCHEMA_VERSION
            try:
                mutator(st)
            except Exception as e:      # noqa: BLE001
                log("状态更新回调异常：%s" % e)
                return None
            try:
                save_state(st)
            except OSError as e:
                if attempt < tries - 1:
                    time.sleep(0.05 * (attempt + 1))
                    continue
                log("状态写盘失败：%s" % e)
                return None
            except Exception as e:      # noqa: BLE001
                log("状态写盘异常：%s" % e)
                return None
            return st
    return None
def _watch_health(state, **info):
    """把守望健康信息合并进 `state["watch"]`（界面/自检据此显示"守望在不在跑"）。"""
    cur = state.get("watch")
    if not isinstance(cur, dict):
        cur = {}
    cur.update(info)
    state["watch"] = cur
def finish(result, message=None, *, extra=None, ssid=None, ip=None,
           ident=None, params=None):
    """**统一收尾**：落状态（结果/时间/统计/退避/网络快照/流水）+ 返回退出码。

    方案 §5/§23：所有状态字段都从这里写；业务代码里禁止再出现
    `st = load_state(); st[...] = ...; save_state(st)`。

    - `result`：`RESULT_*` 之一（唯一来源见文件头）
    - `message`：写进 `last_error`（成功类结果会清空它）
    - `ssid` / `ident` / `params`：用于 history 的 `ssid` 与 `network` 快照；
      不显式传 `ssid` 时用 `ident` 里的真实 Wi-Fi 名（读不到才回落门户参数值）
    - 退避（方案 §4）：成功 / 已在线 / unconfirmed → 清零；
      `failed` → 按 `next_backoff` 递增；`takeover-need` → 等用户确认；
      **`skipped` 不动退避**（非校园网 / 未知网络 / 已有认证在跑都不是"失败"）
    """
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")
    now = time.time()
    ssid_now = ssid if ssid is not None else _ssid_for_record(ident, params)
    # 没显式给 IP 就顺手取一次（纯 socket，实测 ~0 ms）：`network` 快照宁可完整，
    # 免得事后看到 "ip": "" 以为当时读不到网卡（只有真读不到才会是空）。
    ip_now = ip
    if not ip_now:
        try:
            ip_now = local_ip()
        except Exception:               # noqa: BLE001
            ip_now = ""

    def _mutate(st):
        st["last_result"] = result
        if message:
            st["last_error"] = message
        elif result in (RESULT_ONLINE, RESULT_LOGIN_OK):
            st["last_error"] = ""
        if result not in (RESULT_FAILED, RESULT_TAKEOVER_NEED):
            st["last_ok"] = now_str        # "最后一次运行"（界面「上一轮」用它显示时间）
        if result == RESULT_LOGIN_OK:
            st["last_login_ok"] = now_str
            st["login_count"] = int(st.get("login_count") or 0) + 1
        # 2026-10-03 F6：算接管退避前先**读旧身份**。
        # ⚠ 顺序是承重的 —— 下面 `:451` 才写 `st["network"]`，所以这里读到的
        #   一定是"上一笔"的身份（用例 B6.29 钉住这个先后关系）。
        # ⚠ `ssid_now` / `ip_now` 在闭包外就算好了（`:419` / `:422-427`），
        #   所以这里**零额外 IO**（不额外调 `local_ip()`、不额外 netsh）。
        _prev_net = st.get("network")
        if not isinstance(_prev_net, dict):
            _prev_net = {}
        _prev_ident = (_prev_net.get("ssid") or None, _prev_net.get("ip") or None)
        _cur_ident = (ssid_now or None, ip_now or None)
        if result in (RESULT_ONLINE, RESULT_LOGIN_OK, RESULT_UNCONFIRMED):
            st["fail_streak"] = 0
            st["next_attempt_at"] = 0
        elif result == RESULT_FAILED:
            streak = int(st.get("fail_streak") or 0) + 1
            st["fail_streak"] = streak
            st["next_attempt_at"] = int(now + next_backoff(streak))
        elif result == RESULT_TAKEOVER_NEED:
            streak = int(st.get("fail_streak") or 0) + 1
            st["fail_streak"] = streak
            # 同一身份 → 1800（保守，防持续踢设备/风控）；**换了身份 → 0**（可立即重试）
            st["next_attempt_at"] = int(
                now + takeover_backoff_seconds(_prev_ident, _cur_ident))
        if ssid_now or ip_now:
            st["network"] = {"ssid": ssid_now or "", "ip": ip_now or "",
                             "last_seen_at": int(now)}
        ev = dict(extra or {})
        # 流水里带上"当时连的 Wi-Fi 名"：事后翻 history 才看得出这是在哪个网络下发生的
        if ssid_now and not ev.get("ssid"):
            ev["ssid"] = ssid_now
        # 2026-10-03 F5：把"此刻盘上两侧是否一致"记进这条流水的 extra。
        # ⚠ 为什么放 extra 而不是顶层键：`_canonical` 只把 history 归一化成
        #   `(t, r)` 序列 ⇒ **extra 里多字段对摘要零影响**；而顶层键不进
        #   `_STATE_KEYS` 白名单就会造成永久漂移（见 `save_state` 的自律②）。
        # ⚠ 语义是"**这一笔写入前**"的漂移快照：`record_event` 在 `save_state`
        #   之前，所以这里量到的是**上一笔**写完之后的状态。
        _ok, _dj, _dd, _only = _current_drift()
        if _ok is not None:
            ev["drift"] = ("一致" if _ok else
                           "json=%s / db=%s（只在 JSON 侧：%s）"
                           % (_dj, _dd, "、".join(_only) or "无"))
        record_event(st, result, **ev)

    if update_state(_mutate) is None:
        log("（状态没写成功，但本轮结果：%s）" % result)
    return RESULT_TO_RC.get(result, RC_FAILED)
