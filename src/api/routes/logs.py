# -*- coding: utf-8 -*-
"""api/routes/logs.py — `GET /api/logs`（Phase 4）。

## 安全边界（这个端点最容易被滥用，所以规则最严）

- **只读**。清日志（`clear_logs`）**不提供** HTTP 入口 ——
  那是有破坏性的动作，而 localhost API 的调用方画像是"一个刚打开的设置页"，
  不是"有意的运维操作"。真要清，走 `scripts\查看日志.bat` 或界面确认后手工做。
- **行数上限硬顶 5000**。`?lines=` 可以调小、调大，但不许无限 ——
  日志有 512KB 轮转，一次全量返回对内存和带宽都没意义。
- **路径不外传**。日志文件在哪是本机信息，调用方（浏览器里的脚本）
  不需要知道，也不该知道。
"""

from application import log_manager as LG

__all__ = ["get_logs", "MAX_LINES", "DEFAULT_LINES"]

DEFAULT_LINES = 800        # 与 ui/contract.py::read_log_tail 的历史取值一致
MAX_LINES = 5000           # 硬上限


def get_logs(query=None, body=None, client=None):
    """返回 `{text, entries, lines, which, truncated, omitted, error}`。

    `?lines=N` 指定行数（1..5000），`?which=service` 取服务日志。

    **同时给 `text` 与 `entries`**（Phase 5）：`entries` 是结构化后的
    `LogEntry` 列表（`ui/contract.py::LogEntry` 的形状），
    Flutter 侧直接渲染即可，不必自己正则拆时间戳 —— 拆错了没法测。
    `text` 保留是为了"复制整段出来粘到 issue 里"这个用途。
    """
    query = query or {}
    raw = query.get("lines", DEFAULT_LINES)
    try:
        n = int(raw)
    except (TypeError, ValueError):
        n = DEFAULT_LINES
    n = max(1, min(int(n), MAX_LINES))
    which = "service" if str(query.get("which", "main")).lower() == "service" else "main"

    text, err = LG.read_log_tail(max_lines=n, which=which)
    entries, omitted = LG.parse_log_entries(text)
    return {
        "ok": not err,
        "which": which,
        "lines": n,
        # omitted 是被截断掉的**行数**（0 = 没截断）。
        # 之所以不给布尔：前端要显示"已省略 120 行"，光一个 true 渲染不出数字。
        "omitted": omitted,
        "truncated": omitted > 0,
        "text": text,
        "entries": entries,
        "error": err,
    }
