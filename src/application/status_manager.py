# -*- coding: utf-8 -*-
"""application/status_manager.py — **统一状态查询**（Phase 1 新增的应用层）。

## 职责（用户规格）

统一三组状态的取数与口径，CLI / 未来 UI 都只认这里：

    collect_status(deep)    → 嵌套 dict：network / auth / service 三段
    render_status_text()    → 三组十项的人可读树（--status 打印的就是它）
    status_health()         → 基础是否就绪（只认服务段 + OCR）
    STATUS_ITEMS            → 三组十项清单（唯一真相，ui/contract.py 与它对齐）

实现自 `cli/status.py` 原样迁入（2026-10-02 Phase 1，逻辑未改一字）；
`cli/status.py` 降级为兼容再导出，`--status` / `static_audit` / `status_unit`
零改动可用。

## 取数边界（分层裁定）

模块级依赖 core / database / network / portal / **service** —— service 的两条取数
（watch_status / autostart_status）是用户规格明确要聚合的三组之一，且方向单向无环
（service.watch → application.watch_manager → …，无人回头 import status_manager）。
⚠ 因此本模块是 application 层**唯一**允许 import service 的模块；勿在此引 cli/ui。
"""

import time
import unicodedata

from core.constants import RESULT_TEXT
# 2026-10-02 Phase 2：状态与库诊断一律经 database/repository.py（唯一数据网关）。
# 上层**不再**直接 import database.store / database.sqlite_store ——
# 名字（load_state / db_status）与迁移前逐字相同，验收桩与属性广播均不受影响。
from database.repository import db_status, drift_status, load_state
from network.health import (HEALTH_ONLINE, WIFI_CONNECTED, WIFI_DISCONNECTED,
                            WIFI_UNKNOWN, diagnose)
from network.iface import default_gateway, local_ip
from portal.captcha import ocr_status
from portal.probe import portal_state
# service 取数必须**模块级**导入：验收桩（SM.watch_status = … / 广播）只能替换
# 「本模块 __dict__ 里的名字」；函数内延迟导入会在调用时绕过桩直连真身。
from service.servicectl import autostart_status
from service.watch import watch_status

__all__ = ["STATUS_ITEMS", "WIFI_TEXT", "collect_status", "render_status_text",
           "status_health"]

#: 无线网卡状态码 → 中文（判定出处：`network/health.py::wifi_status`）
WIFI_TEXT = {
    WIFI_CONNECTED: "已连接",
    WIFI_DISCONNECTED: "未连接（网卡没连上）",
    WIFI_UNKNOWN: "读不到（未知）",
    "": "未检测",
}

#: 三组十项：`(组键, 组标题, ((显示名, report 里的取值路径), ...))`。
#: ⚠ 这份表是**唯一真相**：`ui/contract.py::STATUS_GROUPS` 与它逐项对齐，
#: `tests/harness/static_audit.py` 会核对（键、标题、显示名、顺序全都要一致）。
STATUS_ITEMS = (
    ("network", "网络", (
        ("WiFi", "network.wifi_text"),
        ("SSID", "network.ssid"),
        ("IP", "network.ip"),
        ("网关", "network.gateway_text"),
    )),
    ("auth", "认证", (
        ("门户状态", "auth.portal_text"),
        ("最近登录", "auth.last_login"),
        ("OCR状态", "auth.ocr_text"),
    )),
    ("service", "服务", (
        ("Watch运行状态", "service.watch_text"),
        ("数据库状态", "service.db_text"),
        ("自动启动状态", "service.autostart_text"),
    )),
)


def _dig(report, path):
    """按 `"network.ssid"` 这样的路径取值；取不到返回空串（**不抛**）。"""
    cur = report
    for part in str(path).split("."):
        if not isinstance(cur, dict) or part not in cur:
            return ""
        cur = cur[part]
    return cur


def _dw(text):
    """字符串的**终端显示宽度**（CJK 全角算 2 列）—— 只用于对齐，不追求 Unicode 完备。

    用 `len()` 对齐中文列会歪：`"网关"` 是 2 个字符却占 4 列，`"Watch运行状态"`
    在 cmd 里比 `len()` 算出来的宽。宁可这里多几行，也不要交付时看到一列参差的输出。
    """
    wide = 0
    for ch in str(text):
        wide += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return wide


