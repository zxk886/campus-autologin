# -*- coding: utf-8 -*-
"""SQLite 存储层：`data/campus.db`。

用途
----
把原来纯 JSON 的状态存储升级为 SQLite，同时**不破坏任何既有读取方**：

    events   事件流水（时间 / 网络状态 / SSID / IP / 登录结果 / 原因）
              —— 取代 state.json 里那个**只留最近 20 条**的 history 数组，
                 现在全量留档、可查询。
    config   用户配置（key-value）
    state    标量状态（last_result / login_count / fail_streak / network / watch …）
    meta     库自身信息（schema_version / 迁移来源与时间）

三条硬性设计约束（都来自实际踩过的坑，不是理论洁癖）
--------------------------------------------------
1. **路径必须延迟求值**：验收沙箱靠给 `core.constants.BASE_DIR` 赋值把数据引到沙箱目录。
   如果本模块在 import 时就把 `BASE_DIR` 固化成常量，沙箱用例会写进**生产**目录。
   所以一律走 `db_path()`，在**调用时**读 `constants.BASE_DIR`。
2. **DB 绝不能成为单点**：任何 SQLite 异常都必须降级回 JSON 读取，**绝不能抛到认证流程上**。
   数据库坏了顶多"查不到历史"，不能让校园网登不上。
3. **坏库要自愈**：文件不是合法库 / 被截断 / 版本不认 → 隔离成 `campus.db.corrupt-<时间戳>`
   （留证据、不销毁），然后重建并从 `state.json` 重新迁移。

与 JSON 的关系（"保留 JSON 兼容读取"）
------------------------------------
- `state.json` 仍由 `save_state()` 每次写一份**镜像** → 现有读取方（自检、验收 harness、
  界面契约、`read_state()`）行为完全不变。
- 迁移方向是**单向且幂等**的：JSON → DB。DB 已存在就只补 schema，不覆盖数据。
- 读路径：**DB 优先，DB 不可用则回退 JSON**。
"""

import json
import os
import sqlite3
import time

from core import constants as _C
from core.logio import log
# Phase 3：读 `database.path` 配置。
# ⚠ 刻意**不**用 `from core.settings import database_path` —— 那是 import 期把
#   函数对象绑死在本模块，验收沙箱的 `A.database_path = <桩>` 广播就**打不到这里**
#   （门面只给"模块字典里已有这个名字"的模块赋值，而本模块的键叫 database_path 时
#   绑的是函数、广播的值会覆盖它 —— 但 config.json 那条真实路径反而被绕过）。
#   一律 `from core import settings as _S` + 调用时取属性，与
#   `core.constants` 的延迟求值约定同源。这条坑 Phase 2 在 purge 转发层踩过一次。
from core import settings as _S

__all__ = [
    "DB_NAME", "db_path", "ensure_schema", "load_state_db", "save_state_db",
    "load_config_db", "save_config_db", "migrate_from_json",
    "db_status", "quarantine_db", "SCHEMA_VERSION_DB", "read_events",
    "read_event_page", "count_events",
]

DB_NAME = "campus.db"
SCHEMA_VERSION_DB = 1

# events 表：列名对齐用户需求「时间 / 网络状态 / SSID / IP / 登录结果」
SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS events (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ts            TEXT    NOT NULL,          -- 时间 "YYYY-MM-DD HH:MM:SS"
    network_state TEXT    NOT NULL DEFAULT '',-- 网络状态（校园网判定：on/off/unknown）
    ssid          TEXT    NOT NULL DEFAULT '',
    ip            TEXT    NOT NULL DEFAULT '',
    result        TEXT    NOT NULL,          -- 登录结果（RESULT_* 词表）
    reason        TEXT    NOT NULL DEFAULT '',-- 细分原因（not-campus / no-credential …）
    extra         TEXT    NOT NULL DEFAULT '' -- 其余字段的 JSON（前向兼容）
);
-- 幂等同步用的唯一键：**故意不含 ip / network_state / ssid** ——
-- 它们取自写入当刻的 st["network"]（事件自带 ssid 时也可能与当刻不同），
-- 放进键里就等于"每换一次网络，同一条事件就多插一行"：
--   实测 `2026-09-28 09:45:58 online` 曾有 3 行（三个不同 SSID）
--   ⇒ 旧事件被重复插到高 id ⇒ `ORDER BY id DESC` 捞到的是"最近被插入的"
--      而不是"最近的"（F12，2026-10-03 修）。
-- 同一秒 + 同一结果就是**同一事件**；网络字段作为"首次写入时"的快照保留。
-- ⚠ 旧的 `idx_events_sig (ts,result,ssid,reason)` 不会被 `IF NOT EXISTS` 替换，
--   由 `ensure_schema()` 里的 `_retire_legacy_events_index()` 显式退役。
CREATE UNIQUE INDEX IF NOT EXISTS idx_events_key
    ON events (ts, result);

