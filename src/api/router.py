# -*- coding: utf-8 -*-
"""api/router.py — **路由表与分发**（Phase 4）。

## 职责边界

只做两件事：**把 `(method, path)` 映射到处理函数**，以及**把结果编码成 HTTP 响应**。
不碰 socket、不碰业务。所有业务都在 `routes/` 下，且 `routes/` 只许调 application 层。

## 三条硬约束（都是安全相关的，不是洁癖）

1. **精确匹配，绝不做前缀匹配或路径归一化。**
   `path == "/api/status"` 而不是 `path.startswith("/api/")`：
   前缀匹配 + 归一化（`..`、重复斜杠、尾斜号）合起来是一整类路径穿越漏洞。
   本机 API 虽然只监听 127.0.0.1，但**浏览器里的恶意脚本也能打这个端口** ——
   所以按"假设有攻击者"来写，宁可少支持几个 URL 形状。

2. **只认 `GET` / `POST`**，其余方法一律 405。不支持 `OPTIONS`/CORS ——
   这是一个**给本机界面用的私有 API**，绝不能被网页跨域调用（见 `server.py` 的
   Origin 校验）。

3. **未注册路径一律 404，不回显请求内容。**
   错误响应体是固定文案。把用户请求的内容原样塞进响应，等于给扫描器回显。

## 打桩兼容

`routes/` 下的处理函数**一律用模块级 import 调 application 层**
（与 `application/login_manager.py` 的约定同源）。这里刻意**不**做
延迟导入 —— 那会让验收桩打不进去，而这套 API 的验收全靠桩。
"""

import json

__all__ = ["ROUTES", "resolve", "dispatch", "json_response", "error_response",
           "HttpError", "ROUTE_TABLE"]

#: 路由表：`{(METHOD, path): (处理函数, 说明)}`。**唯一真相**。
#: 由 `build_routes()` 在导入后填充（处理函数在各 routes 模块里，避免循环导入）。
ROUTE_TABLE = {}


class HttpError(Exception):
    """带 HTTP 状态码与错误码的异常。处理函数用它表达"正常的失败"。"""

    def __init__(self, status, code, message, detail=None):
        super().__init__(message)
        self.status = int(status)
        self.code = str(code)
        self.message = str(message)
        self.detail = detail


def build_routes():
    """装配路由表。**在导入期调用一次**（处理函数所在模块彼此独立，无循环）。"""
    from api.routes import config as _config
    from api.routes import history as _history
    from api.routes import logs as _logs
    from api.routes import login as _login
    from api.routes import status as _status

    table = {
        ("GET", "/api/status"): (_status.get_status, "运行状态（网络/门户/服务/守望）"),
        ("POST", "/api/login"): (_login.post_login, "触发一次认证"),
        ("GET", "/api/logs"): (_logs.get_logs, "日志末尾若干行"),
        ("GET", "/api/config"): (_config.get_config, "五项配置的值与来源"),
        ("GET", "/api/history"): (_history.get_history, "连接事件台账（只读，最新在前）"),
    }
    ROUTE_TABLE.clear()
    ROUTE_TABLE.update(table)
    return ROUTE_TABLE


def routes_view():
    """路由清单（`/api/` 与 `--api-selftest` 用；也是给界面自查的公开信息）。"""
    if not ROUTE_TABLE:
        build_routes()
    return [{"method": m, "path": p, "doc": d}
            for (m, p), (_fn, d) in sorted(ROUTE_TABLE.items(), key=lambda kv: kv[0][1])]


def resolve(method, path):
    """`(method, path)` → `(处理函数, 说明)`；没命中抛 `HttpError(404)`。

    **精确匹配**（见模块注释约束①）。`path` 必须已由 server 剥掉查询串。
    """
    if not ROUTE_TABLE:
        build_routes()
    key = (str(method or "").upper(), str(path or ""))
    hit = ROUTE_TABLE.get(key)
    if hit is None:
        # 路径存在但方法不对 → 405（比 404 有用，调用方能区分"地址错了"和"方法错了"）
        paths = {p for (_m, p) in ROUTE_TABLE}
        if key[1] in paths:
            allowed = sorted(m for (m, p) in ROUTE_TABLE if p == key[1])
            raise HttpError(405, "method-not-allowed",
                            "该路径只接受 %s" % "/".join(allowed),
                            {"allowed": allowed})
        raise HttpError(404, "not-found", "没有这个接口")
    return hit


def json_response(status, payload, extra_headers=None):
    """把 payload 编成 JSON 响应。

    `ensure_ascii=False` —— 状态里的中文（"已连接""登录成功"）直接可读，
    界面不必再处理 JSON 的 Unicode 转义。`sort_keys` 故意**不开**：
    保留处理函数给字段的顺序，让响应读起来跟文档一致。
    """
    body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
    headers = {"Content-Type": "application/json; charset=utf-8",
               "Content-Length": str(len(body)),
               # 本机私有 API：明确禁止任何网页跨域调用。
               # 缺了 `X-Content-Type-Options` 时，浏览器可能把 JSON 猜成 HTML
               # 执行（历史上 JSON 劫持就是这么打的）。
               "X-Content-Type-Options": "nosniff",
               "Cache-Control": "no-store"}
    if extra_headers:
        headers.update(extra_headers)
    return status, headers, body


def error_response(status, code, message, detail=None):
    """统一错误体。**字段名全仓统一**：`ok` / `code` / `message` / `detail`。"""
    payload = {"ok": False, "code": str(code), "message": str(message)}
    if detail is not None:
        payload["detail"] = detail
    return json_response(status, payload)


def dispatch(method, path, query=None, body=None, client=None):
    """分发一次请求。返回 `(status, headers, body_bytes)`。

    任何异常都变成结构化错误体 —— HTTP 服务器线程里抛出去的异常只会打一行
    到 stderr，客户端收到的是"连接被重置"，排查时两头都看不到线索。
    """
    try:
        handler, _doc = resolve(method, path)
        result = handler(query=query or {}, body=body, client=client)
        if isinstance(result, tuple):            # 处理函数可自定状态码/头
            status, payload = result[0], result[1]
            extra = result[2] if len(result) > 2 else None
            return json_response(status, payload, extra)
        return json_response(200, result)
    except HttpError as e:
        return error_response(e.status, e.code, e.message, e.detail)
    except Exception as e:                                          # noqa: BLE001
        # 内部错误**不回显异常文本**：它可能带路径、配置片段甚至口令片段。
        # 详细信息走日志（server.py 侧会记），客户端只拿到 code + 通用文案。
        return error_response(500, "internal", "服务内部错误（详见 data/autologin.log）")


# 兼容别名：老代码/文档里写作 ROUTES
ROUTES = ROUTE_TABLE
