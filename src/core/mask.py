"""core/mask.py

基础层：**脱敏**（手机号 / 含手机号的任意文本）。

为什么单独成模块、且放在 core：`core/logio.py` 的 `_format_line()` 要对**每一行**日志
做一次兜底替换（`log()` 与 `svc_log()` 都经过它，一处覆盖全部日志通道），而 logio
属于基础层、不允许依赖任何上层。本模块只依赖标准库 `re`，所以两边都能用，
也不会引入分层方向的倒挂。

掩码形态与判据
--------------
- 账号（手机号）：`13800000000` → `138****0000`（保留前 3 后 4，中间固定 4 个 `*`）；
- 兜底：只替换"11 位、`1` 开头、第二位 3–9、前后都不是数字"的连续数字串，因此
  出口 IP（`10.184.1.9`）、门户 URL 里的 `wlanuserip=198.18.0.1`、时间戳
  （`2026-10-01 19:55:12`）都不会被命中。
"""

import re

__all__ = ["MASK", "MOBILE_RE", "mask_account", "mask_text"]

MASK = "****"

#: 中国大陆手机号。前后用 `(?<!\d)` / `(?!\d)` 卡住，避免从更长的数字串里截一段出来。
MOBILE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")


def mask_account(s, head=3, tail=4):
    """账号脱敏：手机号 → `138****8000`；其它字符串 → 保留首尾、中间打码。

    - `None` / 空串 → `""`（调用方不必先判空）；
    - 长度不足 `head + tail` 的串 → 整体打码（短账号连首尾也一并遮掉）。
    """
    s = "" if s is None else str(s)
    if not s:
        return ""
    if len(s) <= head + tail:
        return MASK
    return s[:head] + MASK + s[-tail:]


def mask_text(s):
    """把任意文本里出现的手机号替换成掩码形态；非字符串原样返回（不改变类型）。

    供 `logio._format_line()` 做**兜底**用：不依赖调用方自觉，未来新增的日志
    也一律不会把手机号写进文件。
    """
    if not isinstance(s, str) or not s:
        return s
    return MOBILE_RE.sub(lambda m: m.group(0)[:3] + MASK + m.group(0)[-4:], s)