CREATE TABLE IF NOT EXISTS config (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL           -- JSON 编码（含 DPAPI 密文，绝不放明文口令）
);

CREATE TABLE IF NOT EXISTS state (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL           -- JSON 编码；network / watch 等嵌套对象整体放这里
);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


# ---------------------------------------------------------------------------
# 连接与建表
# ---------------------------------------------------------------------------
def db_path(base_dir=None):
    """库文件路径。**调用时**取 `BASE_DIR`，以便沙箱能把数据引走（见模块注释 ①）。

    Phase 3：`database.path` 配置项在此生效 ——
      · 没配（默认）→ `os.path.join(BASE_DIR, DB_NAME)`，**与改造前逐字相同**；
      · 配了绝对路径 → 直接用它；
      · 配了相对路径 → 按 `BASE_DIR` 解析（仍留在数据目录里，不跑偏到 C 盘根）。
    取值一律**调用时**发生，绝不在 import 期固化（否则沙箱改 BASE_DIR 会失效）。
    配置中枢读不出合法值时会自己降级成空串（见 core/settings 约束③），
    所以这里不必再判空 —— 空串等价于"没配"。
    """
    configured = _S.database_path()
    if configured:
        if os.path.isabs(configured):
            return configured
        base = base_dir or _C.BASE_DIR
        return os.path.join(base, configured)
    base = base_dir or _C.BASE_DIR
    return os.path.join(base, DB_NAME)


def _connect(path, timeout=5.0):
    conn = sqlite3.connect(path, timeout=timeout, isolation_level=None)
    conn.row_factory = sqlite3.Row
    # 默认 DELETE journal：只产生 campus.db 一个文件，不留 -wal/-shm 残渣
    # （与本项目"数据目录要干净、临时文件能自清"的约定一致）。
    # 写入量很小（守望每几秒一次、CLI 偶发），DELETE 足够；
    # 将来若出现高频并发写入，再换 WAL 并把 -wal/-shm 纳入守卫与 .gitignore。
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def _set_meta(conn, key, value):
    """只在与现值不同时才写。

    ⚠ 这是为了**让"只读调用"真的不产生写入**：`ensure_schema()` 每次打开库都会跑，
    如果无脑 `INSERT OR REPLACE`，那么每一次 `main()`（`--check` / `--is-configured`
    / 自检）都会改一次 campus.db 的 mtime —— 只读探测 harness 的
    "生产文件全程未被改动"断言会因此报红（2026-10-01 实测踩到）。
    """
    value = str(value)
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    if row is None or row["value"] != value:
        conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES(?, ?)", (key, value))