def _int(value):
    """把历史数据里的字符串/浮点数字安全转成 int（错误数据见过的类型不止一种）。"""
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _collect_network(report, deep, source_ip):
    net = report["network"]
    health = None
    if deep:
        health = diagnose(source_ip=source_ip)
        net["wifi"] = health.wifi_state or WIFI_UNKNOWN
        net["ssid"] = health.ssid or "读不到"
        net["ip"] = health.ip or "无"
        net["dns"] = {True: "通", False: "不通"}.get(health.dns_ok, "未测")
        net["https"] = {True: "通", False: "不通"}.get(health.https_ok, "未测")
        net["online"] = health.verdict == HEALTH_ONLINE
        net["verdict"] = health.verdict
        net["detail"] = health.detail
    else:
        net["wifi"] = ""
        net["ssid"] = "未检测"
        net["ip"] = local_ip() or "无"
        net["dns"] = "未测"
        net["https"] = "未测"
        net["online"] = None
        net["verdict"] = ""
        net["detail"] = ""
    net["wifi_text"] = WIFI_TEXT.get(net["wifi"], net["wifi"])
    # 网关走纯 ctypes，深浅两种模式都拿得到（不起子进程、不发请求）
    gw = default_gateway(source_ip)
    net["gateway"] = gw
    net["gateway_text"] = gw or "读不到"
    return health


def _collect_auth(report, deep, source_ip, health):
    auth = report["auth"]
    st = load_state() or {}
    last_at = str(st.get("last_login_ok") or "").strip()
    count = _int(st.get("login_count"))
    last_result = str(st.get("last_result") or "").strip()
    auth["last_login_at"] = last_at
    auth["login_count"] = count
    auth["last_result"] = last_result
    auth["last_result_text"] = RESULT_TEXT.get(last_result, last_result or "无记录")
    auth["last_error"] = str(st.get("last_error") or "")
    if last_at:
        auth["last_login"] = "%s（累计自动认证 %d 次；上次：%s）" % (
            last_at, count, auth["last_result_text"])
    else:
        auth["last_login"] = "无成功记录（累计 %d 次；上次：%s）" % (
            count, auth["last_result_text"])

    if deep:
        ps = portal_state(source_ip=source_ip, health=health)
    else:
        ps = {"state": "unknown", "text": "未检测（浅探测没发门户请求）",
              "portal_base": "", "has_params": False, "probe_ms": None}
    auth["portal"] = ps["state"]
    auth["portal_text"] = ps["text"]
    auth["portal_base"] = ps["portal_base"]
    auth["portal_has_params"] = ps["has_params"]
    # 2026-10-06 Phase 2-A：把门户探测耗时**透传出去**给 collect_status。
    # ⚠ 这里**不直接写 `report["network"]`** —— network 段是 `_collect_network`
    #   的地盘，跨段写入会让"谁写哪个键"说不清。用返回值交给 collect_status 落位。
    # 用 `.get()` 而非 `ps["probe_ms"]`：探测未发生/外部复用结果时该键语义就是
    #   "未测量" ⇒ None，缺键与 None 在这里**同义**（与 API 侧的 null 表示一致）。
    probe_ms = ps.get("probe_ms")

    ocr = ocr_status()
    auth["ocr_ok"] = bool(ocr["ok"])
    auth["ocr_detail"] = ocr["detail"]
    auth["ocr_exe"] = ocr["exe"]
    auth["ocr_level"] = ocr["level"]
    if ocr["ok"]:
        auth["ocr_text"] = "可用 —— %s" % ocr["detail"]
    else:
        auth["ocr_text"] = "不可用 —— %s" % ocr["detail"]
    # 返回值 = 门户探测耗时（口径 B，毫秒；未探测为 None）。
    # 名字叫 `_collect_auth` 却把耗时交给调用方写进 network 段 —— 看着别扭，
    # 但**门户探测确实发生在这里**（`portal_state` 的调用点），而该耗时的归属
    # 是 `network.probe_ms`（ADR v1.1 §5.2 / D-8）。与其跨段写 `report["network"]`，
    # 不如把值交出去、由 `collect_status` 统一落位（它是唯一知道段结构的地方）。
    return probe_ms


