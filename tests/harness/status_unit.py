# -*- coding: utf-8 -*-
"""运行状态汇总（网络 / 认证 / 服务 三组十项）离线验收。

分六组：

  S1 取值表       `STATUS_ITEMS` 必须**逐字**等于用户给的表（组序 / 标题 / 显示名 / 取值路径）。
                 它是界面与 `--status` 的**唯一真相**，漂移就出双份实现。
  S2 浅探测结构   `collect_status(deep=False)` 不打桩也跑得通；`STATUS_ITEMS` 里每条路径
                 都能从 report 解出**非空**值（"未检测"也是值，不是空）。
  S3 渲染        `render_status_text` 必须含三组标题 + 十个显示名（顺序无关）。
  S4 健康判据     `status_health` 仅在「守望没跑 / 库坏 / 没自启 / OCR 不可用」时报异常；
                 网络/认证段**不参与**（待认证是正常态，不该红）。
  S5 深探测       `collect_status(deep=True)` 在 `diagnose`/`portal_state` 打桩下，
                 把探测结果正确落进 network / auth 段。
  S6 契约对齐     `ui/contract.py::STATUS_GROUPS` 与 `STATUS_ITEMS` 的（组/标题/显示名/顺序）
                 必须一致 —— 界面按契约渲染，两边漂移界面就会取错值。

全程离线：取数函数（local_ip / default_gateway / load_state / ocr_status /
watch_status / db_status / autostart_status / diagnose / portal_state）全部打桩，
不联网、不写生产文件。

用法：.venv\\Scripts\\python.exe -B tests\\harness\\status_unit.py
"""
import os
import sys

HARNESS = os.path.dirname(os.path.abspath(__file__))
PROD = os.path.dirname(os.path.dirname(HARNESS))
sys.path.insert(0, HARNESS)

CASES = []


def case(cid, title, ok, detail=""):
    CASES.append({"id": cid, "title": title, "ok": bool(ok), "detail": detail})
    print("[%s] %-6s %s\n        -> %s" % ("PASS" if ok else "FAIL", cid, title, detail))