def _retire_legacy_events_index(conn):
    """F12：退役旧唯一索引 `idx_events_sig`，并**按 `(ts, result)` 一次性去重**。

    ## 为什么必须"先去重再建新索引"

    UNIQUE 索引建在**有重复行**的表上会抛 `sqlite3.IntegrityError`
    ⇒ `ensure_schema()` 失败 ⇒ `_open_or_recover()` 会把库**隔离成 `.corrupt-*`**
    并从 `state.json` 重新迁移（只有 20 条）⇒ **全量台账永久丢失**，
    而且自愈路径只打一行"迁移完成"，**不通知用户台账被截断**。
    这是本项最坏的风险，所以顺序必须是"drop 旧索引 → 去重 → 建新索引"。

    ## 保留最小 id = 保留"首次写入"的那一行

    去重后每条 `(ts, result)` 只剩一行，网络字段就是**首次写入当刻**的快照 ——
    与新唯一键的语义一致。

    ## 返回值与调用方的约定（2026-10-03 验收补）

    返回 True = "这次真的迁移过"；False = "没迁（正常）"或"**迁移失败**"。
    ⚠ 这两种False 调用方必须**区分**，所以失败时抛 `sqlite3.Error` 而不是静默返回：
    去重失败（磁盘满/库被锁）时若还往下建新 UNIQUE，索引就会建在有重复行的表上
    ⇒ IntegrityError ⇒ `_open_or_recover` 把库隔离成 `.corrupt-*` + 从 20 条 JSON 重迁
    ⇒ **正是本函数开头写的那个最坏后果**。
    宁可让 `ensure_schema` 抛出去被`_open_or_recover` 走"库坏了"的正规流程，
    也不能"带dup 继续建索引"。

    ## 幂等

    旧索引不在（正常路径）⇒ 直接返回 False，每次开库只多一条 `sqlite_master`
    查询；去重语句在已干净的表上是空操作。返回 True 表示"这次真的迁移过"。
    """
    try:
        row = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='index' AND name='idx_events_sig'"
        ).fetchone()
        if not row:
            return False
        conn.execute("DROP INDEX IF EXISTS idx_events_sig")
        before = conn.execute("SELECT count(*) FROM events").fetchone()[0]
        conn.execute("DELETE FROM events WHERE id NOT IN"
                     " (SELECT MIN(id) FROM events GROUP BY ts, result)")
        after = conn.execute("SELECT count(*) FROM events").fetchone()[0]
        if before != after:
            log("[状态] events 唯一键迁移 (ts,result,ssid,reason) → (ts,result)："
                "去掉重复 %d 行（%d → %d）" % (before - after, before, after))
        return True
    except sqlite3.Error:
        # ⚠ 不能静默吞掉：那会让调用方带着重复行继续建新UNIQUE（见上文"最坏后果"）。
        # 这里**重新抛出**，让 ensure_schema 停在建索引之前。
        log("[状态] events 唯一键迁移失败：已中止建新索引（否则会丢全量台账）")
        raise


def ensure_schema(conn):
    # ⚠ 必须在 executescript **之前**：新 UNIQUE 索引建在有重复行的表上会抛
    #   IntegrityError，而那会被 _open_or_recover 当成"库损坏"→ 隔离 → 丢台账。
    # `_retire` 失败会自己往上抛（见其 docstring）⇒ 这里**不会**带着重复行继续。
    _retire_legacy_events_index(conn)
    conn.executescript(SCHEMA_SQL)
    _set_meta(conn, "schema_version", SCHEMA_VERSION_DB)
    # 应用层 schema 版本（与 state.json 的 SCHEMA_VERSION 分开记，各管各的）
    _set_meta(conn, "app_schema_version", _C.SCHEMA_VERSION)


def quarantine_db(path, reason=""):
    """把坏库隔离到 `campus.db.corrupt-<时间戳>`（**改名，不删除**），返回新路径或 None。

    保留现场是为了事后能查"为什么坏的"；直接删掉等于把证据也删了。
    """
    if not os.path.exists(path):
        return None
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dst = "%s.corrupt-%s" % (path, stamp)
    i = 1
    while os.path.exists(dst):
        dst = "%s.corrupt-%s.%d" % (path, stamp, i)
        i += 1
    try:
        # Windows 上"另一个进程/连接还开着这个文件"会直接 PermissionError（共享冲突）。
        # 与 `_atomic_write_json` 的 os.replace 同一类问题，按同样节奏小步重试；
        # 重试仍失败就放弃隔离（返回 None），调用方会降级为只读 JSON ——
        # **绝不因为"改名失败"而把异常抛到认证流程上**。
        for i in range(6):
            try:
                os.replace(path, dst)
                break
            except PermissionError:
                if i == 5:
                    raise
                time.sleep(0.02 * (i + 1))
    except OSError as e:
        log("坏库隔离失败（%s）：%s" % (path, e))
        return None
    log("检测到损坏的状态库（%s），已隔离为 %s，将重建"
        % (reason or "无法打开", os.path.basename(dst)))
    return dst


