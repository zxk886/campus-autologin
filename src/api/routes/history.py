# -*- coding: utf-8 -*-
"""api/routes/history.py — `GET /api/history`（连接事件台账，**只读**）。

契约：`docs/BACKEND-CONTRACT-history-2026-10-05.md`（已冻结）。

分工：**本层只做参数解析与信封**，数据、文案、排序、分页判定都在
`application/history_manager`。之所以不在这里直接读库：`api/` 层的硬约束是
只允许依赖 application 层（不得 import `portal` / `database` / `network`，
见 `tests/harness/static_audit.py::api_no_low_level_import`）。

参数风格与 `/api/logs` 一致：**夹取 / 回落，不报错**。
"""

from application import history_manager as HM

__all__ = ["get_history", "DEFAULT_LIMIT", "MAX_LIMIT"]

#: 与 `application/history_manager` 同源（契约里写着默认 50 / 硬顶 500）。
DEFAULT_LIMIT = HM.DEFAULT_LIMIT
MAX_LIMIT = HM.MAX_LIMIT


def get_history(query=None, body=None, client=None):
    """返回 `{ok, order, total, limit, returned, has_more, next_before_id, items}`。

    `?limit=N`：夹到 1..500（非法 / <=0 回落默认 50，超限夹到 500）。
    `?before_id=N`：**排他**游标（取 `id < N` 的行）；非法当作首页。
    `items[]` 只有白名单字段，**不含 `extra`**。
    """
    query = query or {}

    # 参数**原样交给 application 层**去夹取/回落：规则只有一处实现
    # （`history_manager._clamp_limit` / `_as_int`）。
    # ⚠ 本层曾经自己 `max(1, min(n, MAX))` 过一次，结果 `limit=0` 夹成 1，
    #   与契约的"<=0 回落默认 50"不符 —— 两份夹取逻辑必然迟早分叉，所以删掉这份。
    payload = HM.read_history(limit=query.get("limit", DEFAULT_LIMIT),
                              before_id=query.get("before_id"))
    # `ok` 放在最前面：与其他端点（status / logs / config）的响应长相一致。
    return {"ok": True, **payload}
