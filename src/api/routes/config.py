# -*- coding: utf-8 -*-
"""api/routes/config.py — `GET /api/config`（Phase 4）。

## 只读，且**不返回任何凭据**

`core/settings.py` 的 `explain()` 给的是五项**非敏感**配置
（门户地址 / 守望间隔 / 日志级别 / 库路径 / 服务开关）的值与来源。

用户名与口令**不在这里**。`/api/config` 的调用方是一个刚打开的设置页，
而它多半跑在浏览器里 —— 浏览器里的任何脚本都能打这个端口。
即使口令是 DPAPI 密文，把密文发出去也等于"把钥匙插在门上"：
真正危险的是**明文**，而要拿到明文就得调 `get_credentials` 解密，
那一步没有任何正当理由发生在一个 HTTP 处理函数里。

需要"配没配账号"的信息，走 `credentials_status()` —— 它只回布尔值与一句说明
（见 `api/routes/login.py` 复用它的地方）。这个区分是刻意的：
**"有没有" 可以外传，"是什么" 绝不外传。**

## 不提供写入口

`POST /api/config` 不在路由表里。Phase 3 已经有 `config.json` 的
`settings` 节，但写它需要走 `save_conf()`（原子写 + 备份 + DPAPI 处理），
那是 CLI/界面自己的活，不该由一个"能被网页调用的端点"来触发。
"""

from core import settings as _S
from application import log_manager as LG

__all__ = ["get_config"]

#: 契约里的 `source` 取值 → 中文标签。与 `core/settings.py` 一一对应。
_SOURCE_TEXT = {"cli": "命令行", "env": "环境变量",
                "config": "config.json", "default": "默认值"}


def get_config(query=None, body=None, client=None):
    """返回 `{items, credentials, note}`。**只读**。"""
    items = []
    for row in _S.settings_explain():
        items.append({
            "key": row["key"],
            "value": row["value"],
            "source": row["source"],
            "source_text": _SOURCE_TEXT.get(row["source"], row["source"]),
            "flag": row["flag"],
            "env": row["env"],
            "default_from": row["default_from"],
            "doc": row["doc"],
        })
    return {
        "ok": True,
        "items": items,
        # 刻意不含 username / password / password_dpapi —— 见模块 docstring。
        "credentials": LG.credentials_status(),
        "note": ("配置优先级：命令行 > 环境变量 > config.json > 默认值。"
                 "本端点只读；改配置请用 --set-password / 编辑 config.json / "
                 "改环境变量。本接口不返回任何凭据。"),
    }