# ---- 用户给的「三组十项」——唯一期望（2026-10-01）----
EXPECTED = (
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


class _FakeHealth:
    """替身：`diagnose` 返回的网络体检对象（只用到被读的属性）。"""
    wifi_state = "connected"
    ssid = "TestSSID"
    ip = "10.0.0.5"
    dns_ok = True
    https_ok = True
    verdict = "online"
    detail = ""


#: 2026-10-06 Phase 2-A：桩注入的"门户探测耗时"（口径 B，毫秒）。
#: 刻意用一个**可辨认的非零值**，这样 S5.4 能区分"接线真的通了"与"两边恰好都是
#: 默认值"（若都写 0，断言恒真 —— 那正是本项目明令避免的"装饰性断言"）。
STUB_PROBE_MS = 137


def _install_stubs(CS, deep=False):
    """把 `cli.status` 模块内的取数函数换成确定值；返回还原函数。"""
    saved = {}
    for name, val in (
        ("local_ip", lambda: "10.0.0.5"),
        ("default_gateway", lambda _src=None: "10.0.0.1"),
        ("load_state", lambda: {"last_login_ok": "2026-10-01 12:00:00",
                                 "login_count": 7, "last_result": "ok",
                                 "last_error": ""}),
        ("ocr_status", lambda: {"ok": True, "detail": "test", "exe": "", "level": "bundled"}),
        ("watch_status", lambda verify_cmdline=None: {
            "running": True, "text": "运行中", "pid": 123, "phase": "IDLE",
            "last_tick": 0, "stale": False}),
        ("db_status", lambda: {"ok": True, "path": "x", "events": 20,
                                "size": 40960, "recovered": False, "error": ""}),
        # ⚠ 2026-10-03：状态页开始展示**双写漂移**结论（`drift_status` 接进 `db_text`）。
        #   桩里**必须**有它，否则这一项会走真实函数去读沙箱的 state.json/campus.db
        #   ⇒ 结果随数据变化，且测试意图被掩盖。
        ("drift_status", lambda: {"ok": True, "consistent": True,
                                   "source": "json", "json_ok": True,
                                   "json_digest": "a" * 16, "db_digest": "b" * 16,
                                   "db_rows": 20, "detail": ""}),
        ("autostart_status", lambda: {"ok": True, "mode": "task", "text": "计划任务"}),
    ):
        saved[name] = getattr(CS, name, None)
        setattr(CS, name, val)
    if deep:
        saved["diagnose"] = getattr(CS, "diagnose", None)
        saved["portal_state"] = getattr(CS, "portal_state", None)
        setattr(CS, "diagnose", lambda source_ip=None: _FakeHealth())
        # ⚠ 桩必须**照抄真实签名与返回形状**（真签名是
        #   `portal_state(source_ip=None, probe=None, health=None)`，返回 dict 五个键）。
        #   2026-10-06 Phase 2-A 新增第五个键 `probe_ms` —— 少了它，
        #   生产侧的"接出探测耗时"这条路径在测试里**永远是 None**，
        #   看不出是否真的接通（本项目对这种"掩盖错误的桩"有明确教训）。
        setattr(CS, "portal_state",
                lambda source_ip=None, probe=None, health=None: {
                    "state": "online", "text": "已在线",
                    "portal_base": "", "has_params": False,
                    "probe_ms": STUB_PROBE_MS})
    return saved


def _restore(CS, saved):
    for name, val in saved.items():
        if val is None:
            continue
        setattr(CS, name, val)


def main():
    import sandbox_util as SB
    SB.prepare()
    SB.load()                       # 把沙箱 src 加进 sys.path，才能 import cli/ui
    import cli.status as CS
    import application.status_manager as SM   # Phase 1：实现的家；桩打在这里
    import ui.contract as C

    # ================= S1 STATUS_ITEMS 必须等于用户给的表 =================
    case("S1.1", "STATUS_ITEMS 组序与标题 = 网络/认证/服务",
         [g[0] for g in CS.STATUS_ITEMS] == ["network", "auth", "service"]
         and [g[1] for g in CS.STATUS_ITEMS] == ["网络", "认证", "服务"],
         "%s" % [g[1] for g in CS.STATUS_ITEMS])
    flat = [(label, path) for _g, _t, items in CS.STATUS_ITEMS for label, path in items]
    exp_flat = [(label, path) for _g, _t, items in EXPECTED for label, path in items]
    case("S1.2", "STATUS_ITEMS 十个显示名与取值路径逐字等于用户表（4+3+3=10）",
         flat == exp_flat, "实际 %d 项 vs 期望 %d 项" % (len(flat), len(exp_flat)))

    # ================= S2 浅探测结构完整，路径全部可解 =================
    case("S2.0", "cli/status.py 是兼容再导出（collect_status 与 status_manager 同一实现）",
         CS.collect_status is SM.collect_status and CS.STATUS_ITEMS is SM.STATUS_ITEMS
         and CS.status_health is SM.status_health,
         "兼容包装成立")
    saved = _install_stubs(SM, deep=False)
    try:
        rep = CS.collect_status(deep=False)
        case("S2.1", "collect_status(deep=False) 返回三段 network/auth/service",
             all(k in rep for k in ("network", "auth", "service")),
             "keys=%s" % sorted(rep.keys()))
        missing = []
        for _g, _t, items in CS.STATUS_ITEMS:
            for label, path in items:
                val = CS._dig(rep, path)
                if val in (None, ""):
                    missing.append("%s(%s)" % (label, path))
        case("S2.2", "浅探测下 STATUS_ITEMS 每条路径都解出非空值（'未检测'也算值）",
             not missing, "缺失：%s" % (missing or "无"))
        case("S2.3", "浅探测不发起网络：network.online 为 None 且 verdict 为空",
             rep["network"].get("online") is None and rep["network"].get("verdict") == "",
             "online=%r verdict=%r" % (rep["network"].get("online"),
                                       rep["network"].get("verdict")))
        # 2026-10-06 Phase 2-A：浅探测**零网络请求** ⇒ 门户探测耗时必须是 null，
        # 而不是 0（0 与"测得极快"无法区分）。
        case("S2.4", "浅探测：network.probe_ms 键**存在**且为 None（未探测≠0）",
             "probe_ms" in rep["network"] and rep["network"]["probe_ms"] is None,
             "probe_ms=%r（键在=%s）" % (rep["network"].get("probe_ms"),
                                        "probe_ms" in rep["network"]))
    finally:
        _restore(SM, saved)

    # ================= S3 渲染包含三组标题 + 十个显示名 =================
    saved = _install_stubs(SM, deep=False)
    try:
        text = CS.render_status_text(CS.collect_status(deep=False))
        titles_ok = all(t in text for t in ("网络：", "认证：", "服务："))
        names_ok = all(lbl in text for _g, _t, items in EXPECTED
                       for lbl in [it[0] for it in items])
        case("S3.1", "render_status_text 含三组标题",
             titles_ok, "缺失标题" if not titles_ok else "无")
        case("S3.2", "render_status_text 含十个显示名",
             names_ok, "缺失显示名" if not names_ok else "无")
    finally:
        _restore(SM, saved)

    # ================= S4 健康判据：只认服务段 + OCR =================
    saved = _install_stubs(SM, deep=False)
    try:
        rep_ok = CS.collect_status(deep=False)
        healthy = CS.status_health(rep_ok)
        case("S4.1", "全部就绪时 status_health 返回空列表（不含网络/认证段）",
             healthy == [], "异常项：%s" % (healthy or "无"))

        # 把四项服务指标逐一打坏（Phase 1：实现在 SM，桩必须打在 SM 的名字上）
        SM.watch_status = lambda verify_cmdline=None: {
            "running": False, "text": "未运行", "pid": 0, "phase": "",
            "last_tick": 0, "stale": False}
        SM.db_status = lambda: {"ok": False, "path": "x", "events": 0,
                                "size": 0, "recovered": False, "error": "打不开"}
        SM.autostart_status = lambda: {"ok": False, "mode": "none", "text": "未配置"}
        SM.ocr_status = lambda: {"ok": False, "detail": "缺 ddddocr", "exe": "", "level": ""}
        rep_bad = CS.collect_status(deep=False)
        bad = CS.status_health(rep_bad)
        case("S4.2", "守望/库/自启/OCR 全坏时 status_health 报满 4 项",
             len(bad) == 4, "实际 %d 项：%s" % (len(bad), bad))
        case("S4.3", "坏项说明分别点名 守望/库/自启/验证码",
             all(k in " ".join(bad) for k in ("守望", "库", "自启", "验证码")),
             "%s" % bad)
    finally:
        _restore(SM, saved)

    # ================= S5 深探测：探测结果正确落位 =================
    saved = _install_stubs(SM, deep=True)
    try:
        rep = CS.collect_status(deep=True)
        nt = rep["network"]
        case("S5.1", "深探测：network.wifi_text=已连接 / ssid=TestSSID / ip=10.0.0.5",
             nt["wifi_text"] == "已连接" and nt["ssid"] == "TestSSID" and nt["ip"] == "10.0.0.5",
             "wifi=%r ssid=%r ip=%r" % (nt["wifi_text"], nt["ssid"], nt["ip"]))
        case("S5.2", "深探测：network.online=True（verdict=online）",
             nt["online"] is True and nt["verdict"] == "online",
             "online=%r verdict=%r" % (nt["online"], nt["verdict"]))
        case("S5.3", "深探测：auth.portal_text=已在线（deep 真发门户请求）",
             rep["auth"]["portal_text"] == "已在线",
             "portal_text=%r" % rep["auth"]["portal_text"])
        # 2026-10-06 Phase 2-A：**端到端接线**验证 —— 深探测里门户探测确实发生，
        # 它的耗时必须**落进 network 段**（不是留在 auth 里、也不是丢掉）。
        # 用桩注入一个可辨认的值，能区分"真的接通了"与"恰好都是默认值"。
        case("S5.4", "深探测：network.probe_ms == 门户探测耗时（口径 B 接线端到端）",
             nt.get("probe_ms") == STUB_PROBE_MS,
             "probe_ms=%r（桩值 %d）" % (nt.get("probe_ms"), STUB_PROBE_MS))
    finally:
        _restore(SM, saved)

    # ================= S6 契约对齐：ui/contract.py ↔ STATUS_ITEMS =================
    def flatten_groups(groups):
        out = []
        for g in groups:
            for it in g.items:
                out.append((g.key, g.title, it.label, it.key))
        return out

    flat_grp = flatten_groups(C.STATUS_GROUPS)
    flat_exp = []
    for gkey, gtitle, items in EXPECTED:
        for label, path in items:
            flat_exp.append((gkey, gtitle, label, path))
    case("S6.1", "契约 STATUS_GROUPS 与 STATUS_ITEMS 的(组/标题/显示名/路径)逐条一致",
         flat_grp == flat_exp,
         "契约 %d 项 vs 后端 %d 项" % (len(flat_grp), len(flat_exp)))

    # ================= S7 计划任务目标校验（2026-10-01 全面验收补） =================
    # 教训：任务文件在 ≠ 任务能跑。目录重组后旧任务指着不存在的 autologin.py，
    # 旧版 autostart_status 一律报 ok=True —— 状态页对坏任务报绿就是骗人。
    import tempfile
    import service.servicectl as SC

    saved_sc = {"status": SC.status, "task_status": SC.task_status}
    try:
        SC.status = lambda name=None: {"installed": False, "start_type": None,
                                       "state_text": None}
        SC.task_status = lambda name=None: {
            "installed": True, "name": "X", "path": "x",
            "script": r"E:\gone\autologin.py", "script_exists": False,
            "target_missing": True}
        a = SC.autostart_status()
        case("S7.1", "任务指向的脚本不存在 → autostart_status 必须 ok=False",
             a["mode"] == "task" and a["ok"] is False,
             "ok=%r text=%s" % (a["ok"], a["text"]))
        case("S7.2", "坏任务的说明要点名『脚本不存在』并给出处置建议",
             "不存在" in a["text"] and "安装" in a["text"], "%s" % a["text"])

        SC.task_status = lambda name=None: {
            "installed": True, "name": "X", "path": "x",
            "script": r"E:\ok\autologin.py", "script_exists": True,
            "target_missing": False}
        a2 = SC.autostart_status()
        case("S7.3", "任务目标存在 → 照旧 ok=True（不误伤好任务）",
             a2["ok"] is True, "ok=%r text=%s" % (a2["ok"], a2["text"]))

        # _task_script_target：合成 UTF-16 XML 验证抠路径；乱码文件必须返回 None
        tmp = tempfile.mkdtemp(prefix="calogin-status-")
        xml = os.path.join(tmp, "t1")
        with open(xml, "wb") as fh:
            fh.write(('<Task><Actions><Action><Command>"C:\\py\\pythonw.exe"</Command>'
                      '<Arguments>"E:\\proj\\autologin.py" --watch</Arguments>'
                      '</Action></Actions></Task>').encode("utf-16"))
        got = SC._task_script_target(xml)
        case("S7.4", "UTF-16 任务 XML 抠出 <Arguments> 里的 .py 目标（解释器不算）",
             got == r"E:\proj\autologin.py", "got=%r" % got)
        xml2 = os.path.join(tmp, "t2")
        with open(xml2, "wb") as fh:
            fh.write(b"\xff\xfe garbage not xml")
        case("S7.5", "读不出标签的文件 → None（不作判定，绝不误报坏）",
             SC._task_script_target(xml2) is None, "got=%r" % SC._task_script_target(xml2))
    finally:
        SC.status = saved_sc["status"]
        SC.task_status = saved_sc["task_status"]

    # ============ S8：双写漂移接进状态页（2026-10-03 新增）============
    # 起因：`drift_status()` 此前**零生产调用** ⇒ F5 换来的诊断能力用户完全看不到。
    # 现在把它拼进现有 `db_text`（**不新增 DTO 字段**，避免连带触发三处门禁）。
    def _db_text_with(drift_ret):
        saved = _install_stubs(SM, deep=False)
        SM.drift_status = lambda: drift_ret
        # `_collect_service(report, verify_cmdline)` 是**就地改** `report["service"]`，
        # 所以每次给它一个全新的最小 report——不能复用同一个 dict（会互相污染）。
        rep = {"service": {}}
        try:
            SM._collect_service(rep, None)
            return (rep["service"] or {}).get("db_text", "")
        finally:
            for _k, _v in saved.items():
                setattr(SM, _k, _v)

    _t_ok = _db_text_with({"ok": True, "consistent": True, "detail": ""})
    case("S8.1", "漂移一致 → db_text 明确说「**一致**」（这条诊断此前对用户不可见）",
         "**一致**" in _t_ok, "db_text=%r" % _t_ok)

    _t_bad = _db_text_with({"ok": True, "consistent": False,
                            "detail": "标量键 login_count 不一致"})
    case("S8.2", "漂移不一致 → db_text 用⚠ 点名并带出detail（能据此判断严重程度）",
         "⚠" in _t_bad and "不一致" in _t_bad and "login_count" in _t_bad,
         "db_text=%r" % _t_bad)

    # ⚠ `consistent` 是**三态**：None = 还没法判（如库文件尚未建立）。
    #   把它当成"不一致"会**误报**，这是本条存在的理由。
    _t_none = _db_text_with({"ok": True, "consistent": None,
                              "detail": "库文件不存在（首次 save_state / ensure_ready 才会建）"})
    case("S8.3", "consistent=None（**尚未判定**）不得当成「不一致」误报"
                 "（三态里的第三态，最容易被当成 False 处理）",
         "不一致" not in _t_none and "无法判定" in _t_none,
         "db_text=%r" % _t_none)

    def _boom():
        raise RuntimeError("模拟 drift_status 抛异常")

    saved = _install_stubs(SM, deep=False)
    SM.drift_status = _boom
    _rep_exc = {"service": {}}
    try:
        SM._collect_service(_rep_exc, None)
        _t_exc = (_rep_exc["service"] or {}).get("db_text", "")
    finally:
        for _k, _v in saved.items():
            setattr(SM, _k, _v)
    case("S8.4", "漂移诊断抛异常时**不让状态页整个挂掉**（诊断不该拖垮主流程）",
         bool(_t_exc) and "漂移诊断不可用" in _t_exc, "db_text=%r" % _t_exc)

    # ================= 小结 =================
    failed = [c for c in CASES if not c["ok"]]
    print("\n" + "=" * 70)
    print("status_unit 小结：%d/%d 通过%s"
          % (len(CASES) - len(failed), len(CASES),
             "" if not failed else "；失败：" + ", ".join(c["id"] for c in failed)))
    print("=" * 70)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
