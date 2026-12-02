# -*- coding: utf-8 -*-
"""application/history_manager.py — **连接事件台账的只读查询**（V4 新增）。

## 为什么需要这个模块

`api/` 层的硬约束是**只允许依赖 application 层**（不得直连 `portal` /
`database` / `network`，见 `tests/harness/static_audit.py::api_no_low_level_import`
与 `api/routes/__init__.py` 的硬约束）。`GET /api/history` 要读 `events` 台账，
就必须先在 application 层有一个入口 —— 与 `application/log_manager.py` 为
`/api/logs` 存在的理由完全一致。

## 四条纪律（对应冻结契约）

1. **只读**：本模块没有任何写动作 —— 不建库、不改 state、不 `record_event`、
   不触发认证 / 探测 / 守望。数据只经 `database/repository` 这一个网关取。
2. **不暴露 `extra`**：底层分页查询**连读都不读**那一列（自由 JSON，实测含内部
   一致性摘要 `drift` 与门户回显文本）。白名单见
   `database/sqlite_store.py::_EVENT_PAGE_COLS`。
3. **不抛异常**：库不存在 → `items=[]` + `total=0`（"读操作绝不建库"）；坏库沿用
   `database` 层既有 read semantics —— 本模块**不新增**任何恢复机制。
4. **排序写死**：`ORDER BY id DESC`（最新在前）。契约里 `order` 字段是固定值，
   调用方不得重排；`reason_text` 本轮**刻意不做**（留作独立演进）。

契约原文：`docs/BACKEND-CONTRACT-history-2026-10-05.md`（已冻结）。
"""

from database.repository import count_events, read_event_page
from domain.results import RESULT_TEXT

__all__ = ["DEFAULT_LIMIT", "MAX_LIMIT", "ORDER_NEWEST_FIRST", "read_history"]

#: 默认页大小（与冻结契约一致）。
DEFAULT_LIMIT = 50
#: 硬顶：任何情况下都不许一次吐出更多（"禁止无限返回全部台账"）。
MAX_LIMIT = 500
#: 排序标记（固定值，UI 不得自行重排）。
ORDER_NEWEST_FIRST = "newest_first"


def read_history(limit=DEFAULT_LIMIT, before_id=None):
    """读一页台账，返回冻结契约的载荷（`ok` 由路由层补）。

    分页：`before_id` 是**排他**游标（`id < before_id`）；返回的
    `next_before_id` = 本页最小 id，有下一页时原样回传即可，不重不漏。
    `has_more` 用"多取一行"精确判定（不靠猜，也不为它多做一次查询）。
    `total` 是台账总行数，与 `limit` 无关。
    """
    lim = _clamp_limit(limit)
    bid = _as_int(before_id)
    # 多取一行：只看"还有没有更旧的"，返回时丢掉它。
    probe = read_event_page(limit=lim + 1, before_id=bid)
    has_more = len(probe) > lim
    rows = probe[:lim]

    items = []
    for row in rows:
        result = str(row.get("result") or "")
        items.append({
            "id": _as_int(row.get("id")) or 0,
            "ts": str(row.get("ts") or ""),
            "network_state": str(row.get("network_state") or ""),
            "ssid": str(row.get("ssid") or ""),
            "ip": str(row.get("ip") or ""),
            "result": result,
            # 六个结果词的中文由**后端**给（与 /api/login 的 rc_text 同一做法）；
            # 未知值**不伪装**：原样回传（与 status_manager 的兜底逐字一致）。
            "result_text": RESULT_TEXT.get(result, result or "无记录"),
            "reason": str(row.get("reason") or ""),
        })

    return {
        "order": ORDER_NEWEST_FIRST,
        "total": _as_int(count_events()) or 0,
        "limit": lim,
        "returned": len(items),
        "has_more": has_more,
        # 本页最小 id（空页为 0）；has_more=true 时它就是下一页的游标。
        "next_before_id": items[-1]["id"] if items else 0,
        "items": items,
    }


def _clamp_limit(value):
    """`limit` 夹取/回落：非法或 <=0 → 默认值；超硬顶 → 硬顶（**不报错**）。"""
    try:
        n = int(value)
    except (TypeError, ValueError):
        return DEFAULT_LIMIT
    if n <= 0:
        return DEFAULT_LIMIT
    return min(n, MAX_LIMIT)


def _as_int(value):
    """尽力转 int；转不动给 `None`（调用方自己决定默认）。"""
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