def _open_or_recover(path, state_path=None):
    """打开库；坏库则隔离 + 重建 + 从 JSON 重新迁移。返回 (conn, recovered)。

    ⚠ 任何异常都不向外抛：拿不到库就返回 (None, False)，让调用方回退 JSON。
    """
    try:
        conn = _connect(path)
        # 真正碰一次数据：`file is not a database` 这类错误要在这里暴露出来，
        # 只 sqlite3.connect() 是**不会**发现文件不是库的（惰性打开）。
        conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
        ensure_schema(conn)
        return conn, False
    except sqlite3.Error as e:
        try:
            if "conn" in dir():
                conn.close()
        except Exception:                                        # noqa: BLE001
            pass
        quarantined = quarantine_db(path, str(e))
        if quarantined is None and os.path.exists(path):
            return None, False       # 隔离都失败（被占用）→ 这次就用 JSON 吧
        try:
            conn = _connect(path)
            ensure_schema(conn)
            if state_path:
                # 重建后立刻把 JSON 里的历史灌回去 —— 坏库不等于丢数据。
                migrate_from_json(state_path, conn=conn)
            return conn, True
        except sqlite3.Error as e2:
            log("状态库重建失败（%s），本次降级为 JSON" % e2)
            return None, False


# ---------------------------------------------------------------------------
# 迁移
# ---------------------------------------------------------------------------
def migrate_from_json(state_path, conn=None):
    """把旧的 `state.json` 一次性导入 DB。**幂等**：已有事件不会重复插入。

    返回导入的事件条数（0 表示无需迁移或已迁移过）。
    """
    own = conn is None
    path = db_path()
    try:
        if own:
            conn, _ = _open_or_recover(path)
            if conn is None:
                return 0
        if not state_path or not os.path.isfile(state_path):
            return 0
        try:
            with open(state_path, encoding="utf-8") as fh:
                st = json.load(fh)
        except (OSError, json.JSONDecodeError) as e:
            log("迁移：state.json 读不动（%s），跳过" % e)
            return 0
        if not isinstance(st, dict) or not st:
            return 0

        before = conn.execute("SELECT count(*) FROM events").fetchone()[0]
        _write_state_rows(conn, st)          # 标量 + 事件
        conn.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES('migrated_from', 'state.json')")
        conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('migrated_at', ?)",
                     (time.strftime("%Y-%m-%d %H:%M:%S"),))
        after = conn.execute("SELECT count(*) FROM events").fetchone()[0]
        added = after - before
        if added:
            log("状态库迁移完成：从 state.json 导入 %d 条事件（台账共 %d 条）" % (added, after))
        return added
    except sqlite3.Error as e:
        log("迁移失败（不影响运行，继续用 JSON）：%s" % e)
        return 0
    finally:
        if own and conn is not None:
            try:
                conn.close()
            except Exception:                                    # noqa: BLE001
                pass


# ---------------------------------------------------------------------------
# 写
# ---------------------------------------------------------------------------
# 落进 state 表的标量键（其余（network/watch）以 JSON 整体存）
# ⚠ 2026-10-03 F5 追加 "last_manual_prompt"：它**一直在被写**
# （`portal/login.py:148` 弹浏览器前限频打点），却不在这个白名单里
# ⇒ 只进 state.json、不进 DB ⇒ 生产 `drift_status()` 恒报 `consistent=False`
# （2026-10-03 只读复算证实，差异键只有它一个）。白名单漏键 = 制造永久漂移。
_STATE_KEYS = ("schema_version", "last_result", "last_error", "last_ok",
               "last_login_ok", "last_manual_prompt", "login_count",
               "fail_streak", "next_attempt_at", "login_count_note",
               "network", "watch")
