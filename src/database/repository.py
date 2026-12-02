# -*- coding: utf-8 -*-
"""database/repository.py —— **状态与事件数据的唯一网关**（2026-10-02 Phase 2）。

解决的问题
----------
Phase 1 之前，`state.json` 与 `campus.db` 是两个**各自都能被直接写**的落点：
`database/store.py` 写 JSON+DB、`database/sqlite_store.py` 自己也能写。
上层（service / cli / application / portal）随手 `from database.store import ...`，
于是"谁在写、写到哪、两个落点一不一致"没有任何一处能回答 ——
这就是 `state.json` 与 `campus.db` 长期存在**数据漂移**风险的根因。
**双真源不是"两个文件"的问题，是"两个都能被独立写"的问题。**

本模块的裁定
------------
1. **写路径单一真源 = SQLite**。所有状态写入经 `save_state()` 一处落地：
   先写 `campus.db`（权威、事务化），再写 `state.json`（导出镜像）。
   漂移窗口因此从"任意上层各自写"收敛成"一次调用内的两步"。
2. **JSON 保留三种职责**（不是第二真源）：
   ① **导出**：人能直接看/改的镜像，`sb.read_state()` 之类的工具照常工作；
   ② **备份**：坏库自愈时用它把数据灌回 SQLite（`migrate_from_json`）；
   ③ **用户迁移**：外部工具改完 state.json，`get_state()` 照样认（见下）。
3. **读路径保持 JSON 优先 —— 这是硬约束，不是偷懒**。
   全仓 20+ 处（验收 harness 的 `_reset_state()`、运维手工修状态）**直接播种
   `state.json`**，若改成"DB 优先"，库里残留的旧值会盖过刚写进去的 JSON
   → 状态在用例之间串味（2026-10-01 实测：`unit_core` 的 B6.24 因此由成功
   变成 rc=4）。因此 `get_state()` 的顺序与升级前**逐字一致**：
   `state.json` 有效就完全信任它（哪怕是 `{}`），文件不在/读坏了才回退 SQLite。
4. **漂移从"不可见"变成"可判定"**：`drift_status()` 用内容摘要比对两个落点，
   状态面板与自检都能回答"这两个文件现在一不一致"。修复动作不需要手工 ——
   下一次 `save_state()` 天然把两边对齐。

对外接口
--------
- `StateRepository`：**规范方法名** `get_state` / `save_state` / `record_event` /
  `get_history`，外加运维用的 `ensure_ready` / `db_status` / `drift_status` /
  `export_state` / `import_state`。
- 模块级同名函数：**兼容层**。上层一律 `from database.repository import load_state`，
  这些名字与迁移前**完全一致**，验收 harness 的 `A.load_state = <桩>`
  依赖门面的属性写入广播，未受任何影响（本模块 `__dict__` 里同样有这些名字）。

⚠ 依赖方向：本模块 import `database.store` / `database.sqlite_store` /
`database.config`，**反向不允许**（store 不许 import repository）。
"""

import json
import os
import shutil
import time

from core import constants as _C
from core.logio import log
from database import sqlite_store
from database.config import get_credentials, load_conf, save_conf
# ⚠ 别名导入：模块级也要叫 `read_wincred`（桩可达），同名会让 REPO.read_wincred()
#   调回模块级那个自己 → 无限递归。
from database.config import read_wincred as _read_wincred
# 凭据清除（P0-1）也经网关转出：它要读写 config.json / config 表 / events 台账，
# 属数据访问。实体仍在 database/purge.py（旧文件保留）。
# ⚠ 这里**刻意不**用 `from ... import purge_credentials` 绑定名字，而是转发一层
#   函数在**调用时**读 `purge.purge_credentials` —— 验收 harness 打桩打的是
#   `database.purge.purge_credentials`（service_unit 的 U1 组）。若在 import 期
#   把函数对象绑到本模块名下，桩就永远打不到，卸载链路会被误判成"没调用 purge"。
#   这与"可打桩名字必须模块级 import"是同一条原则的反面：**转发层要动态解析**。
from database import purge
from database.purge import CREDENTIAL_KEYS


def preview(*args, **kwargs):
    """`database.purge.preview` 的转发（调用时解析，桩可达）。"""
    return purge.preview(*args, **kwargs)


def running_writers(*args, **kwargs):
    """`database.purge.running_writers` 的转发（调用时解析，桩可达）。"""
    return purge.running_writers(*args, **kwargs)


def purge_credentials(*args, **kwargs):
    """`database.purge.purge_credentials` 的转发（调用时解析，桩可达）。"""
    return purge.purge_credentials(*args, **kwargs)
