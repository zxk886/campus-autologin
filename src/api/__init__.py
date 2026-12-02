# -*- coding: utf-8 -*-
"""api/ —— **localhost HTTP API**（Phase 4 新增）。

本机私有接口，只监听 127.0.0.1，供未来 WebView2 / 界面调用。

## 分层硬约束

本包**只允许 import `application` 层**（外加 `core` 的纯工具与常量）。
**禁止**直连 `portal` / `database` / `network` —— 那些是 `application` 之下的实现细节，
绕过它就等于让 API 变成第二个"业务编排者"，与 Phase 1 建 application 层的
初衷直接相反。`static_audit` 的 `api_no_low_level_import` 会核这条。

## 模块

| 模块 | 职责 |
|---|---|
| `server.py` | `http.server` 宿主：只绑 127.0.0.1 · 端口自动选 · Origin 校验 · 请求体上限 |
| `router.py` | 路由表与分发（精确匹配，绝不做前缀匹配）· JSON 编码 · 统一错误体 |
| `routes/status.py` | `GET /api/status` → network / portal / service / watch / health / meta |
| `routes/login.py` | `POST /api/login` → 触发一次认证（同步阻塞，rc 语义与 CLI 一致） |
| `routes/logs.py` | `GET /api/logs` → 日志末尾 N 行（只读，硬顶 5000 行） |
| `routes/config.py` | `GET /api/config` → 五项配置的值与来源（**绝不返回凭据**） |

## 安全边界

1. 只监听 `127.0.0.1`，`ApiServer(host=...)` 传别的值直接 `ValueError`；
2. 端口自动选择（内核分配），也可 `--api-port` 固定；
3. `Origin` / `Sec-Fetch-Site` 校验 —— 挡浏览器里的恶意脚本跨域调用；
4. 响应体永远不出现凭据（`/api/config` 只回"配没配"的布尔值）；
5. 错误体不回显异常文本（可能带路径或配置片段），详情只进日志。
"""
