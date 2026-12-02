# -*- coding: utf-8 -*-
"""application/log_manager.py — **日志与凭据状态的只读查询**（Phase 4 新增）。

## 为什么需要这个模块

Phase 4 要开 localhost API，而 API 层的硬约束是**只允许依赖 application 层**
（不得直连 `portal` / `database` / `network`）。于是这些"读日志""看凭据配没配"
的能力就必须在 application 层有一个入口 —— 否则 API 就得自己去 import
`core.logio` / `database.config`，分层当场破掉。

顺带补上 `ui/contract.py` 早就声明、但后端一直没实现的两项
（契约里标的是「派生」而非映射，正好对应这里）：

- `read_log_tail(max_lines)` —— 读日志末尾若干行
- `log_path()` —— 日志绝对路径（界面只用来显示，不该自己拼）

## 两条设计约束

1. **只读**。本模块没有任何写/清/轮转动作 —— `clear_logs` 与 `rotate_log`
   仍住在 `core/logio.py`，这里只**读**。理由：API 的 `/api/logs` 是最容易被
   外部（浏览器里的恶意脚本、误开的端口扫描）碰到的端点，给它任何写能力
   都等于把日志系统的钥匙挂在门口。

2. **不抛异常**。日志文件可能正被守望进程写、可能损坏、可能根本不存在。
   读不出来就返回空串 + 一个说明字段，绝不让 API 变成 500。

## 打桩兼容

与其他 application 模块一致：对 `core.logio` / `database.config` 的引用
一律**模块级 import**，验收桩（`A.log` / `A.load_conf` 广播）才可达。
"""

import re

from core.logio import LOG_PATH, SERVICE_LOG_PATH
# Phase 2：凭据读取经唯一数据网关 repository（名字与迁移前逐字相同 → 桩仍可达）
from database.repository import get_credentials, load_conf, read_wincred

__all__ = ["read_log_tail", "log_path", "log_paths", "credentials_status",
           "parse_log_line", "parse_log_entries", "LOG_LEVEL_TOKENS"]

#: 行首标签里能识别出的级别标记 → 归一化后的级别名。
#: ⚠ **刻意保守**：只认这张表里列的，其余一律归 `info`。
#:   宁可把一条 debug 消息显示成 info（只是配色差一点），也不要凭空造一个
#:   级别名 —— 契约层 `ui/contract.py::LogLevel` 是**封闭词表**，接口多吐一个
#:   前端就会落到 switch 的 default 分支，而 Dart 的强类型 switch 会直接编译不过。
LOG_LEVEL_TOKENS = {
    "错误": "error", "失败": "error", "异常": "error",
    "警告": "warn", "⚠": "warn", "WARN": "warn",
    "调试": "debug", "DEBUG": "debug", "TRACE": "debug",
    "重要": "info", "提示": "info",
}

#: `read_log_tail` 加的截断提示行的前缀
_OMITTED_PREFIX = "…（已省略前 "

_TS_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\]\s*")
_INT_RE = re.compile(r"(\d+)")


def parse_log_line(line):
    """把一行日志解析成 `(时间戳, 级别, 标签, 正文, 原始行)`。

    日志格式由 `core/logio.py::_format_line` 产生，本函数是它的**镜像**：

        `[2026-10-02 19:51:44] [UI手动] 正文…`
        `[2026-10-02 19:51:44] 正文…`

    返回五元组，**任何一行都能解析** —— 解析不出就留空并把原文放最后。
    日志是要给人看的：宁可少给结构，也绝不能吞掉内容。
    """
    text = str(line or "")
    m = _TS_RE.match(text)
    ts, rest = (m.group(1), text[m.end():]) if m else ("", text)
    tag = ""
    if rest.startswith("["):
        end = rest.find("]")
        if 0 < end <= 24:            # 标签不该长到不像标签
            tag, rest = rest[1:end].strip(), rest[end + 1:].lstrip()
    level = "info"
    if tag:
        level = LOG_LEVEL_TOKENS.get(tag, "info")
    if rest.startswith("⚠"):
        level = "warn"
    else:
        # 正文若以「词：」开头（"运行异常：…"），把那个词当级别线索
        head = rest.split("：", 1)[0].split(":", 1)[0].strip() if rest else ""
        if head in ("运行异常", "错误", "失败", "异常"):
            level = "error"
    return ts, level, tag, rest, text


