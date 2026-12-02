# -*- coding: utf-8 -*-
"""api/routes/status.py — `GET /api/status`（Phase 4）。

## 返回形状

用户规格要求四段：**network / portal / service / watch**。

而 `application.status_manager.collect_status()` 返回的是三段
`network / auth / service`。直接把它原样发出去，调用方就得知道
"门户状态被埋在 auth 里" —— 那是内部结构的泄漏，不是接口。

所以这里做一次**显式的重排**（§「为什么不是直接转发」）：

    network   ← report["network"]（WiFi/SSID/IP/DNS/HTTPS/网关）
    portal    ← 从 report["auth"] 里**抽出**门户相关的键
    watch     ← 从 report["service"] 里**抽出**守望相关的键
    service   ← 报告其余部分（数据库/开机自启）+ 顶层的元信息

`health` 单独给出（原 `status_health` 的判定），因为"这三项坏了"是调用方
最需要立刻知道的一件事，不该自己去 diff。

## 为什么不是直接转发（裁定）

三个理由：

1. **内部结构不是接口**。`auth` 这个名字回答的是"认证"，用户要的是"门户"。
   将来 `status_manager` 怎么分组是它自己的事，不该逼着 API 契约跟着变。
2. **顶层元信息（`deep` / `generated_at`）不能丢**。丢掉的话，调用方拿到的
   只是一堆散值，不知道这份快照是深探测还是浅探测、什么时候生成的 ——
   而"数据有多旧"是这类状态接口最容易被误用的地方。
3. **可测**。转发的话，本套件只能断言"等于 collect_status 的输出"，
   测不出任何接口形状的约定；重排之后每一段都能单独断言。
"""

from application import status_manager as SM

__all__ = ["get_status", "WATCH_KEYS", "PORTAL_KEYS", "SERVICE_KEYS"]

#: 从 `report["service"]` 里搬进 `watch` 段的键（守望自己的状态）
WATCH_KEYS = ("watch_running", "watch_text", "watch_pid", "watch_phase",
              "watch_last_tick", "watch_stale")

#: 从 `report["auth"]` 里搬进 `portal` 段的键
PORTAL_KEYS = ("portal", "portal_text", "portal_base", "portal_has_params")

#: `report["service"]` 里**属于 service 段**（即不是守望的）的键
SERVICE_KEYS = ("db_ok", "db_path", "db_events", "db_text",
                "autostart_mode", "autostart_ok", "autostart_text")


def get_status(query=None, body=None, client=None):
    """返回 `{network, portal, service, watch, health, meta}`。

    `?deep=0` 走浅探测（零网络请求、零 netsh/PowerShell）—— 界面首屏用；
    默认深探测（会阻塞数秒，**调用方必须放后台**）。
    """
    query = query or {}
    deep = str(query.get("deep", "1")).strip().lower() not in ("0", "false", "no", "off")
    report = SM.collect_status(deep=deep)

    auth = report.get("auth") or {}
    svc = report.get("service") or {}

    watch = {k: svc.get(k) for k in WATCH_KEYS}
    portal = {k: auth.get(k) for k in PORTAL_KEYS}
    # 认证侧剩下的（OCR / 最近登录 / 上次结果）归 service 段：
    # 对调用方而言"OCR 能不能用""上次登录结果"都属于"这套东西正不正常"，
    # 跟"服务有没有配好自启"是同一类问题。
    service = {k: svc.get(k) for k in SERVICE_KEYS}
    service.update({
        "last_login": auth.get("last_login"),
        "last_login_at": auth.get("last_login_at"),
        "login_count": auth.get("login_count"),
        "last_result": auth.get("last_result"),
        "last_result_text": auth.get("last_result_text"),
        "last_error": auth.get("last_error"),
        "ocr_ok": auth.get("ocr_ok"),
        "ocr_detail": auth.get("ocr_detail"),
        "ocr_text": auth.get("ocr_text"),
    })

    bad = SM.status_health(report)
    return {
        "ok": not bad,
        "network": report.get("network") or {},
        "portal": portal,
        "service": service,
        "watch": watch,
        "health": {"ok": not bad, "bad_items": bad},
        "meta": {
            "deep": bool(report.get("deep")),
            "generated_at": report.get("generated_at", ""),
            "source_ip": report.get("source_ip", ""),
        },
    }