# 事件里除 t/r 之外要单独成列的键
_EVENT_COLS = ("ssid", "reason")


def _campus_state_of(ssid):
    """把当时的 SSID 判成网络状态（on / off / unknown）。"""
    try:
        from core.campus import campus_ssid_state
        return campus_ssid_state(ssid) or ""
    except Exception:                                            # noqa: BLE001
        return ""


def _write_state_rows(conn, st):
    """把一份 state dict 写进 state 表 + 把 history 追加进 events 表。"""
    for k in _STATE_KEYS:
        if k not in st:
            # 让 state 表成为**真镜像**：dict 里没有的键就从库里删掉。
            # 否则 `save_state({})` 之后库里仍留着旧值，一旦读路径回退到库
            # 就会把"已经被清掉的状态"又端出来（2026-10-01 实测的串味根因之一）。
            conn.execute("DELETE FROM state WHERE key = ?", (k,))
            continue
        conn.execute("INSERT OR REPLACE INTO state(key, value) VALUES(?, ?)",
                     (k, json.dumps(st[k], ensure_ascii=False)))

    hist = st.get("history")
    if not isinstance(hist, list):
        return
    net = st.get("network") if isinstance(st.get("network"), dict) else {}
    net_ssid = net.get("ssid") or ""
    net_ip = net.get("ip") or ""
    for ev in hist:
        if not isinstance(ev, dict):
            continue
        ts = str(ev.get("t") or "")
        result = str(ev.get("r") or "")
        if not ts or not result:
            continue
        ssid = str(ev.get("ssid") or net_ssid or "")
        reason = str(ev.get("reason") or "")
        # network_state / ip 取自"写入当刻"的网络快照。
        # 因为是 INSERT OR IGNORE、且新事件产生后马上就会被写进来，
        # 这两个值对该条事件而言是**当时**的真实值（不是事后回填）。
        rest = {k: v for k, v in ev.items()
                if k not in ("t", "r") and k not in _EVENT_COLS}
        conn.execute(
            "INSERT OR IGNORE INTO events"
            "(ts, network_state, ssid, ip, result, reason, extra) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (ts, _campus_state_of(ssid), ssid, net_ip, result, reason,
             json.dumps(rest, ensure_ascii=False) if rest else ""))


def save_state_db(st):
    """写 DB + 保证 schema 存在 + 迁移已完成。成功返回 True，失败返回 False（不抛）。"""
    path = db_path()
    conn = None
    try:
        conn, _ = _open_or_recover(path, state_path=_C.STATE_PATH)
        if conn is None:
            return False
        conn.execute("BEGIN IMMEDIATE")
        _write_state_rows(conn, st)
        conn.execute("COMMIT")
        return True
    except sqlite3.Error as e:
        try:
            if conn is not None:
                conn.execute("ROLLBACK")
        except Exception:                                        # noqa: BLE001
            pass
        log("状态库写入失败（已降级为仅 JSON）：%s" % e)
        return False
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:                                    # noqa: BLE001
                pass