def _collect_service(report, verify_cmdline):
    svc = report["service"]
    w = watch_status(verify_cmdline=verify_cmdline)
    svc["watch_running"] = w["running"]
    svc["watch_text"] = w["text"]
    svc["watch_pid"] = w["pid"]
    svc["watch_phase"] = w["phase"]
    svc["watch_last_tick"] = w["last_tick"]
    svc["watch_stale"] = w["stale"]

    db = db_status()
    svc["db_ok"] = bool(db.get("ok"))
    svc["db_path"] = db.get("path", "")
    svc["db_events"] = _int(db.get("events"))
    if db.get("ok"):
        size = db.get("size")
        svc["db_text"] = "正常（%d 条事件记录%s）" % (
            svc["db_events"],
            "，%.0f KB" % (size / 1024.0) if isinstance(size, int) and size else "")
        if db.get("recovered"):
            svc["db_text"] += " —— 本次从损坏中自愈并重建"
    else:
        svc["db_text"] = "异常：%s" % (db.get("error") or "打不开")

    # ⚠ 2026-10-03：把**双写漂移**结论接进来（F5 换了 5 步才换来这个诊断能力，
    #   但 `drift_status()` 此前**零生产调用** ⇒ 用户根本看不到它）。
    #   做法是**追加进现有 `db_text` 字符串**，**不新增 StatusDTO 字段** ——
    #   新增字段会连带触发 `contract_check` 缺键、`static_audit` 的
    #   `api_contract_matches_backend`、以及 `status_unit` 里硬编码的 EXPECTED，
    #   三处门禁都要同步；拼字符串则**零门禁影响**，用户看到的结论一样。
    #   ⚠ `consistent` 是**三态**（True / False / None）：None = 还没法判（如库文件
    #   尚未建立），**不能当成"不一致"** —— 那会误报。
    try:
        _dr = drift_status()
    except Exception as e:                # noqa: BLE001 —— 诊断不该让状态页整个挂掉
        svc["db_text"] += "；⚠ 漂移诊断不可用（%s）" % (str(e)[:40] or e.__class__.__name__)
    else:
        if _dr.get("ok"):
            _c = _dr.get("consistent")
            if _c is True:
                svc["db_text"] += "；state.json 与 campus.db **一致**"
            elif _c is False:
                svc["db_text"] += "；⚠ **两侧不一致**（%s）" % (
                    (_dr.get("detail") or "有人绕过数据网关直接改了文件")[:60])
            else:
                svc["db_text"] += "；漂移**暂无法判定**（%s）" % (
                    (_dr.get("detail") or "尚未建立")[:50])
        else:
            svc["db_text"] += "；漂移诊断不可用（%s）" % (
                (_dr.get("detail") or "读不到")[:50])

    auto = autostart_status()
    svc["autostart_mode"] = auto["mode"]
    svc["autostart_ok"] = bool(auto["ok"])
    svc["autostart_text"] = auto["text"]
    return svc


def collect_status(deep=True, source_ip=None, verify_watch_cmdline=None):
    """汇总一份运行状态（嵌套 dict；结构见模块 docstring）。

    - `deep=False`：**零网络请求、零 netsh/PowerShell**，只读本地（界面首屏用）。
    - `source_ip`：多网卡时指定出口 IP；透传给探测与网关查询。
    - `verify_watch_cmdline=False`：跳过"这个 PID 真的是守望吗"的命令行核对
      （要起一个 PowerShell 约 0.5 秒）。浅探测会**默认**跳过它（`None` → 跟 `deep` 走：
      深探测核对、浅探测跳过），免得首屏被一次 PowerShell 拉起卡住。
    """
    deep = True if deep is None else bool(deep)
    if verify_watch_cmdline is None:
        verify_cmdline = bool(deep)
    else:
        verify_cmdline = bool(verify_watch_cmdline)
    report = {"deep": deep, "source_ip": source_ip or "",
              "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
              "network": {}, "auth": {}, "service": {}}
    health = _collect_network(report, deep, source_ip)
    # 2026-10-06 Phase 2-A：`network.probe_ms` = 口径 B（门户探测耗时，毫秒）。
    # 值来自 `_collect_auth`（门户探测发生在那边）；**未探测时为 None，不是 0** ——
    # 浅探测零网络请求、深探测也可能因 health 短路而不发门户请求，
    # 两种情况都必须如实是 null（0 会与"测得极快"混淆）。
    report["network"]["probe_ms"] = _collect_auth(report, deep, source_ip, health)
    _collect_service(report, verify_cmdline)
    return report


def status_health(report):
    """基础是否就绪 —— **只看服务段 + OCR**（网络/认证段不参与）。

    网络 / 认证段是"现在什么状况"的如实描述：`auth-maybe-lost` 是"该去认证了"的
    正常状态，把它算成故障会让界面常亮红灯，真正的问题（守望没跑 / 库坏了 /
    没配自启）反而被淹没。返回"异常项说明"列表，空列表 = 全部就绪。
    """
    bad = []
    svc, auth = report.get("service") or {}, report.get("auth") or {}
    if not svc.get("watch_running"):
        bad.append("守望未运行：%s" % (svc.get("watch_text") or "未知"))
    if not svc.get("db_ok"):
        bad.append("状态库异常：%s" % (svc.get("db_text") or "未知"))
    if not svc.get("autostart_ok"):
        bad.append("开机自启未就绪：%s" % (svc.get("autostart_text") or "未知"))
    if not auth.get("ocr_ok"):
        bad.append("验证码识别不可用：%s" % (auth.get("ocr_detail") or "未知"))
    return bad


def render_status_text(report=None, **kwargs):
    """把 report 渲染成三段树（与用户给的表一一对应）。`report=None` 时自己取一份。"""
    if report is None:
        report = collect_status(**kwargs)
    lines = ["运行状态（%s%s）" % (report.get("generated_at") or "",
                                  "，含网络探测" if report.get("deep")
                                  else "，未做网络探测")]
    for _gkey, title, items in STATUS_ITEMS:
        lines.append("%s：" % title)
        width = max(_dw(label) for label, _path in items)
        for label, path in items:
            value = _dig(report, path)
            text = str(value).strip() if value not in (None, "") else "—"
            lines.append("  - %s%s : %s"
                         % (label, " " * (width - _dw(label)), text))
    return "\n".join(lines)