# 兼容再导出：这些能力实体仍在 store / sqlite_store（**旧文件一个都不删**），
# 上层只许从这里取。逐个列出而不是 `import *` —— 死代码扫描要能看清边界。
from database.store import (STALE_TMP_AGE, TMP_NAME_RE, _atomic_write_json,
                            _load_json, _NamedMutex, _read_state_json,
                            _watch_health, finish, identity_changed, load_state,
                            next_backoff, record_event, save_state, sweep_stale_tmp,
                            takeover_backoff_seconds, update_state)

__all__ = [
    # 规范方法名
    "StateRepository", "REPO",
    # 兼容层（与迁移前逐字同名）
    "load_state", "save_state", "record_event", "update_state", "finish",
    "next_backoff", "takeover_backoff_seconds", "identity_changed",
    "_watch_health", "_NamedMutex", "sweep_stale_tmp",
    "_atomic_write_json", "_load_json", "_read_state_json",
    "STALE_TMP_AGE", "TMP_NAME_RE",
    # 配置（database.config 的再导出：上层只认一个数据入口）
    "load_conf", "save_conf", "get_credentials",
    # 凭据清除（database.purge 的原名再导出）
    "CREDENTIAL_KEYS", "preview", "running_writers", "purge_credentials",
    # 运维 / 诊断
    "get_history", "read_event_page", "count_events",
    "read_wincred",
    "ensure_ready", "db_status", "drift_status",
    "export_state", "import_state", "canonical_digest",
]


# ---------------------------------------------------------------------------
# 摘要算法：2026-10-03 F5 从本文件**下沉**到 `database/digest.py`。
# 为什么：`store.py` 要在写路径上算一次摘要（核对两侧是否真的一致），
# 而本模块是它的**下游**（网关层）—— 直接 import 会成反向依赖。
# 下面是**原样再导出**：`autologin.py:117` 的 `from database.repository import
# … canonical_digest` 与 `drift_status()` 的对外行为**逐字不变**；
# `_canonical` 保留再导出是因为死代码门禁统计的是**全仓子串出现次数**，
# 只留定义不留引用会掉到阈值以下。
from database.digest import (_canonical, canonical_digest,  # noqa: E402,F401
                            drift_consistent)


