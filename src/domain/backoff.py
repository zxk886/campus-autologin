# -*- coding: utf-8 -*-
"""domain/backoff.py —— 失败退避与离线复查的**预算曲线**（纯函数，零依赖）。

## 这两条曲线在挡什么

**退避**挡的是"一直失败就一直重发"。实测过一个真事故：某个网络下密码是错的，
而失败分支**不更新 `last_ok`**，于是"看 `last_ok` 冷却时间"那道闸门永远不放行，
脚本每 60 秒向门户提交一次错误密码 —— 用户看不到任何提示，门户却已经记了一夜
的失败计数，最后把账号风控锁了。所以失败必须自己一条独立的递增曲线。

**复查预算**挡的是"离线时把一轮拖成几分钟"。真离线（门户黑洞、探测全部超时）时，
如果每次"确认离线"都独立地等一轮、且不封顶，整轮会从 30 秒膨胀到 200 秒以上，
守望看起来就像死了。所以复查块有一个**墙钟总预算**，到点就认。
"""

#: 第 1/2/3/4/5+ 次失败之后该等的秒数（上限 30 分钟）。
BACKOFF_STEPS = (5, 15, 60, 300, 1800)

#: "账号在别处在线"不走上表：那不是失败，是在等用户确认，
#: 反复提交只会把对端会话踢来踢去。所以**同一网络身份**下固定等 30 分钟。
#:
#: ⚠ 2026-10-03 F6：不再是"无条件 30 分钟"了 —— **换了网络身份就重新评估**
#: （见 `takeover_backoff_seconds`）。理由：换网络意味着换了场景（换 AP / 换出口 IP），
#: 昨天的"等你去点确认"对今天这台机器不再成立；而守着 30 分钟会让"换网后本该
#: 能自动认证"变成"再等半小时"。同一身份仍然保守，是为了防持续踢设备与账号风控。
TAKEOVER_BACKOFF = 1800

#: 判定"确实离线"最多复查几次。
OFFLINE_CONFIRM_TRIES = 3
#: 第一次复查前的等待（秒）；之后逐次翻倍。
OFFLINE_CONFIRM_STEP = 4
#: 整个复查块的墙钟总预算（秒，**含探测自身耗时**）。
OFFLINE_CONFIRM_BUDGET = 20


def next_backoff(streak):
    """第 `streak` 次失败之后该等多少秒（纯函数，便于离线单测）。

    5 → 15 → 60 → 300 → 1800（上限 30 分钟）；`streak <= 0` 表示没有失败记录 → 0。
    非整数输入按 0 处理（**不抛异常**：`fail_streak` 来自磁盘上的 JSON，
    它可能是任何被手工编辑过的东西，而"读到一个坏值就把守望弄崩"是最糟的选择）。
    """
    try:
        n = int(streak)
    except (TypeError, ValueError):
        n = 0
    if n <= 0:
        return 0
    return BACKOFF_STEPS[min(n, len(BACKOFF_STEPS)) - 1]


def identity_changed(prev, cur):
    """`(SSID, 出口IP)` 这个网络身份**变了没有**（纯函数，零依赖）。

    ## 各判定的理由

    · **两侧都读不到 → False**：首次运行时 `state["network"]` 根本不存在，
      无从比较。此时若返回 True，`takeover_backoff_seconds` 会给 0 ⇒ 门户反复弹
      "是否继续"确认 ⇒ 恰恰是这段逻辑要防的事。**"不知道"不等于"变了"。**
    · **一侧有一侧没有 → True**：从"完全没记录"变成"有记录"本身就是场景变化。
    · **两侧都有 SSID → 比 (SSID, IP)**：换 AP 时 SSID 变、换网络时 IP 变。
    · **至少一侧 SSID 读不到 → 只比出口 IP**：`ssid` 读不到是常态（netsh 失败、
      正在漫游），若因此判"没变"就会一直守着 30 分钟。

    ⚠ 与 `database/digest.py::_canonical` **明确区分**：那是比较两个**落点**的
    持久化内容；这是运行时比较两个**当场取到**的元组。
    """
    if not prev and not cur:
        return False
    if not prev or not cur:
        return True
    p_ss, p_ip = tuple(prev)[:2]
    c_ss, c_ip = tuple(cur)[:2]
    if p_ss and c_ss:
        return (p_ss, p_ip) != (c_ss, c_ip)
    return (p_ip or "") != (c_ip or "")


def takeover_backoff_seconds(prev_ident, cur_ident):
    """接管退避该等多少秒：同一身份 → 1800（保守）；**换身份 → 0**（新场景立即可试）。

    为什么不是"一律 1800"：那让"换网络之后本该能自动认证"变成"再等半小时"，
    而守望**本来就该**跟着网络变化重新判断（它每 5 秒就判一次 IP 变化）。
    为什么同身份仍要保守：反复提交会把对端（你的手机 / 另一台电脑）的会话
    踢来踢去，也可能让账号进入风控 —— 这正是这段逻辑最初要防的事。
    """
    return 0 if identity_changed(prev_ident, cur_ident) else TAKEOVER_BACKOFF