def parse_log_entries(text):
    """把整段日志切成 `LogEntry` 列表（`ui/contract.py::LogEntry` 的形状）。

    返回 `(entries, omitted_lines)`：`omitted_lines` 是被省略的**行数**（0 = 没截断）。
    省略提示单独返回、**不混进 entries** —— 它不是一条日志，
    混进去前端就会把它当真实记录渲染。
    """
    lines = str(text or "").splitlines()
    omitted = 0
    if lines and lines[0].startswith(_OMITTED_PREFIX):
        # log_manager 在截断时加的提示行，取出行数后丢掉
        m = _INT_RE.search(lines[0][len(_OMITTED_PREFIX):])
        omitted = int(m.group(1)) if m else max(len(lines) - 1, 0)
        lines = lines[1:]
    entries = []
    for ln in lines:
        ts, level, tag, body, raw = parse_log_line(ln)
        entries.append({"ts": ts, "level": level, "tag": tag,
                        "text": body, "raw": raw})
    return entries, omitted


def log_path():
    """守望与认证主日志的绝对路径（`data/autologin.log`）。"""
    return LOG_PATH


def log_paths():
    """两路日志的路径：主日志 + 服务生命周期日志。给「关于」页展示用。"""
    return {"main": LOG_PATH, "service": SERVICE_LOG_PATH}


def _tail(path, max_lines):
    """读文件末尾 `max_lines` 行（**整文件读入再切**，理由见函数 docstring）。

    为什么不用 `collections.deque(fh, maxlen=n)` 逐行迭代：日志有 512KB 轮转阈值，
    也就是说单个文件最大也就几百 KB —— 一次读入的成本远低于"几万个 Python 层
    逐行迭代"的解释器开销。而逐行迭代还有个副作用：文件正在被守望追加时，
    迭代到一半会遇到**半个行**（读到写入中间），拼出来的行是断的。
    一次 `read()` 拿到的是某个时刻的完整快照，不会。
    """
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError as e:
        return "", str(e)
    if not text:
        return "", ""
    lines = text.splitlines()
    if max_lines and len(lines) > max_lines:
        lines = ["…（已省略前 %d 行，完整日志见上面这个路径）" % (len(lines) - max_lines)] \
            + lines[-max_lines:]
    return "\n".join(lines), ""


def read_log_tail(max_lines=800, which="main"):
    """读日志末尾若干行。返回 `(文本, 错误说明)`；读不到时文本为空串。

    `which`：`"main"`（守望与认证，`data/autologin.log`）或
    `"service"`（服务生命周期，`data/service.log`）。未知值当 `"main"`。
    """
    try:
        n = int(max_lines)
    except (TypeError, ValueError):
        n = 800
    if n <= 0:
        n = 800
    path = SERVICE_LOG_PATH if str(which).lower() == "service" else LOG_PATH
    return _tail(path, n)