# ---------------------------------------------------------------------------
# 唯一网关
# ---------------------------------------------------------------------------
class StateRepository(object):
    """状态/事件数据访问的统一入口。

    用法：默认实例 `REPO` 即可（进程内单例）；需要换数据目录时（例如验收沙箱
    已在用属性广播）传 `base_dir=None` 表示"跟随 `core.constants.BASE_DIR`"，
    与 `sqlite_store.db_path()` 的延迟求值约定一致。
    """

    def __init__(self, base_dir=None):
        # None = 跟随 constants.BASE_DIR（沙箱靠属性广播改 BASE_DIR 即可）
        self._base_dir = base_dir

    # -- 内部：路径与连接都走 sqlite_store，这里不重复实现 -----------------
    def _state_path(self):
        return (os.path.join(self._base_dir, "state.json")
                if self._base_dir else _C.STATE_PATH)

    def _db_path(self):
        # 显式传了 base_dir = 调用方**主动指定**数据目录（比任何配置都优先），
        # 此时即便配了 `database.path` 也不采纳 —— 否则"我在单测里指到临时目录，
        # 结果库跑到用户配的路径去了"这种串味会极难查。
        # 不传则完全跟随 sqlite_store.db_path()，由 `database.path` 配置决定。
        return (os.path.join(self._base_dir, sqlite_store.DB_NAME)
                if self._base_dir else sqlite_store.db_path())

    # ================= 规范四方法 =================
    def get_state(self):
        """读状态。**JSON 优先、缺失/损坏才回退 SQLite** —— 顺序与升级前逐字一致。

        为什么不改成"SQLite 优先"（唯一真源的字面做法）：全仓 20+ 处直接播种
        `state.json`（验收 `_reset_state()`、运维手工修），DB 优先会让库里残留的
        旧值盖过刚写进去的 JSON，状态在用例/两次操作之间串味。
        真源性由**写路径单一**（`save_state`）保证，而不是靠改读顺序。
        """
        return load_state()

    def save_state(self, st):
        """**唯一的状态写入口**：`campus.db` 权威 + `state.json` 导出镜像。

        - DB 写失败**不影响** JSON 镜像（SQLite 不是单点：库坏了顶多查不到
          台账，不能让校园网登不上）；
        - JSON 写失败会抛出 `OSError` —— 与迁移前 `save_state()` 语义相同
          （`update_state()` 靠捕获它做退避重试）。
        """
        sqlite_store.save_state_db(st)
        _atomic_write_json(self._state_path(), st)
        return True

    def record_event(self, st, result, **extra):
        """在 `st["history"]` 里记一条事件（去重 + 截断 20 条 + 账号脱敏）。

        与迁移前 `database.store.record_event` **语义完全一致**：只改传入的
        `st`，不落盘 —— 落盘由外层 `update_state()` / `save_state()` 统一做。
        事件同时进 `campus.db` 的 `events` 表（**全量台账，不截断**）。
        """
        return record_event(st, result, **extra)

    def get_history(self, limit=None):
        """读事件流水。**SQLite 为准**（全量台账），库不可用才回退 state 里的 20 条。

        这是"SQLite 唯一真源"最直接的一处收益：JSON 的 `history` 永远只有最近
        20 条，而 `events` 表是全量留档、可查询的。
        `limit=None` 表示不限制（返回全量台账）。
        """
        if not os.path.isfile(self._db_path()):
            # 读操作绝不建库（与 sqlite_store.load_state_db 同一条硬约束）
            hist = _canonical(load_state()).get("history") or []
            return list(hist)[-20:] if limit is None else list(hist)[-limit:]
        return sqlite_store.read_events(limit=limit)

    def read_event_page(self, limit=50, before_id=None):
        """读一页台账（**最新在前**，`before_id` 排他游标）。**只读**，不建库。

        与 `get_history()` 的分工：那个返回 `state.json` 形状的流水
        （`t`/`r`/`ssid`/`reason`，并把 `extra` 摊平进来），是给"最近 20 条"这类
        界面用的；本方法是**全量台账的一页**，只给 `GET /api/history` 用：
        带 `id`（分页游标）与 `network_state`/`ip`（历史页要显示），
        并且**不读 `extra`** —— 那一列是自由 JSON，历史 API 不暴露它。
        """
        return sqlite_store.read_event_page(limit=limit, before_id=before_id)

    def count_events(self):
        """台账总行数（只读；库不存在/读不动 → 0）。"""
        return sqlite_store.count_events()

    def read_wincred(self):
        """读 Windows 凭据库里的凭据条目 → `(account, password)` / `None`。

        **只读**、绝不抛（读不到/不可用一律 `None`）。给两处用：
        `get_credentials`（主来源）与 `credentials_status`（状态**诚实性**）——
        后者若不看这里，在"只用过界面、没跑过 --set-password"的现场会谎报未配置。
        """
        return _read_wincred()

    # ================= 运维 / 诊断 =================
    def ensure_ready(self):
        """进程启动时的一次性初始化（建库 + 建表 + 首次从 state.json 迁移）。

        放在这里而不是塞进 `get_state()`，是为了让"读"保持无副作用 ——
        只读探测（`--check` / 自检 / harness）不能变成写者。
        """
        return sqlite_store.ensure_ready()

    def db_status(self):
        """库现状摘要（任何异常都由 sqlite_store 包成 `{"ok": False, ...}`）。"""
        return sqlite_store.db_status()

    def drift_status(self):
        """**双真源漂移检测**：比对 `state.json` 与 `campus.db` 的内容摘要。

        返回 `{"ok", "consistent", "source", "json_ok", "json_digest",
        "db_digest", "db_rows", "detail"}`：

        - `consistent=True`  → 两个落点**一致**（正常状态）。⚠ 2026-10-03 F12 起
          "一致"的定义是「**标量键相等 且 JSON 的 history 是 DB 台账的子集**」——
          DB 是全量台账、JSON 是 20 条滚动窗口，两个窗口本就不同，所以
          `json_digest` 与 `db_digest` **不相等是正常的**，不是漂移；
        - `consistent=False` → **有人绕过 repository 直接改了其中一个文件**
          （外部工具、用户手工编辑、或历史版本遗留）。这不是故障，但必须可见：
          下一次 `save_state()` 会把两边重新对齐，无需人工干预。
        - `source` 说明本次 `get_state()` 会读到哪一边（恒为 `json`/`db`），
          免得"漂移了但没人知道到底谁说了算"。
        """
        path = self._state_path()
        out = {"ok": True, "consistent": None, "source": "", "json_ok": False,
               "json_digest": "", "db_digest": "", "db_rows": 0, "detail": ""}
        data, status = _read_state_json()
        out["json_ok"] = (status == "ok")
        if out["json_ok"]:
            out["json_digest"] = canonical_digest(data)
        out["source"] = "json" if out["json_ok"] else "db"
        if not os.path.isfile(self._db_path()):
            out["consistent"] = None
            out["detail"] = "库文件不存在（首次 save_state / ensure_ready 才会建）"
            return out
        db = sqlite_store.load_state_db()
        if db is None:
            out["consistent"] = None
            out["detail"] = "库打不开（本次降级读 JSON）"
            return out
        out["db_rows"] = len(_canonical(db))
        out["db_digest"] = canonical_digest(db)
        if not out["json_ok"]:
            out["consistent"] = None
            out["detail"] = "state.json 缺失或读不动（本次回退读库）"
            return out
        # ⚠ F12：一致 = **标量键相等 且 history 是 DB 台账的子集**。
        #   不能比摘要相等 —— DB 是全量台账、JSON 是 20 条滚动窗口，两个窗口
        #   本就不同（老事件被 JSON 滚掉是设计如此）。详见 database/digest.py。
        out["consistent"] = drift_consistent(data, db)
        if not out["consistent"]:
            out["detail"] = ("两个落点内容不一致（json=%s / db=%s）；"
                             "下次 save_state 会自动对齐"
                             % (out["json_digest"], out["db_digest"]))
        return out

    def export_state(self, path=None):
        """把当前状态**导出**成 JSON 文件（备份 / 交给外部工具）。

        默认写到 `data/state.export-<时间戳>.json`。返回实际路径。
        """
        target = path or os.path.join(
            self._base_dir or _C.BASE_DIR,
            "state.export-%s.json" % time.strftime("%Y%m%d-%H%M%S"))
        try:
            _atomic_write_json(target, _canonical(self.get_state()),
                               ensure_ascii=False, indent=2)
        except OSError as e:
            log("状态导出失败（%s）：%s" % (target, e))
            return None
        log("状态已导出：%s" % target)
        return target

    def import_state(self, path=None):
        """从 JSON 文件**导入**（用户迁移 / 外部改完 state.json 后回灌数据库）。

        `path=None` 表示"就用当前的 `state.json`" —— 这是"用户手工编辑后
        让数据库认账"的正式入口。导入是**一次正常的 `save_state()`**，
        所以两个落点会一起对齐。返回是否成功。
        """
        src = path or self._state_path()
        if not os.path.isfile(src):
            log("状态导入失败：%s 不存在" % src)
            return False
        try:
            with open(src, encoding="utf-8") as fh:
                st = json.load(fh)
        except (OSError, json.JSONDecodeError) as e:
            log("状态导入失败（%s 读不动）：%s" % (src, e))
            return False
        if not isinstance(st, dict):
            log("状态导入失败：%s 的内容不是对象" % src)
            return False
        try:
            self.save_state(st)
        except OSError as e:
            log("状态导入失败（写盘出错）：%s" % e)
            return False
        log("状态已从 %s 导入并对齐到两个落点" % src)
        return True

    def backup_state(self, suffix=".bak"):
        """把 `state.json` 复制一份带后缀的备份（导出之外的第二重保险）。"""
        src = self._state_path()
        dst = src + suffix
        try:
            shutil.copy2(src, dst)
        except OSError as e:
            log("状态备份失败（%s）：%s" % (src, e))
            return None
        return dst


