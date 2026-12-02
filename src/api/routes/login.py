# -*- coding: utf-8 -*-
"""api/routes/login.py — `POST /api/login`（Phase 4）。

## 为什么登录是**同步阻塞**的

`application.login_manager.login()` 内部会等网络就绪（最坏 90 秒）、
提交认证、复查网络。HTTP 请求线程同步等它返回，是最诚实的实现 ——
客户端拿到的是一个**确定的答案**（成功 / 失败 / 需接管），而不是一个
"已受理，去轮询状态吧"的假成功。

代价是这次请求可能挂几十秒。所以：

- 服务器是 `ThreadingHTTPServer`（每个请求一个线程），**不会**堵住其它端点；
- 客户端必须自己设超时（`curl --max-time 120` / 界面的 fetch timeout）；
- 认证全程有 `LOGIN_MUTEX` 互斥保护，并发的两次请求里后者会拿到 rc=4
  （"已有认证在跑"）而不是排队重复提交。

## 安全：为什么不需要 CSRF token

因为服务**只监听 127.0.0.1**，而 server 侧会校验 `Origin`/`Host`
（浏览器发起的跨站请求必然带 `Origin`，可被拒）。这是"本机私有 API"的标准做法，
与"暴露在局域网的服务"需要 CSRF token 的情况完全不同 —— 别把后者搬过来。

真正的残余风险是**本机其它进程**直接发 HTTP 请求。那类调用方能做的事
（读日志、改配置、触发认证）本来就有 `autologin.py` 的等价命令行入口，
API 没有给它任何新能力。
"""

from application import login_manager as LM
from application import log_manager as LG
from application import status_manager as SM
from core.constants import RC_TEXT

__all__ = ["post_login"]


def post_login(query=None, body=None, client=None):
    """触发一次认证（`force` 语义，等价 `autologin.py --force`）。

    请求体可选 JSON：`{"force": true}`。默认就是 force ——
    调用方按下这个接口时想要的就是"立刻认证一次"，不是"确保在线"。
    """
    body = body if isinstance(body, dict) else {}
    force = body.get("force")
    force = True if force is None else bool(force)

    # ⚠ `login()` 的签名里**没有** force —— 它本身就是"强制提交一次"的语义
    #   （内部直接调 `ensure_login(force=True)`）。给它传 `force=True` 会
    #   TypeError，而错误被 dispatch 兜成 500 且**不回显细节**（有意为之），
    #   于是排查时只能看到"服务内部错误"五个字。这里写成不传参。
    #   （这个 bug 是验收桩 `lambda conf=None, src=None` 把它盖住的 ——
    #     桩的签名比真函数宽松，所以只有真调用才暴露。）
    rc = LM.login() if force else LM.ensure_login()
    try:
        rc = int(rc)
    except (TypeError, ValueError):
        rc = -1

    # 认证后**顺带**回一份状态，省掉界面再发一次 /api/status。
    # ⚠ 浅探测：刚认证完再深探测一遍会白等好几秒，界面首屏也用不上探测项。
    #   `SM` 是**模块级** import —— 与 application 各模块的约定同源：
    #   函数内 import 会让验收桩（`SM_S.collect_status = 桩`）打不进来。
    report = SM.collect_status(deep=False)

    return 200, {
        "ok": rc == 0,
        "rc": rc,
        "rc_text": RC_TEXT.get(rc, "未知返回码 %s" % rc),
        "force": force,
        "credentials": LG.credentials_status(),
        "status": {
            "watch": {k: (report.get("service") or {}).get(k)
                      for k in ("watch_running", "watch_text", "watch_phase")},
            "last_login": (report.get("auth") or {}).get("last_login", ""),
            "last_result": (report.get("auth") or {}).get("last_result", ""),
        },
    }