# ---------------------------------------------------------------------------
# 读
# ---------------------------------------------------------------------------
def load_state_db():
    """从 DB 组装出**与 state.json 完全同形**的 dict；DB 不可用返回 None。

    返回 None 是给调用方的信号："这轮请回退 JSON"。返回 {} 则代表"库是好的、确实没数据"。
    """
    path = db_path()
    # ⚠ **读操作绝不建库**。2026-10-01 实测教训：只在 load_state() 里顺手迁移，
    #   会把"只读探测"这类调用方变成**写者** —— readonly_probe 的 R4.2 断言
    #   "生产文件全程未被改动"，结果它自己 import 后 load_state() 一下就把
    #   data/campus.db 建出来了，于是它检测到"自己造成的差异"并报红。
    #   建库/迁移只发生在：save_state()（真写入）与 ensure_ready()（进程启动时显式调用）。
    if not os.path.isfile(path):
        return None
    conn, _ = _open_or_recover(path, state_path=_C.STATE_PATH)
    if conn is None:
        return None
    try:
        def _read():
            st_ = {}
            for row in conn.execute("SELECT key, value FROM state"):
                try:
                    st_[row["key"]] = json.loads(row["value"])
                except json.JSONDecodeError:
                    continue
            rows_ = conn.execute(
                "SELECT ts, result, ssid, reason, extra FROM events "
                "ORDER BY id DESC LIMIT 20").fetchall()
            hist_ = []
            for r in reversed(rows_):           # 表里是倒序取，序列化回正序
                ev = {"t": r["ts"], "r": r["result"]}
                if r["ssid"]:
                    ev["ssid"] = r["ssid"]
                if r["reason"]:
                    ev["reason"] = r["reason"]
                if r["extra"]:
                    try:
                        ev.update(json.loads(r["extra"]))
                    except json.JSONDecodeError:
                        pass
                hist_.append(ev)
            if hist_:
                st_["history"] = hist_
            return st_

        st = _read()
        # 库是空的但 JSON 里有数据 → 说明还没迁移过（例如库是 save_config_db 先建出来的，
        # 或迁移途中被打断）。补一次迁移再读，避免"有库却读成空状态"。
        if not st and os.path.isfile(_C.STATE_PATH):
            migrate_from_json(_C.STATE_PATH, conn=conn)
            st = _read()
        return st if st else {}
    except sqlite3.Error as e:
        log("状态库读取失败（已降级为 JSON）：%s" % e)
        return None
    finally:
        try:
            conn.close()
        except Exception:                                        # noqa: BLE001
            pass


# ---------------------------------------------------------------------------
# 事件台账查询（2026-10-02 Phase 2：repository.get_history 的底层实现）
# ---------------------------------------------------------------------------
def read_events(limit=None):
    """按时间正序返回 `events` 表的流水；`limit=None` 表示全量。

    与 `load_state_db()` 的差别：那里固定只取最近 20 条（state.json 的历史上限），
    这里是**全量台账** —— 这正是"SQLite 作为唯一真源"的实际收益：
    JSON 永远只有 20 条，库里一条不少。

    ⚠ 与 `load_state_db` 同一条硬约束：**读操作绝不建库**。库文件不在就直接
    返回空列表，绝不为了"回答一次查询"就在磁盘上凭空造一个库出来。
    ⚠ 任何异常都返回已取到的部分，绝不抛给调用方（数据库不是单点）。
    """
    path = db_path()
    if not os.path.isfile(path):
        return []
    conn, _ = _open_or_recover(path)
    if conn is None:
        return []
    try:
        sql = ("SELECT ts, result, ssid, reason, extra FROM events "
               "ORDER BY id DESC" + ("" if limit is None else " LIMIT ?"))
        args = () if limit is None else (max(int(limit), 0),)
        rows = conn.execute(sql, args).fetchall()
        out = []
        for r in reversed(rows):            # 表里倒序取，序列化回正序
            ev = {"t": r["ts"], "r": r["result"]}
            if r["ssid"]:
                ev["ssid"] = r["ssid"]
            if r["reason"]:
                ev["reason"] = r["reason"]
            if r["extra"]:
                try:
                    ev.update(json.loads(r["extra"]))
                except json.JSONDecodeError:
                    pass
            out.append(ev)
        return out
    except sqlite3.Error as e:
        log("事件台账读取失败（已降级）：%s" % e)
        return []
    finally:
        try:
            conn.close()
        except Exception:                                        # noqa: BLE001
            pass


# ---------------------------------------------------------------------------
# 事件台账分页 / 计数（2026-10-05 V4：`GET /api/history` 的底层实现）
# ---------------------------------------------------------------------------
#: 台账分页的**白名单列**。
#: ⚠ 刻意**不含 `extra`**：那一列是自由 JSON（实测含内部一致性摘要 `drift`
#:   与门户回显文本），历史 API 不暴露它 —— 所以这里**连读都不读**：
#:   不读就不可能从这条链路上漏出去，也不怕将来有人往上加字段。
_EVENT_PAGE_COLS = ("id, ts, network_state, ssid, ip, result, reason")


