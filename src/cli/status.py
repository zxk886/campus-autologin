# -*- coding: utf-8 -*-
"""cli/status.py — 运行状态汇总的**兼容再导出**（2026-10-02 Phase 1）。

实现已整体迁往 `application/status_manager.py`（统一状态查询的归属层）；
本文件只把名字原样再导出，保证三处既有调用方**零改动**：

    1. `python autologin.py --status`（cli/main.py 的 --status 分支按 `cli.status` 取）；
    2. `ui/contract.py::STATUS_GROUPS` 的对齐核对（static_audit 3.7）；
    3. `status_unit` / 门面 `from cli.status import ...`。

字段名、分组、显示文案的唯一真相在 `application.status_manager.STATUS_ITEMS`；
要改状态页，去那里改，别在这里加第二份。
"""

from application.status_manager import (STATUS_ITEMS, WIFI_TEXT, _dig, _dw, _int,
                                        collect_status, render_status_text,
                                        status_health)

__all__ = ["STATUS_ITEMS", "WIFI_TEXT", "collect_status", "render_status_text",
           "status_health"]