def credentials_status(conf=None):
    """**是否已配置可用的账号口令** —— 只回"有没有"，绝不回口令本身。

    ⚠ 为什么只回布尔值：这是一个要被 localhost API 暴露的端点，
    口令（哪怕是解密后的明文）一旦进了 HTTP 响应体，就等于
    "本机任何能发 localhost 请求的进程都能拿到" —— 浏览器里的恶意脚本、
    误开的调试工具、随手一个 `curl` 都算。所以这里**只**回答
    "配没配"，不给用户名、不给口令、不给密文。

    `dpapi_ok` 额外区分两种"没配好"：压根没录 vs 录了但取不到
    （换了 Windows 账户 / 密文损坏 / 凭据库不可读）—— 这两种的处置完全不同。

    ⚠ 2026-10-05 凭据硬化后：口令可能**不在 config 里**（界面只写凭据库）。
    只看 config 会**谎报**"未配置"—— 实测「UI 只写过凭据库、从没跑过
    --set-password」时认证明明能成功，这里却回 `configured=False`。所以状态
    必须走**与认证同一条缝**：现在这条缝是 `get_credentials(conf, with_source=True)`
    （config 权威 → 凭据库兼容回退），本函数只做"翻译"，**不再自己判一遍顺序**。

    ⚠ 2026-10-06 Phase 3-B MI-2 Commit B：读序改为 **config 优先**后，这里的
    `has_password` 仍要同时看两侧（"配了"包括"config 有密文"与"凭据库有条目"），
    但 `dpapi_ok` 与"口令来自哪一层"一律以那条缝的返回为准。
    """
    try:
        conf = load_conf() if conf is None else conf
    except Exception:                                      # noqa: BLE001
        return {"configured": False, "has_username": False, "has_password": False,
                "dpapi_ok": False, "source_ip": "", "detail": "读取配置失败"}
    if not isinstance(conf, dict):
        conf = {}
    # 凭据库（最后的兼容回退）：只读一次，判"有没有"。
    # ⚠ 本函数**必须**自己看这一眼：`has_password` 要回答"凭据库里有没有口令"
    #   ——「界面只写过凭据库、从没跑过 --set-password」那种现场就靠它不谎报"未配置"。
    wc_user, wc_pwd = "", ""
    try:
        got = read_wincred()
        if got:
            wc_user, wc_pwd = (got[0] or "").strip(), got[1] or ""
    except Exception:                                      # noqa: BLE001
        pass
    user_from_conf = bool(str(conf.get("username") or "").strip())
    # ⚠ 明文项已移除（2026-10-06 Phase 3-B MI-2 Commit C）：`conf.get("password")` 只是
    #   历史残留，把它算进"有口令"会让状态**谎报**已配置 —— 而认证那边（同一条缝）拿不到
    #   任何口令，于是出现"状态说配好了、认证说没配"的分叉。有效来源只有两条密文路径。
    blob_from_conf = bool(conf.get("password_dpapi")
                          or conf.get("password_dpapi_machine"))
    has_user = user_from_conf or bool(wc_user)
    has_pwd = blob_from_conf or bool(wc_pwd)

    # 取值与**来源归因**都问同一条缝：`get_credentials(conf, with_source=True)`
    # （2026-10-06 MI-2 Commit B 起读序是 config 权威 → 凭据库兼容回退）。
    # 只在这里翻译，不自己再判一遍顺序 —— 两处各判一次必然会分叉，那正是
    # 2026-10-05 修过一次的"值来自 A、来源写着 B"。
    # 代价：这里会再读一次凭据库（一次 CredReadW，微秒级），换口径不再有两份。
    dpapi_ok, src = False, "none"
    if has_user and has_pwd:
        try:
            _user, pwd, src = get_credentials(conf, with_source=True)
            dpapi_ok = bool(pwd)
        except Exception:                                  # noqa: BLE001
            dpapi_ok, src = False, "none"
    if not has_user:
        detail = "未配置账号（运行 --set-password 录入，或在界面连接页填写）"
    elif not has_pwd:
        detail = "有账号但没有口令，请重新录入"
    elif not dpapi_ok:
        detail = ("口令取不到（可能换了 Windows 账户、密文损坏或凭据库不可读），"
                  "请重新录入")
    elif src == "wincred":
        detail = "已配置（口令来自 Windows 凭据管理器）"
    else:
        detail = "已配置（口令来自后端 DPAPI 密文）"
    return {"configured": bool(has_user and dpapi_ok),
            "has_username": has_user, "has_password": has_pwd,
            "dpapi_ok": dpapi_ok,
            "source_ip": str(conf.get("source_ip") or ""),
            "detail": detail}
