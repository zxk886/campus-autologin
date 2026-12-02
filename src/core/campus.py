"""core/campus.py

基础层：常量、日志、加密、进程、校园网判定。**不依赖本项目其它层**。

⚠ 本模块现在**只剩再导出**（判定规则本体在 `domain/guard.py`）——
2026-10-01 从 `autologin.py` 搬移时带进来 17 条 stdlib import，
2026-10-03 清理掉：它们**一个都没用到**，是分层重构的残留。
（`_CREATE_NO_WINDOW` 那种"看着像残留其实在用"的要当心，本文件里没有。）
"""

# ---------------------------------------------------------------------------
# 2026-10-02 阶段 1：判定规则本体已搬去 `domain/guard.py`，这里只做再导出。
# ---------------------------------------------------------------------------
# 为什么搬：这三个函数是**纯判定**（给个 SSID 字符串，返回三态之一），
# 而本模块曾经是"基础层"里混着 ctypes / socket / cookiejar 这些平台 IO 的地方
# （2026-10-03 清理后已不再混）。规则和 IO 住同一个文件，就没法在 Android 侧
# 原样复用，也没法用一条门禁拦住"下一个人在判定函数里加一次网络探测"。
#
# 为什么保留这里：调用方（application/watch_manager、login_manager、
# live_verify、autologin 门面）都按 `core.campus.campus_ssid_ok` 引用，
# 而验收 harness 会用 `A.campus_ssid_ok = <桩>` 广播打桩 —— 广播的判据是
# "名字在本模块 `__dict__` 里"，`from domain.guard import …` 同样满足。
# ⇒ 这行**绝不能删**（删了打桩会静默失效、而所有用例照样绿）。
from domain.guard import campus_ip_hint, campus_ssid_ok, campus_ssid_state  # noqa: F401
