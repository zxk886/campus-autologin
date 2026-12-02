# -*- coding: utf-8 -*-
"""domain/results.py —— 认证结果的**词表**与退出码（纯数据，零依赖）。

## 为什么它值得单独一个模块

这里的每一个字符串都是「这次认证到底算成功、失败、还是跳过」的**唯一判据**，
而下游有六个消费者各要一份：CLI 退出码、`state.json` 的 `last_result`、
SQLite 的事件台账、界面文案（`ui/contract.py` 有一份逐值核对的副本）、
README 的退出码表、以及十来套验收断言。改一个词就是在改契约。

放在 `core/constants.py` 里的时候，它和「路径 / 超时 / 端口 / 互斥体名」挤在
同一段里 —— 想确认「一共有几种结果」得在一屏 IO 常量里翻。现在它们是自足的。

`RESULT_TO_RC` 里 `unconfirmed` 映射成 `RC_OK` 是**刻意的**：那不是失败，
只是"认证进行中网络被切换、无法确认"，既不该报成功也不该报失败。

⚠ 本模块被 `static_audit` 的契约核对盯着：`ui/contract.py` 里有
`RUN_RESULT_TEXT` / `RESULT_ALWAYS_RECORD` 的声明副本，两边的**键与值必须逐字相等**。
"""

# ---------------------------------------------------------------------------
# 退出码（唯一来源）—— README / CLI 文案 / 界面 / 验收断言都读这里
# ---------------------------------------------------------------------------
RC_OK = 0              # 已在线 / 认证成功
RC_NO_CREDENTIAL = 1   # 未配置账号密码 / 拿不到 wlanuserip（环境问题）
RC_OFFLINE = 2         # 仅 --check：当前未联网
RC_FAILED = 3          # 登录失败 / 需要接管
RC_SKIPPED = 4         # 本轮跳过（非校园网 / 未知网络 / 已有认证在跑 / 退避中）
RC_TEXT = {
    RC_OK: "完成",
    RC_NO_CREDENTIAL: "没配账号密码或拿不到网络参数",
    RC_OFFLINE: "当前未联网（--check 专用）",
    RC_FAILED: "未完成",
    RC_SKIPPED: "本轮跳过（没有重复提交）",
}

# ---------------------------------------------------------------------------
# 结果词（写进 state.json 的 last_result / history[].r，也是事件台账的 r 列）
# ---------------------------------------------------------------------------
RESULT_ONLINE = "online"
RESULT_LOGIN_OK = "login-ok"
RESULT_UNCONFIRMED = "unconfirmed"
RESULT_TAKEOVER_NEED = "takeover-need"
RESULT_FAILED = "failed"
RESULT_SKIPPED = "skipped"
RESULT_TEXT = {
    RESULT_ONLINE: "已在线，脚本没动手",
    RESULT_LOGIN_OK: "脚本自动认证成功",
    RESULT_UNCONFIRMED: "认证中网络被切换，无法确认",
    RESULT_TAKEOVER_NEED: "账号在别处在线，等确认",
    RESULT_FAILED: "登录失败",
    RESULT_SKIPPED: "本轮跳过（未满足认证条件）",
}
RESULT_TO_RC = {
    RESULT_ONLINE: RC_OK,
    RESULT_LOGIN_OK: RC_OK,
    RESULT_UNCONFIRMED: RC_OK,        # 不是失败：只是无法确认，别当成功也别当失败
    RESULT_SKIPPED: RC_SKIPPED,
    RESULT_TAKEOVER_NEED: RC_FAILED,
    RESULT_FAILED: RC_FAILED,
}
#: 这三个结果**必须**记流水，哪怕与上一条重复。
#: 其余结果连续重复时只记一条（否则"一直在线"会把 history 刷满 20 条）。
RESULT_ALWAYS_RECORD = (RESULT_LOGIN_OK, RESULT_FAILED, RESULT_TAKEOVER_NEED)