def read_event_page(limit=50, before_id=None):
    """按 **id 倒序（最新在前）** 取一页台账；`before_id` 是**排他**游标。

    与 `read_events` 的三条纪律逐字一致：读操作**绝不建库**（库文件不在就返回
    空列表）、任何异常都降级返回已取到的部分、**只读**（不写库 / 不改 state）。

    `before_id=None` = 首页；给了就取 `id < before_id` 的行 —— 因为 id 是自增
    主键且 `(ts, result)` 上有唯一索引（F12 修过的"重复插入顶高 id"），
    `id` 顺序 == 写入顺序 == 时间顺序，所以游标翻页**不重不漏**。
    返回项只有白名单列（见 `_EVENT_PAGE_COLS`），**不含 `extra`**。
    """
    path = db_path()
    if not os.path.isfile(path):
        return []
    conn, _ = _open_or_recover(path)
    if conn is None:
        return []
    try:
        try:
            bid = int(before_id) if before_id is not None else None
        except (TypeError, ValueError):
            bid = None
        try:
            n = max(int(limit), 0)
        except (TypeError, ValueError):
            n = 50
        sql = "SELECT %s FROM events" % _EVENT_PAGE_COLS
        args = []
        if bid is not None:
            sql += " WHERE id < ?"
            args.append(bid)
        sql += " ORDER BY id DESC LIMIT ?"
        args.append(n)
        rows = conn.execute(sql, tuple(args)).fetchall()
        return [{"id": r["id"], "ts": r["ts"],
                 "network_state": r["network_state"], "ssid": r["ssid"],
                 "ip": r["ip"], "result": r["result"],
                 "reason": r["reason"]} for r in rows]
    except sqlite3.Error as e:
        log("事件台账分页读取失败（已降级）：%s" % e)
        return []
    finally:
        try:
            conn.close()
        except Exception:                                        # noqa: BLE001
            pass


def count_events():
    """台账总行数。**只读**：库不在/读不动一律返回 0，绝不建库、绝不抛。

    用于 `/api/history` 的 `total`。之所以不复用 `db_status()`：那个是**诊断**
    路径（还会列表、读 meta、可能触发坏库隔离），而这里是请求热路径上的一次
    计数 —— 与 `read_event_page` 用同一条只读纪律最省心。
    """
    path = db_path()
    if not os.path.isfile(path):
        return 0
    conn, _ = _open_or_recover(path)
    if conn is None:
        return 0
    try:
        return int(conn.execute("SELECT count(*) FROM events").fetchone()[0])
    except sqlite3.Error as e:
        log("事件台账计数失败（已降级为 0）：%s" % e)
        return 0
    finally:
        try:
            conn.close()
        except Exception:                                        # noqa: BLE001
            pass


# ---------------------------------------------------------------------------
# config 表
# ---------------------------------------------------------------------------
def save_config_db(conf):
    """把配置镜像进 config 表（JSON 仍是权威来源，见 database/config.py）。失败返回 False。

    2026-10-06 Phase 3-B MI-3 Commit A：**镜像语义** —— 与 `state` 表
    （`_write_state_rows` 里"dict 里没有的键就 DELETE"）同一模式。
    以前是**逐键 upsert、从不删键**，于是 MI-2 之后失去权威性的残留键
    （最典型：`--drop-machine-scope` 之后 config.json 里已经没有的
    `password_dpapi_machine` 密文）会**永久留在库**。而 config 表是
    `load_conf()` 的第三道回退 —— 两个 JSON 都丢了时，它会把这个"复活源"端出来。
    ⇒ 现在 conf 里没有的键一律从表里删掉，表与 config.json **逐键一致**。

    ⚠ 不改表结构 / 字段 / 索引；只改"写这份 dict 时把多余的键删掉"。
    """
    if not isinstance(conf, dict):
        return False
    path = db_path()
    conn = None
    try:
        conn, _ = _open_or_recover(path)
        if conn is None:
            return False
        keys = [str(k) for k in conf]
        conn.execute("BEGIN IMMEDIATE")
        # 先删"这份 dict 里没有的键"。空 dict 直接清空（`NOT IN ()` 是非法 SQL）。
        if keys:
            conn.execute("DELETE FROM config WHERE key NOT IN (%s)"
                         % ",".join("?" * len(keys)), keys)
        else:
            conn.execute("DELETE FROM config")
        for k, v in conf.items():
            conn.execute("INSERT OR REPLACE INTO config(key, value) VALUES(?, ?)",
                         (str(k), json.dumps(v, ensure_ascii=False)))
        conn.execute("COMMIT")
        return True
    except sqlite3.Error as e:
        try:
            if conn is not None:
                conn.execute("ROLLBACK")
        except Exception:                                        # noqa: BLE001
            pass
        log("配置镜像入库失败（不影响 JSON 读写）：%s" % e)
        return False
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:                                    # noqa: BLE001
                pass


