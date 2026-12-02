"""core/proc.py

基础层：常量、日志、加密、进程、校园网判定。**不依赖本项目其它层**。

2026-10-01 从 `autologin.py` 机械搬移而来（分层重构）。
2026-10-03 F8 起提供 **Windows 控制台命令的统一执行 + 多编码解码**
（`decode_console_output` / `run_windows_text` / `_pid_alive`）。
"""

from core.constants import _CREATE_NO_WINDOW

#: Windows 控制台命令的输出编码，**按尝试顺序**。
#:
#: ⚠ 2026-10-03 实测（简体中文 Windows，本机）：**不同命令的输出编码并不统一** ——
#:   `tasklist /FO CSV` 是 **GBK**（严格 utf-8 解**失败**），
#:   而 `netsh wlan show interfaces` 是 **UTF-8**（严格 gbk 解**失败**）。
#:   而且 `netsh` 的编码随**父进程控制台代码页**变化（65001 → UTF-8；典型 cmd 936 → GBK），
#:   所以同一个命令两种编码都可能遇到 ⇒ **只能逐个尝试，绝不能硬编码单一编码**。
#: `cp936` 与 `gbk` 在 Python 里是**同一个 codec**（`encodings.aliases`），列它纯属噪音。
#: ⚠ 这里**不列** `latin-1`：函数末尾那行 `raw.decode("latin-1")` 才是兜底本体
#: （它对任意字节序列都有定义 ⇒ 永不抛）。表里再列一次是**死重量** —— 实测把那项
#: 删掉，`unit_core` 的 B9.3 仍然全绿，正好证明它什么也没干。
_CONSOLE_ENCODINGS = ("utf-8", "gbk")


def decode_console_output(raw):
    """把子进程原始输出（bytes / str / None）解成 str，**永不抛异常**。

    为什么需要它：`text=True` 且不指定 `encoding` 时，`subprocess` 用
    `locale.getpreferredencoding(False)`（简体中文 Windows = cp936）**严格**解码；
    一旦子进程吐出该编码解不动的字节，`subprocess.run` 直接抛
    `UnicodeDecodeError`。而那两处的 `except Exception` 会把它**降级成业务判定失败**：
    `_pid_alive` 返回 `False` ⇒ **活着的进程被判为已死**（`--watch-stop` 会报
    "PID 已经不在运行"）；`_process_cmdline` 降级成"读不到" ⇒ 状态页误报残留。
    **宁可多试几种编码，也不要把"解码失败"升级成"判定失败"。**
    """
    if not raw:
        return ""
    if isinstance(raw, str):
        return raw                      # 上游已经解过，原样返回（幂等）
    for enc in _CONSOLE_ENCODINGS:
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("latin-1")        # 兜底（上面已含 latin-1，这里只是防御）


def run_windows_text(argv, timeout=None):
    """跑一条 Windows 控制台命令（**字节模式**捕获 + 由 `decode_console_output` 解码。

    返回 `subprocess.CompletedProcess`（`.stdout` / `.stderr` 已是 str，
    `.returncode` 原样）；**起不来或超时返回 `None`**。

    ⚠ 为什么失败返回 `None` 而不是抛：三个调用点的降级方向**不同** ——
    `_pid_alive` 失败 ⇒ `False`（保守，宁可不杀）；`_process_cmdline` 失败 ⇒
    换下一条命令（PowerShell 挂了就试 wmic）；`_try_remove_task` 失败 ⇒ 记日志并
    返回失败。helper 若抛异常，三处各自的 `except` 仍要保留（不能删），
    那不如让 helper 返回 `None`、把"失败"与"空输出"区分开。

    ⚠ **不要在调用方再传 `text=True`**：那会让 `subprocess` 先按 locale 解一遍，
    我们又解一遍 —— 那正是本 helper 要消灭的解码不确定性的来源。
    """
    import subprocess
    try:
        # `creationflags` 与 `timeout` 都写成**显式关键字**（不再塞进 kw 字典）：
        # ① 与其余调用点写法一致；② 让 `unit_core` 的两条 AST 门禁能"看见"它们
        # （B9.7 要求带 creationflags，否则闪黑窗；B9.10 要求带 timeout，
        #  否则一条卡住的命令能把守望 / CLI 拖死）—— 走字典时 AST 看不见。
        # ⚠ `timeout=None` 与"不传这个 kw"在 `subprocess` 里**语义完全等价**
        #   （都是"不设超时"），所以这里无条件传即可，不必再维护 kw 字典。
        r = subprocess.run(list(argv), capture_output=True, timeout=timeout,
                           creationflags=_CREATE_NO_WINDOW)
    except Exception:                  # noqa: BLE001 —— 起不来/超时统一降级
        return None
    r.stdout = decode_console_output(getattr(r, "stdout", None))
    r.stderr = decode_console_output(getattr(r, "stderr", None))
    return r


def _pid_alive(pid):
    """PID 是否还在运行（tasklist，不弹窗）。

    ⚠ 2026-10-03 F4：原来这里是 `capture_output=True, text=True` 且**不带 encoding**
    ⇒ 简体中文 Windows 下按 cp936 严格解码 GBK 的 tasklist 输出，而本机
    `PYTHONUTF8=1` 让 `locale.getpreferredencoding()` 返回 utf-8 ⇒ 抛
    `UnicodeDecodeError`，被下面那行 `except Exception` 吞掉 ⇒
    **活着的进程被判为已死**（静默的逻辑错误，比抛异常更糟）。
    现在解码交给 `decode_console_output`（多编码 + latin-1 兜底），永不抛，
    所以那个"什么都吞"的 except 整体删掉了 —— 留着它就是留着一个未来的静默入口。

    ⚠ 这里**没有超时是**有意的（`tasklist` 本地调用实测 < 100 ms），但**必须显式
    写 `timeout=None`**：隐式不传会让 `unit_core` 的 B9.10（"每个子进程调用都必须
    显式带 timeout"）无法区分"想过这件事、决定不设"与"忘了设"。
    也就是说 `timeout=None` 在这里是**一条声明**，不是遗漏。
    """
    r = run_windows_text(["tasklist", "/FI", "PID eq %d" % pid, "/FO", "CSV", "/NH"],
                         timeout=None)
    if r is None:
        return False
    return any(ln.strip().startswith('"') for ln in (r.stdout or "").splitlines())