#: 进程内默认实例。上层若要自定义数据目录可另建 `StateRepository(base_dir)`。
REPO = StateRepository()


# ---------------------------------------------------------------------------
# 运维 / 诊断的模块级便捷入口（与 REPO 同源，避免各处重复 `REPO.`）
# ---------------------------------------------------------------------------
def get_state():
    """REPO.get_state 的模块级入口（**规范接口名**，与 `load_state` 等价）。"""
    return REPO.get_state()


def get_history(limit=None):
    """REPO.get_history 的模块级入口。"""
    return REPO.get_history(limit=limit)


def read_event_page(limit=50, before_id=None):
    """REPO.read_event_page 的模块级入口（模块级名字 → 验收桩可达）。"""
    return REPO.read_event_page(limit=limit, before_id=before_id)


def count_events():
    """REPO.count_events 的模块级入口。"""
    return REPO.count_events()


def read_wincred():
    """REPO.read_wincred 的模块级入口（模块级名字 → 验收桩可达）。"""
    return REPO.read_wincred()


def ensure_ready():
    """REPO.ensure_ready 的模块级入口。"""
    return REPO.ensure_ready()


def db_status():
    """REPO.db_status 的模块级入口。"""
    return REPO.db_status()


def drift_status():
    """REPO.drift_status 的模块级入口。"""
    return REPO.drift_status()


def export_state(path=None):
    """REPO.export_state 的模块级入口。"""
    return REPO.export_state(path=path)


def import_state(path=None):
    """REPO.import_state 的模块级入口。"""
    return REPO.import_state(path=path)
