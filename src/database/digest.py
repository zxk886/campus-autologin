"""database/digest.py —— "两个落点内容是否一致"的**唯一算法**。

## 为什么从 `repository.py` 搬出来（2026-10-03 F5）

`database/store.py` 需要在**写路径**上算一次摘要（写完 JSON + SQLite 之后核对
两侧是否真的一致，不一致就留一行日志）。而摘要算法原先住在 `repository.py`，
那是 `store.py` 的**下游**（网关层）—— 直接 import 会形成反向依赖。

所以把这两个纯函数下沉到这里：
  · `store.py` → `database.digest`（同包，无环）
  · `repository.py` → `database.digest`（原样再导出，外部 `A.canonical_digest`
    与 `drift_status()` 的行为**逐字不变**）

依赖只有 `json` + `hashlib` 两个标准库 ⇒ 零循环风险、零 IO、可离线单测。

⚠ 本模块的函数**只做纯计算**：不读文件、不碰 sqlite、不打日志。
"""

import hashlib
import json


# ---------------------------------------------------------------------------
# 摘要：判断"两个落点内容是否一致"的唯一算法
# ---------------------------------------------------------------------------
def _canonical(st):
    """把 state dict 归一化成可稳定比较的形状（**不改变语义**）。

    三处必须归一，否则同一份数据会算出两个不同摘要：
    · `history` 缺失与 `history: []` 视为同一 —— `load_state_db()` 只在读到
      事件时才设这个键，而 JSON 侧可能一直是空数组；
    · 非 dict 的脏数据（实测出现过整个 state 是 list）一律当空 dict；
    · **`history` 只保留 `(t, r)` 序列**。两边对同一条事件的表示本就不同：
      `events` 表把 `ssid` / `reason` 提成独立列、读回时无条件补齐，而
      `state.json` 里的旧条目可能压根没这两个键（2026-10-02 实测：同一份数据
      逐值比对只有 `history[].ssid` 一处不同）。history 的**权威在 events 表**，
      JSON 侧本就是"最近 20 条"的有损镜像，拿它俩做全字段比对必然误报漂移。
      比对 `(t, r)` 序列既能抓住"事件本身不同"，又不被表示差异干扰。
    """
    if not isinstance(st, dict):
        return {}
    out = dict(st)
    hist = out.get("history")
    rows = hist if isinstance(hist, list) else []
    out["history"] = [{"t": r.get("t"), "r": r.get("r")}
                      for r in rows if isinstance(r, dict)]
    return out


def canonical_digest(st):
    """state 的内容摘要（sha256 十六进制前 16 位）。写路径与检测路径共用。

    ⚠ 因为 `_canonical` 只把 `history` 归一化成 `(t, r)`，所以**在 history 条目
    的 `extra` 里挂诊断字段对摘要零影响** —— 这正是 F5 把漂移快照放进
    `extra` 而不是新增顶层键的原因（新增顶层键不进 `_STATE_KEYS` 白名单
    ⇒ 只进 JSON 不进 DB ⇒ 摘要永久不一致）。
    """
    blob = json.dumps(_canonical(st), sort_keys=True, ensure_ascii=False,
                      default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------------------
# 一致性判定（F12：2026-10-03）
# ---------------------------------------------------------------------------
def hist_keys(history):
    """把 history 归一化成 `(t, r)` **集合**（与 `_canonical` 的比对口径一致）。"""
    if not isinstance(history, list):
        return set()
    return {(r.get("t"), r.get("r")) for r in history if isinstance(r, dict)}


def history_is_subset(json_state, db_state):
    """JSON 侧的 history 是否是 DB 台账的**子集**（F12 的子集语义）。

    ## 为什么不能比"摘要相等"

    DB 是**全量台账**（`read_events(limit=None)` 返回全部），而 `state.json` 的
    history 是 `record_event` 维护的 **20 条滚动窗口**（`del hist[:-20]`）。
    老事件被 JSON 滚掉、却仍好好地留在台账里 —— 这是**设计如此**，不是漂移。
    要求两侧摘要相等等于要求"JSON 与 DB 一样长"，那是把两条互相矛盾的设计取向
    硬按在一起（`_canonical` 的注释写着"history 的权威在 events 表，JSON 侧
    本就是有损镜像"，而摘要相等的要求却否认了这一点）。

    ## 反向**不**要求

    DB 多出来的事件不是漂移。
    """
    return (hist_keys((json_state or {}).get("history"))
            <= hist_keys((db_state or {}).get("history")))


def scalar_digest(st):
    """**剔除 history** 之后的摘要 —— 只比标量键。"""
    out = _canonical(st)
    out.pop("history", None)
    blob = json.dumps(out, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def drift_consistent(json_state, db_state):
    """两个落点是否一致（F12 语义）：标量键相等 **且** history 是子集。

    两侧任一拿不到时返回 `None`（"看不出来"），而不是 `False` ——
    一次读失败不该被当成漂移。
    """
    if not isinstance(json_state, dict) or not isinstance(db_state, dict):
        return None
    return (scalar_digest(json_state) == scalar_digest(db_state)
            and history_is_subset(json_state, db_state))