def load_config_db():
    """从 config 表读回配置 dict；不可用返回 None。"""
    path = db_path()
    if not os.path.isfile(path):
        return None
    conn, _ = _open_or_recover(path)
    if conn is None:
        return None
    try:
        out = {}
        for row in conn.execute("SELECT key, value FROM config"):
            try:
                out[row["key"]] = json.loads(row["value"])
            except json.JSONDecodeError:
                continue
        return out or None
    except sqlite3.Error:
        return None
    finally:
        try:
            conn.close()
        except Exception:                                        # noqa: BLE001
            pass


# ---------------------------------------------------------------------------
# 诊断（供 db_unit 与"诊断"用途）
# ---------------------------------------------------------------------------
def ensure_ready():
    """**显式**初始化：建库 + 建表 + 若库里还没有 state 行则从 state.json 迁移。

    由 `cli.main()` 在每次进程启动时调一次。放在这里而不是塞进 `load_state()`，
    是为了让"读"保持无副作用（见 `load_state_db` 的注释）。
    任何失败都返回 False，不影响调用方继续跑。
    """
    try:
        conn, _ = _open_or_recover(db_path(), state_path=_C.STATE_PATH)
        if conn is None:
            return False
        has_state = conn.execute("SELECT count(*) FROM state").fetchone()[0]
        conn.close()
        if not has_state:
            migrate_from_json(_C.STATE_PATH)
        return True
    except sqlite3.Error as e:
        log("状态库初始化失败（继续用 JSON）：%s" % e)
        return False


def db_status():
    """返回库的现状摘要；任何异常都包成 `{"ok": False, "error": ...}`，不抛。"""
    path = db_path()
    out = {"path": path, "exists": os.path.isfile(path), "ok": False,
           "size": None, "tables": [], "events": 0, "config_rows": 0,
           "state_rows": 0, "meta": {}, "error": ""}
    if out["exists"]:
        try:
            out["size"] = os.path.getsize(path)
        except OSError:
            pass
    else:
        # ⚠ 库文件不存在就**直接返回，不去开它**：`sqlite3.connect()` 会**顺手建一个
        #    空库**，"诊断"于是变成了写者（还要多一个刚建出来、一行都没有的库文件）。
        #    这与"读操作不许建库"是同一条硬约束（见 load_state_db 的注释）。
        #    也顺手修掉一个旧的不一致：以前这种情况会返回 exists=False 但 ok=True，
        #    看上去"库是好的"，其实文件根本不在。
        out["error"] = "库文件不存在（首次 save_state / cli.main 才会建）"
        return out
    try:
        conn, recovered = _open_or_recover(path)
        if conn is None:
            out["error"] = "无法打开"
            return out
        out["recovered"] = recovered
        out["tables"] = sorted(r["name"] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"))
        for tbl, key in (("events", "events"), ("config", "config_rows"),
                         ("state", "state_rows")):
            try:
                out[key] = conn.execute("SELECT count(*) FROM %s" % tbl).fetchone()[0]
            except sqlite3.Error:
                pass
        out["meta"] = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM meta")}
        out["ok"] = True
        conn.close()
    except sqlite3.Error as e:
        out["error"] = str(e)
    return out
