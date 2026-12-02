# -*- coding: utf-8 -*-
"""localhost HTTP API（Phase 4）验收。

分六组：

  A1 路由表      四个端点齐、method+path **精确匹配**、未注册路径 404、
                 路径存在但方法不对 405（而不是含糊的 404）。
  A2 分层红线    `api/` 全部模块只 import application / core，
                 不得直连 portal / database / network（AST 扫，与 static_audit 同判据）。
  A3 安全边界    只监听 127.0.0.1 · 端口自动选 · 拒绝非回环 host ·
                 Origin / Sec-Fetch-Site 校验 · 请求体上限 · 错误体不回显异常文本。
  A4 端点行为    真起一个服务打真请求：/api/status 四段齐全 · /api/config 不含凭据 ·
                 /api/logs 只读且有行数硬顶 · /api/login 走 application 编排。
  A5 兼容性      `--api` 不抢 WATCH_MUTEX（可与守望并存）· 退出码语义与 CLI 一致 ·
                 `--api` 与其它命令互不影响。
  A6 零副作用    整套验收全程不写生产 `data/`；`/api/config` 响应体**逐字**不含
                 口令、密文、账号。
  A7 台账只读    `/api/history`（V4 新增）：默认/夹取/回落 · 游标翻页不重不漏 ·
                 最新在前 · 空表与缺库 · 参数畸形不报错 · **extra 绝不外泄** ·
                 读前后库指纹一致。

真起 HTTP 服务（`ThreadingHTTPServer` + 真 socket），但只连 127.0.0.1、
全部打桩取数，不联网、不碰生产数据。

用法：.venv\\Scripts\\python.exe -B tests\\harness\\api_unit.py
"""
import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

HARNESS = os.path.dirname(os.path.abspath(__file__))
PROD = os.path.dirname(os.path.dirname(HARNESS))
sys.path.insert(0, HARNESS)
sys.path.insert(0, os.path.join(PROD, "src"))

import sandbox_util as SB          # noqa: E402

CASES = []


def case(cid, title, ok, detail=""):
    CASES.append({"id": cid, "title": title, "ok": bool(ok), "detail": str(detail)})
    print("[%s] %-6s %s\n        -> %s" % ("PASS" if ok else "FAIL", cid, title, detail))


#: 端点唯一期望（A4 的 `/api/` 自述与路由表做**等值**核对 → 加端点必须同步这里）。
#: 前四条是 Phase 4 规格；`/api/history` 是 V4 的唯一新增能力（只读台账）。
EXPECTED_ROUTES = {
    ("GET", "/api/status"), ("POST", "/api/login"),
    ("GET", "/api/logs"), ("GET", "/api/config"),
    ("GET", "/api/history"),
}
#: /api/status 必须返回的顶层段
EXPECTED_STATUS_KEYS = {"network", "portal", "service", "watch"}

#: 2026-10-06 Phase 2-A：`network` 段**既有**字段的键名与类型。
#:
#: 用途只有一个 —— 证明"新增 `probe_ms` 没有动任何旧字段"（老 UI 无感）。
#: 刻意只列**类型**而不列值：值是环境相关的（浅探测下 `online` 就是 null）。
#: ⚠ 这些字段一旦要改名/改类型，就是破坏性变更（ADR v1.1 §6.3）——
#: 这条断言会在那一刻报红，提醒必须升契约版本。
EXPECTED_NETWORK_OLD_FIELDS = {
    "wifi_text": str, "ssid": str, "ip": str, "dns": str, "https": str,
    "gateway_text": str, "verdict": str, "gateway": str, "wifi": str, "detail": str,
}

#: 2026-10-06 Phase 1：自述体必须**兑现**的契约版本号。
#:
#: ⚠ 这个字面量是**刻意的第二份**（测试侧独立期望值），不与实现共用来源。
#: 若直接拿 `ui/contract.py` 的常量去比响应体，那就是"实现给什么就通过什么"的
#: 同义反复 —— 本项目对"恒真装饰"的门禁态度是明确的（见 assertion 相关约定）。
#: 版本号按契约约定**只在破坏性变更时 +1**，那是一次**刻意事件**：真要升版时，
#: 契约声明 + 这一行 + 前端的最低兼容声明，三处都得有人动 —— 摩擦本身就是目的。
EXPECTED_CONTRACT_VERSION = 1

#: 自述体除 `contract_version` 外**必须逐字保留**的旧字段与类型。
#: 判据是"键名 + 类型"，因为老 UI 的握手只读 `name` / `prefix`，
#: 而 `ok` / `endpoints` 被既有断言与外部工具消费 —— 追加字段不得动它们。
EXPECTED_SELF_OLD_FIELDS = {"ok": bool, "name": str, "prefix": str,
                            "endpoints": list}
#: 自述体里"这就是本后端"的标识（UI 侧握手同一个字面量，见 api_client.dart）。
EXPECTED_SELF_NAME = "campus-autologin-local-api"


def _decode(raw):
    """`router.dispatch()` 的第三位是 **bytes**（已编码好的响应体），先解出来。

    忘了这一步的话 isinstance(d, dict) 恒为 False —— bytes 不是 dict，
    断言会以"看不出原因"的方式红掉。
    """
    if isinstance(raw, (bytes, bytearray)):
        return json.loads(bytes(raw).decode("utf-8"))
    return raw if isinstance(raw, dict) else {}


def http_call(port, method, path, body=None, headers=None, timeout=30):
    """发一个真 HTTP 请求，返回 `(status, headers, 解析后的 JSON 或 None)`。"""
    url = "http://127.0.0.1:%d%s" % (port, path)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            try:
                return r.status, dict(r.headers), json.loads(raw)
            except ValueError:
                return r.status, dict(r.headers), raw
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            return e.code, dict(e.headers), json.loads(raw)
        except ValueError:
            return e.code, dict(e.headers), raw


def main():
    tmp = tempfile.mkdtemp(prefix="calogin-api-")
    guard = SB.prod_guard()
    try:
        return _run(tmp, guard)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        SB.cleanup()


def _run(tmp, guard):
    from api import router
    from api import server as SV

    # A6.5 用它当基线：跑完之后生产 data/ 里**多出来的**文件就是本套件写坏的
    _data_dir = os.path.join(PROD, "data")
    _data_files_before = (set(os.listdir(_data_dir))
                           if os.path.isdir(_data_dir) else set())

    # ================= A1 路由表 =================
    tables = router.routes_view()
    got = {(r["method"], r["path"]) for r in tables}
    case("A1.1", "端点齐（method+path 与规格逐条一致，含 V4 的 /api/history）",
         EXPECTED_ROUTES <= got, "有=%s 缺=%s"
         % (sorted(got), sorted(EXPECTED_ROUTES - got) or "无"))
    case("A1.2", "每条路由都有中文说明（自述端点要能给界面看）",
         all(r.get("doc") for r in tables), str([r["doc"] for r in tables]))
    # 精确匹配：带尾斜杠 / 大小写 / 子路径都不该命中
    fuzzy = [("/api/status/", "GET"), ("/API/STATUS", "GET"),
             ("/api/status/extra", "GET"), ("/api/../api/status", "GET"),
             ("//api/status", "GET")]
    wrong = [(p, m) for m, p in fuzzy
             if router.dispatch(m, p)[0] == 200]
    case("A1.3", "路径精确匹配：尾斜杠/大小写/子路径/../ 一律不命中", not wrong,
         "误命中=%s" % (wrong or "无"))
    st, _h, raw = router.dispatch("GET", "/api/nope")
    d = _decode(raw)
    case("A1.4", "未注册路径 → 404 + 结构化错误体（不回显请求内容）",
         st == 404 and d.get("code") == "not-found"
         and "nope" not in json.dumps(d, ensure_ascii=False),
         "%s %s" % (st, d))
    st, _h, raw = router.dispatch("GET", "/api/login")
    d = _decode(raw)
    case("A1.5", "路径对但方法错 → 405 且带 allowed（区别于 404）",
         st == 405 and (d.get("detail") or {}).get("allowed") == ["POST"],
         "%s %s" % (st, d))
    st, _h, d = router.dispatch("DELETE", "/api/status")
    case("A1.6", "未实现的方法（DELETE）→ 405", st == 405, "%s" % st)

    # ================= A2 分层红线 =================
    LOW = ("portal", "database", "network")
    api_files = []
    for dirpath, dirnames, filenames in os.walk(os.path.join(PROD, "src", "api")):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for f in sorted(filenames):
            if f.endswith(".py"):
                api_files.append(os.path.join(dirpath, f))
    case("A2.0", "api/ 至少包含 server/router 与四个 routes 模块",
         len(api_files) >= 7, "%d 个 .py" % len(api_files))
    bad = []
    for path in api_files:
        tree = ast.parse(open(path, encoding="utf-8").read(), path)
        for node in ast.walk(tree):
            mods = []
            if isinstance(node, ast.ImportFrom) and node.module:
                mods.append(node.module)
            elif isinstance(node, ast.Import):
                mods.extend(a.name for a in node.names)
            for m in mods:
                if m.split(".")[0] in LOW:
                    rel = os.path.relpath(path, os.path.join(PROD, "src"))
                    bad.append("%s:%d → %s" % (rel.replace("\\", "/"),
                                               node.lineno, m))
    case("A2.1", "api/ 全部模块不 import portal/database/network（AST 扫）",
         not bad, "越层 %d 处%s" % (len(bad), ("：" + " | ".join(bad)) if bad else ""))
    # 每个 routes 模块都必须真的经 application 取数
    from application import log_manager as LG
    from application import login_manager as LM
    from application import status_manager as SM
    case("A2.2", "application 层提供了 API 所需的三个能力（status/login/log）",
         all(callable(f) for f in (SM.collect_status, LM.login, LG.read_log_tail)),
         "collect_status / login / read_log_tail")
    case("A2.3", "credentials_status 只回布尔不回明文（API 唯一允许的凭据信息）",
         set(LG.credentials_status().keys()) ==
         {"configured", "has_username", "has_password", "dpapi_ok",
          "source_ip", "detail"},
         str(sorted(LG.credentials_status().keys())))

    # ================= A3 安全边界 =================
    case("A3.1", "LOOPBACK 常量就是 127.0.0.1", SV.LOOPBACK == "127.0.0.1", SV.LOOPBACK)
    for host in ("0.0.0.0", "::", "192.168.1.5", "localhost"):
        try:
            SV.ApiServer(host=host)
            case("A3.2", "ApiServer 拒绝 host=%s" % host, False, "居然接受了")
            break
        except ValueError:
            continue
    else:
        case("A3.2", "ApiServer 拒绝一切非 127.0.0.1 的 host（4 个都拒）", True,
             "0.0.0.0 / :: / 局域网 IP / localhost 全拒")
    port, auto = SV.pick_port(0)
    case("A3.3", "端口自动选择（0 → 内核分配）", auto and port > 0,
         "port=%d auto=%s" % (port, auto))
    # 两次 pick 应该拿到不同端口（说明是真随机，不是固定回退）
    port2, _ = SV.pick_port(0)
    case("A3.4", "两次自动选择拿到不同端口（不是固定回退值）", port != port2,
         "%d vs %d" % (port, port2))
    # ⚠ 必须**真的 listen 占住**该端口再试：原先只调 pick_port 拿一个数，
    # 那个数此刻并没有被占用，于是"再 pick 一次同一个端口"当然成功，
    # 用例红得莫名其妙（不是被测代码错，是测试没造出冲突）。
    import socket as _sock
    _hold = _sock.socket(_sock.AF_INET, _sock.SOCK_STREAM)
    _hold.bind(("127.0.0.1", 0))
    _hold.listen(1)
    busy = _hold.getsockname()[1]
    try:
        SV.pick_port(busy)
        case("A3.5", "指定已被占用的端口 → 明确报错（不静默换一个）", False, "没报错")
    except OSError as e:
        case("A3.5", "指定已被占用的端口 → 明确报错（不静默换一个）",
             "已被占用" in str(e), str(e)[:70])
    finally:
        _hold.close()
    case("A3.5b", "空闲端口可被指定（pick_port(port) 正常返回）",
         SV.pick_port(SV.pick_port(0)[0])[1] is False, "")
    # Origin 校验
    ok_cases = [({}, "无 Origin（命令行客户端）"),
                ({"Origin": "http://127.0.0.1:%d" % port}, "本机 Origin"),
                ({"Origin": "http://localhost:8080"}, "localhost Origin"),
                ({"Sec-Fetch-Site": "same-origin"}, "Sec-Fetch-Site=same-origin"),
                ({"Sec-Fetch-Site": "none"}, "Sec-Fetch-Site=none")]
    n_ok = sum(1 for h, _d in ok_cases if SV.check_origin(h) is None)
    case("A3.6", "Origin 校验放行本机与命令行（5 种情形）", n_ok == len(ok_cases),
         "放行 %d/%d" % (n_ok, len(ok_cases)))
    bad_cases = [({"Origin": "https://evil.example.com"}, "外站 Origin"),
                 ({"Sec-Fetch-Site": "cross-site"}, "cross-site"),
                 ({"Sec-Fetch-Site": "same-site"}, "same-site（异站同协议）")]
    n_bad = sum(1 for h, _d in bad_cases if SV.check_origin(h) is not None)
    case("A3.7", "Origin 校验拒绝跨站（3 种情形，全拒）", n_bad == len(bad_cases),
         "拒绝 %d/%d" % (n_bad, len(bad_cases)))
    case("A3.8", "is_loopback_peer 认得 IPv4/IPv6 回环与 IPv4-mapped",
         all(SV.is_loopback_peer(x) for x in
             (("127.0.0.1", 1), ("::1", 1), ("::ffff:127.0.0.1", 1)))
         and not SV.is_loopback_peer(("192.168.1.5", 1))
         and not SV.is_loopback_peer(None), "")
    case("A3.9", "请求体上限 4096 字节（本地服务也要有的防线）",
         SV.MAX_BODY == 4096, SV.MAX_BODY)

    # ================= A4 端点行为（真起服务）====================
    A = SB.prepare()
    try:
        A = SB.load()
        # ⚠⚠ 本套件最容易踩的一个坑（踩了两次才想明白）：
        #   `SB.load()` 把本项目模块从 sys.modules 整族清掉再从沙箱副本重导。
        #   而 `api/routes/*.py` 在**导入期**就 `from application import status_manager as SM`
        #   把模块对象绑死了 —— 生产那份 api 模块里的 SM 指向的是**重导之前**的
        #   status_manager。于是：给沙箱的 status_manager 打桩，生产 api 读不到；
        #   给生产的打桩，沙箱的 BASE_DIR 又对不上。
        #   唯一干净的做法：**在 load() 之后再 import api**，
        #   让它绑定到沙箱那份模块。下面的 purge + import 就是干这个的。
        for _n in [k for k in list(sys.modules) if k.split(".")[0] == "api"]:
            sys.modules.pop(_n, None)
        import importlib
        importlib.invalidate_caches()
        # ⚠ sys.path 顺序：SB.load() 把沙箱 APP 插到 [0]，但**本文件顶部**又
        #   `sys.path.insert(0, PROD/src)` 过 —— 于是生产 src 排在沙箱前面，
        #   `importlib.import_module("api.router")` 会从**生产**目录拿文件，
        #   purge 沙箱模块这件事等于白做。必须把沙箱重新提到最前面。
        while SB.APP in sys.path:
            sys.path.remove(SB.APP)
        sys.path.insert(0, SB.APP)
        _router_s = importlib.import_module("api.router")
        _server_s = importlib.import_module("api.server")
        _router_s.routes_view()      # 触发惰性装配，把五个 routes 模块拉进来
        SAND = sys.modules["core.settings"]
        SAND._instance().bind_argv([])
        # ⚠ 桩必须打在**沙箱那份**模块上：`SB.load()` 把本项目模块从 sys.modules
        #   整族清掉再从副本重导，这里 import 到的是生产那份，打了也没人读。
        SM_S = sys.modules["application.status_manager"]
        LM_S = sys.modules["application.login_manager"]
        assert SM_S.__file__.startswith(SB.APP), ("桩打到了非沙箱模块：%s" % SM_S.__file__)
        stub_report = {
            "deep": False, "source_ip": "", "generated_at": "2026-01-01 00:00:00",
            # ⚠ 罐头 network 必须**照抄真实 `collect_status(deep=False)` 的形状**
            #   （`status_manager._collect_network` 的浅探测分支）：12 个键、
            #   类型一一对应。此前这里只给了 5 个键，于是"形状类"断言（A4.2c）
            #   在桩上必红 —— 那是**桩太松**，不是断言太严（本项目对"宽松桩是
            #   掩盖错误的桩"有明确教训）。新增 `probe_ms` 也一并补上。
            "network": {"wifi": "", "ssid": "TEST-SSID", "ip": "10.0.0.2",
                        "dns": "未测", "https": "未测", "online": None,
                        "verdict": "", "detail": "",
                        "wifi_text": "未检测", "gateway": "10.0.0.1",
                        "gateway_text": "10.0.0.1", "probe_ms": None},
            "auth": {"portal": "need-auth", "portal_text": "待认证",
                     "portal_base": "http://p.test", "portal_has_params": True,
                     "ocr_ok": True, "ocr_detail": "可用", "ocr_text": "可用",
                     "last_login": "无成功记录", "last_login_at": "",
                     "login_count": 0, "last_result": "online",
                     "last_result_text": "已在线", "last_error": ""},
            "service": {"watch_running": True, "watch_text": "运行中（PID 1）",
                        "watch_pid": 1, "watch_phase": "ONLINE",
                        "watch_last_tick": 1, "watch_stale": False,
                        "db_ok": True, "db_path": "x.db", "db_events": 3,
                        "db_text": "正常", "autostart_mode": "service",
                        "autostart_ok": True, "autostart_text": "已就绪"},
        }
        saved_collect = SM_S.collect_status
        SM_S.collect_status = lambda deep=True, **kw: dict(stub_report)
        srv = _server_s.build_server(0)
        port = srv.port
        threading.Thread(target=srv.serve_forever, kwargs={"poll": 0.05},
                         daemon=True).start()
        time.sleep(0.35)

        _st_path = sys.modules["api.routes.status"].__file__
        case("A4.0", "api 模块确实从沙箱副本导入（桩才打得到）",
             _st_path.startswith(SB.APP), _st_path)

        try:
            # -- 自述端点
            st, hd, d = http_call(port, "GET", "/api/")
            case("A4.1", "GET /api/ 自述端点：200 + 四个端点清单",
                 st == 200 and {(e["method"], e["path"]) for e in d["endpoints"]}
                 == EXPECTED_ROUTES, "%s %s" % (st, [e["path"] for e in d["endpoints"]]))

            # -- 契约版本可观测性（2026-10-06 Phase 1，ADR v1.1 §7.4）--
            # 三件事分开验：① 契约声明与独立期望一致；② 真实响应**兑现**了该值；
            # ③ 旧字段键名与类型逐字未变（老 UI 无感的直接证据）。
            from ui import contract as _CT
            case("A4.1a", "契约声明 API_CONTRACT_VERSION == 测试侧独立期望值"
                 "（防『实现与测试同源』的同义反复）",
                 _CT.API_CONTRACT_VERSION == EXPECTED_CONTRACT_VERSION,
                 "契约=%r 独立期望=%r" % (_CT.API_CONTRACT_VERSION,
                                          EXPECTED_CONTRACT_VERSION))
            _cv = d.get("contract_version")
            case("A4.1b", "自述体**兑现**契约版本：顶层 contract_version == 1"
                 "（此前该项只在 ui/contract.py 里声明、HTTP 上拿不到 → ADR G-5 缺口）",
                 isinstance(_cv, int) and not isinstance(_cv, bool)
                 and _cv == EXPECTED_CONTRACT_VERSION,
                 "contract_version=%r (%s)" % (_cv, type(_cv).__name__))
            _bad_old = [(k, d.get(k), t.__name__)
                        for k, t in EXPECTED_SELF_OLD_FIELDS.items()
                        if not isinstance(d.get(k), t)]
            case("A4.1c", "老 UI 无感：旧字段 ok/name/prefix/endpoints **键名与类型逐字未变**"
                 "（新增字段只能是追加，不得影响既有字段）",
                 not _bad_old and d.get("name") == EXPECTED_SELF_NAME
                 and d.get("prefix") == "/api/",
                 "异常旧字段=%s / name=%r prefix=%r endpoints=%d 项"
                 % (_bad_old or "无", d.get("name"), d.get("prefix"),
                    len(d.get("endpoints") or [])))

            # -- /api/status
            st, hd, d = http_call(port, "GET", "/api/status?deep=0")
            case("A4.2", "GET /api/status → 200 且含 network/portal/service/watch",
                 st == 200 and EXPECTED_STATUS_KEYS <= set(d),
                 "%s 段=%s" % (st, sorted(EXPECTED_STATUS_KEYS & set(d))))

            # -- network.probe_ms（2026-10-06 Phase 2-A，口径 B）--
            # ① 键**必须在**（契约已声明为必给 ⇒ 漏给要报红）；
            # ② 浅探测**零网络请求** ⇒ 值必须是 null（**不是 0**）；
            # ③ 既有 network 字段**键名与类型逐字未变**（老 UI 无感的直接证据）。
            _net = d.get("network") or {}
            case("A4.2a", "network.probe_ms 键存在（契约声明为必给；浅探测下为 null）",
                 "probe_ms" in _net and _net["probe_ms"] is None,
                 "probe_ms=%r（键在=%s）" % (_net.get("probe_ms"),
                                             "probe_ms" in _net))
            case("A4.2b", "network.probe_ms 是 int 或 null（**不是** 0 占位、不是字符串）",
                 _net.get("probe_ms") is None
                 or (isinstance(_net.get("probe_ms"), int)
                     and not isinstance(_net.get("probe_ms"), bool)),
                 "类型=%s 值=%r" % (type(_net.get("probe_ms")).__name__,
                                   _net.get("probe_ms")))
            _bad_net = [(k, _net.get(k), t.__name__)
                        for k, t in EXPECTED_NETWORK_OLD_FIELDS.items()
                        if not isinstance(_net.get(k), t)]
            case("A4.2c", "老 UI 无感：network 既有字段**键名与类型逐字未变**（新字段只能是追加）",
                 not _bad_net, "异常字段=%s（%d 个既有字段）"
                 % (_bad_net or "无", len(EXPECTED_NETWORK_OLD_FIELDS)))
            case("A4.3", "/api/status 保留顶层元信息（deep/generated_at，不丢）",
                 bool(d.get("meta", {}).get("generated_at"))
                 and d["meta"].get("deep") is False, str(d.get("meta")))
            case("A4.4", "/api/status 把门户从 auth 里抽成独立 portal 段",
                 d["portal"].get("portal") == "need-auth"
                 and d["portal"].get("portal_text") == "待认证", str(d["portal"]))
            case("A4.5", "/api/status 把守望从 service 里抽成独立 watch 段",
                 d["watch"].get("watch_running") is True
                 and d["watch"].get("watch_phase") == "ONLINE", str(d["watch"]))
            case("A4.6", "/api/status 的 service 段保留数据库/自启 + 认证侧信息",
                 d["service"].get("db_ok") is True
                 and d["service"].get("autostart_ok") is True
                 and d["service"].get("ocr_ok") is True,
                 sorted(k for k in d["service"] if k.endswith("_ok")))
            case("A4.7", "/api/status 顶层 health 给出异常项（省得调用方自己 diff）",
                 "ok" in d.get("health", {}) and "bad_items" in d.get("health", {}),
                 str(d.get("health")))

            # -- /api/config（**不返回凭据**）
            st, hd, d = http_call(port, "GET", "/api/config")
            body = json.dumps(d, ensure_ascii=False)
            case("A4.8", "GET /api/config → 200 且五项齐全",
                 st == 200 and len(d.get("items", [])) == 5,
                 "%s %d 项" % (st, len(d.get("items", []))))
            case("A4.9", "/api/config 每项都带 value + source（界面要显示来源）",
                 all({"key", "value", "source", "source_text"} <= set(i)
                     for i in d["items"]), str(sorted(d["items"][0])))
            # 逐字扫响应体里有没有敏感串
            try:
                real_conf = json.load(open(A.CONF_PATH, encoding="utf-8"))
            except (OSError, ValueError):
                real_conf = {}
            secrets = []
            for k in ("username", "password", "password_dpapi",
                      "password_dpapi_machine"):
                v = real_conf.get(k)
                if v and str(v) in body:
                    secrets.append(k)
            case("A4.10", "/api/config 响应体**逐字**不含用户名/密文",
                 not secrets, "泄漏=%s" % (secrets or "无"))
            # 逐个敏感键名查（比"整段文本里找 password"可靠：
            # 说明文案里可能出现"口令"这类中性词，那是给人看的，不是泄漏）
            leak_keys = [k for k in ("password", "password_dpapi", "username", "pwd")
                         if ('"%s"' % k) in body]
            case("A4.11", "/api/config 响应体里没有任何敏感**键名**",
                 not leak_keys, "命中=%s（凭据只以 configured/detail 布尔+说明出现）"
                 % (leak_keys or "无"))

            # -- /api/logs
            st, hd, d = http_call(port, "GET", "/api/logs?lines=5")
            case("A4.12", "GET /api/logs → 200 且行数上限生效",
                 st == 200 and d.get("lines") == 5, "%s lines=%s" % (st, d.get("lines")))
            st, hd, d = http_call(port, "GET", "/api/logs?lines=999999")
            case("A4.13", "/api/logs 行数被硬顶到 5000（不许无限）",
                 st == 200 and d.get("lines") == 5000, "lines=%s" % d.get("lines"))
            st, hd, d = http_call(port, "GET", "/api/logs?lines=abc")
            case("A4.14", "/api/logs?lines=abc 回落默认值（不报错）",
                 st == 200 and d.get("lines") == 800, "lines=%s" % d.get("lines"))
            st, hd, d = http_call(port, "GET", "/api/logs?which=service")
            case("A4.15", "/api/logs?which=service 切到服务日志", st == 200
                 and d.get("which") == "service", "which=%s" % d.get("which"))
            st, _h, d = http_call(port, "POST", "/api/logs", body={})
            case("A4.16", "/api/logs 只接受 GET（POST → 405，无清日志入口）",
                 st == 405, "%s" % st)

            # -- 错误处理
            st, hd, d = http_call(port, "GET", "/api/nope")
            case("A4.17", "真服务上未注册路径 → 404 + JSON 错误体",
                 st == 404 and isinstance(d, dict) and d.get("ok") is False,
                 "%s %s" % (st, d))
            case("A4.18", "响应头带 nosniff（挡 JSON 劫持）与 no-store",
                 hd.get("X-Content-Type-Options") == "nosniff"
                 and "no-store" in (hd.get("Cache-Control") or ""),
                 "nosniff=%s cc=%s" % (hd.get("X-Content-Type-Options"),
                                       hd.get("Cache-Control")))
            st, hd, d = http_call(port, "GET", "/api/status",
                                  headers={"Origin": "https://evil.example.com"})
            case("A4.19", "跨站 Origin 打真服务 → 403 拒掉（挡网页里的脚本）",
                 st == 403, "%s %s" % (st, d))
            st, hd, d = http_call(port, "GET", "/api/status",
                                  headers={"Sec-Fetch-Site": "cross-site"})
            case("A4.20", "Sec-Fetch-Site: cross-site → 403", st == 403, "%s" % st)
            big = {"pad": "x" * 9000}
            st, _h, d = http_call(port, "POST", "/api/login", body=big)
            case("A4.21", "超大请求体 → 413 拒掉（不许撑爆内存）", st == 413,
                 "%s %s" % (st, str(d)[:60]))

            # -- /api/login（打桩掉真实认证，只验编排与返回形状）
            from application import login_manager as LM_S
            calls = []

            # ⚠ 桩的签名必须**照抄真函数**（`login(conf=None, src=None)` /
            #   `ensure_login(conf=None, force=False, src=None)`）。
            #   之前图省事写成 `lambda conf=None, src=None, **kw`，结果把
            #   生产代码里"给 login() 传 force 参数"的真 bug 盖住了 ——
            #   桩比真函数宽松，调用方式错了也不报错，直到真机才炸。
            def _fake_login(conf=None, src=None):
                calls.append("login")
                return 0

            def _fake_ensure(conf=None, force=False, src=None):
                calls.append("ensure:%s" % force)
                return 4

            saved = (LM_S.login, LM_S.ensure_login)
            LM_S.login, LM_S.ensure_login = _fake_login, _fake_ensure
            try:
                st, hd, d = http_call(port, "POST", "/api/login",
                                      body={"force": True}, timeout=20)
                case("A4.22", "POST /api/login → 200 且经 application.login 编排",
                     st == 200 and "login" in calls and d.get("rc") == 0,
                     "%s calls=%s rc=%s" % (st, calls, d.get("rc")))
                case("A4.23", "/api/login 回 rc + rc_text（与 CLI 同一张表）",
                     d.get("rc") == 0 and d.get("rc_text") == "完成",
                     "%s / %s" % (d.get("rc"), d.get("rc_text")))
                case("A4.24", "/api/login 顺带回凭据状态与 status（省一次请求）",
                     "credentials" in d and "status" in d
                     and "configured" in d["credentials"], sorted(d))
                # 与 A4.10 同一口径：**值**不许出现（真用户名/密文），
                # 而 `has_password: true` 这类**布尔**是刻意提供的信号
                # （界面要靠它决定要不要提示"去配置账号"），不是泄漏。
                body_txt = json.dumps(d, ensure_ascii=False)
                try:
                    _rc = json.load(open(A.CONF_PATH, encoding="utf-8"))
                except (OSError, ValueError):
                    _rc = {}
                val_leak = [k for k in ("username", "password", "password_dpapi",
                                        "password_dpapi_machine")
                            if _rc.get(k) and str(_rc[k]) in body_txt]
                case("A4.25", "/api/login 响应不含凭据**值**（只回布尔信号）",
                     not val_leak
                     and d["credentials"].get("configured") in (True, False)
                     and "password" not in d["credentials"],
                     "值泄漏=%s；credentials=%s"
                     % (val_leak or "无", sorted(d["credentials"])))
                calls.clear()
                st, _h, d = http_call(port, "POST", "/api/login", body={},
                                      timeout=20)
                case("A4.26", "/api/login 默认也是 force（省略 body 时）",
                     st == 200 and calls == ["login"], "calls=%s" % calls)
                calls.clear()
                st, _h, d = http_call(port, "POST", "/api/login",
                                      body={"force": False}, timeout=20)
                case("A4.27", "/api/login force=false 走 ensure_login",
                     st == 200 and calls == ["ensure:False"], "calls=%s" % calls)
                st, _h, d = http_call(port, "GET", "/api/status")
            finally:
                LM_S.login, LM_S.ensure_login = saved
                SM_S.collect_status = saved_collect
        finally:
            srv.shutdown()
    finally:
        SB.cleanup()

    # ================= A5 兼容性 =================
    # --api 不该抢 WATCH_MUTEX（能与守望并存）
    # 只看**真正被引用的名字**，不看源码文本 —— docstring 里写着
    # "不抢 WATCH_MUTEX" 也算文本命中，那是给人看的说明，不是依赖。
    import ast as _ast
    _tree = _ast.parse(open(os.path.join(PROD, "src", "cli", "main.py"),
                            encoding="utf-8").read())
    _fn = next(n for n in _ast.walk(_tree)
               if isinstance(n, _ast.FunctionDef) and n.name == "cmd_api")
    _used = set()
    for _n in _ast.walk(_fn):
        if isinstance(_n, ast_name_types := (ast_name := _ast.Name)):
            _used.add(_n.id)
        elif isinstance(_n, _ast.Attribute):
            _used.add(_n.attr)
    _banned = {"WATCH_MUTEX", "do_watch", "_single_instance", "watch_pid_path"}
    case("A5.1", "cmd_api 引用的名字里没有守望单实例相关物（可与守望并存）",
         not (_used & _banned),
         "命中=%s；实际用到 %s"
         % (sorted(_used & _banned) or "无", sorted(_used)))
    from core import constants as C
    case("A5.2", "--api 已写进 USAGE（--help 能看到）",
         "--api" in (C.USAGE or ""), "")
    # 端点集合不得与既有 CLI 命令语义冲突：只读端点不改变任何数据
    st, _h, _raw = router.dispatch("GET", "/api/status")
    case("A5.3", "改配置路由不存在（没有 POST /api/config 写入口）",
         ("POST", "/api/config") not in {(r["method"], r["path"])
                                          for r in router.routes_view()}, "")
    # 内部错误不回显
    def _boom(**kw):
        raise RuntimeError("secret=/data/config.json pwd=hunter2")

    saved_cfg = router.ROUTE_TABLE[("GET", "/api/config")][0]
    router.ROUTE_TABLE[("GET", "/api/config")] = (_boom, "临时")
    try:
        st, _h, raw = router.dispatch("GET", "/api/config")
        d = _decode(raw)
        txt = json.dumps(d, ensure_ascii=False)
        case("A5.4", "处理函数抛异常 → 500 且不回显异常文本（路径/口令不外泄）",
             st == 500 and "hunter2" not in txt and "/data/config.json" not in txt,
             "%s %s" % (st, txt[:90]))
    finally:
        router.ROUTE_TABLE[("GET", "/api/config")] = (saved_cfg, "五项配置的值与来源")

    # ================= A6 零副作用 =================
    after, diffs = SB.assert_prod_untouched(guard)
    diffs, self_written = SB.explain_self_writes(guard, after, diffs)
    owned, unexplained = SB.classify_prod_diffs(diffs)
    case("A6.1", "整套 API 验收全程未写生产文件（自身只读解析的固定日志行单独列出）",
         not unexplained,
         "守望自有=%s 自身日志=%s 未解释=%s"
         % (owned or "无",
            ("%s（%d 行）" % (sorted(self_written),
                              sum(len(v) for v in self_written.values())))
            if self_written else "无",
            unexplained or "无"))

    # ---------- A6.2~A6.5 端口发现（F8）----------
    # ⚠ A4 结束时那个 `finally: SB.cleanup()` 把**整个沙箱目录删了**
    #   （`cleanup()` = `shutil.rmtree(SANDBOX_ROOT)`），而 A5/A6 跑在它之后
    #   ⇒ 这里只**重建目录**（不复活任何状态文件）。
    os.makedirs(SB.APP, exist_ok=True)
    # 测法：**不**走 `serve_forever`（它会一直阻塞），而是直接
    #   `ApiServer(port=0).start()` → `claim_discovery(srv)`，
    # 因为"最终端口只在 start() 之后才知道"这件事，正是这里要钉住的。
    _SV = _server_s
    _path = _SV.api_discovery_path()
    _saved_disc = None
    if os.path.isfile(_path):
        with open(_path, encoding="utf-8") as _fh:
            _saved_disc = _fh.read()
        os.remove(_path)
    _d_srv = _SV.ApiServer(port=0)
    _d_srv.start()
    threading.Thread(target=_d_srv.serve_forever, kwargs={"poll": 0.05},
                     daemon=True).start()
    time.sleep(0.3)
    _claimed = _SV.claim_discovery(_d_srv)
    _disc = {}
    try:
        with open(_path, encoding="utf-8") as _fh:
            _disc = json.load(_fh)
    except Exception as e:                                    # noqa: BLE001
        _disc = {"__err__": repr(e)}
    _need = ("pid", "port", "started_at", "address", "prefix", "auto_picked")
    case("A6.2", "start() 之后发现文件才写：六个字段齐全，且 **port == srv.port**"
         "（端口只在 start() 后确定 ⇒ 写在 start() 之前会写错）",
         _claimed and all(k in _disc for k in _need)
         and int(_disc.get("port") or 0) == int(_d_srv.port)
         and _disc.get("address") == "127.0.0.1" and _disc.get("pid") == os.getpid(),
         "写入=%s / srv.port=%s" % ({k: _disc.get(k) for k in _need},
                                 _d_srv.port))

    _again = _SV.claim_discovery(_d_srv)          # 同一个端口、正被自己占着
    _still = {}
    try:
        with open(_path, encoding="utf-8") as _fh:
            _still = json.load(_fh)
    except Exception:                                   # noqa: BLE001
        _still = {}
    case("A6.3", "已有实例在跑 → **拒绕**（不覆盖别人的发现文件）"
         "（判据是真实 bind 试探，不依赖 pid —— pid 会被复用，陈旧文件会永久拒绕）",
         _again is False and int(_still.get("port") or 0) == int(_d_srv.port),
         "再次 claim=%s 文件 port=%s（应保持 %s）" % (_again, _still.get("port"), _d_srv.port))

    _other = _SV.clear_discovery(pid=999999)       # 别人的 pid ⇒ 不许删
    _mine = _SV.clear_discovery()                  # 自己 ⇒ 删掉
    case("A6.4", "退出清理**只清自己那份**（pid 不匹配就不动）",
         _other is False and _mine is True
         and not os.path.isfile(_path),
         "别人 pid 清理=%s 自己清理=%s 文件还在=%s"
         % (_other, _mine, os.path.isfile(_path)))
    _d_srv.shutdown()

    if _saved_disc is not None:                        # 还原可能存在的原发现文件
        with open(_path, "w", encoding="utf-8") as _fh:
            _fh.write(_saved_disc)

    # A6.6：**集成** —— 真走 `serve_forever(stop_event=...)`，钉住"写文件"这个动作
    # 本身（① 删掉调用它不红、④ 挪到 start() 之前也不红，因为 A6.2 是直接调
    # `claim_discovery`、绕过了 `serve_forever`）。这里从外部观察文件。
    os.makedirs(SB.APP, exist_ok=True)
    if os.path.isfile(_path):
        os.remove(_path)
    _ev = threading.Event()
    _box = {}
    _th = threading.Thread(
        target=lambda: _box.update(p=_SV.serve_forever(port=0, stop_event=_ev)),
        daemon=True)
    _th.start()
    _seen = None
    _deadline = time.time() + 5.0        # ⚠ 必须是"现在 + N"（写成 time.time()-N
    while time.time() < _deadline:         #   会让循环一次都不跑 —— 我第一版就踩了）
        if os.path.isfile(_path):
            try:
                with open(_path, encoding="utf-8") as _fh:
                    _seen = json.load(_fh)
                break
            except Exception:                            # noqa: BLE001 —— 还在写
                time.sleep(0.1)
        time.sleep(0.1)
    _ev.set()
    _th.join(timeout=6)
    case("A6.6", "**集成**：serve_forever 起来后确实写了发现文件，且 port 就是它报的端口"
         "（A6.2 只测 claim_discovery 本身，钉不住调用点与调用时机）",
         bool(_seen) and int(_seen.get("port") or 0) == int(_box.get("p") or -1)
         and not os.path.isfile(_path),
         "文件里 port=%s / serve_forever 返回 %s / 退出后已清=%s"
         % (_seen.get("port") if _seen else None, _box.get("p"),
            not os.path.isfile(_path)))

    # A6.5：补 A6.1 的**覆盖盲区** —— `prod_guard()` 是固定 6 文件的指纹，
    # **新增文件根本不在它的 before 里** ⇒ 上面那一堆写盘行为它一个都抓不到。
    #
    # 判据用「**本套件开跑时生产 data/ 里有什么**」的快照，而不是维护白名单
    # （生产 data/ 里还有 service.log / python_path.txt / state.export-*.json
    #   这些合法文件，白名单必然漏 ⇒ 假红）。
    # 排除 `*.tmp`：守望的原子写会**瞬时**产生 `state.json.<pid>.<tid>.tmp`（`*.tmp`），
    # 那不是"新增了文件"。
    _known = {os.path.basename(n) for n in SB.PROD_GUARD} | set(SB.WATCHER_OWNED)
    _prod_dir = os.path.join(PROD, "data")
    _now_files = set(os.listdir(_prod_dir)) if os.path.isdir(_prod_dir) else set()
    _newfiles = sorted(n for n in (_now_files - _data_files_before)
                       if n not in _known and not n.endswith(".tmp"))
    case("A6.5", "补 A6.1 的盲点：生产 data/ 里**没有新增的未知文件**"
         "（固定 6 文件指纹抓不到新文件 —— F8 写的 api.json 就属这一类）",
         not _newfiles,
         "新增=%s（跑前 %d 个 / 跑后 %d 个）"
         % (_newfiles or "无", len(_data_files_before), len(_now_files)))

    # ================= A7 /api/history（V4 台账，只读）=================
    # 与 A4 同一个沙箱（`_router_s` 是沙箱那份 api —— 打生产那份读不到沙箱库）。
    #
    # 播种用**生产自己的写路径** `A.save_state()`：`history[]` → `events` 表是
    # 幂等同步（`sqlite_store._write_state_rows` 的 `INSERT OR IGNORE`），
    # 所以这里不直接写 SQLite。最后一条**故意**塞了"看起来像凭据"的 extra 键
    # 与一个协议外的 result：前者钉死"extra 绝不外泄"（M-H1 就是删白名单），
    # 后者钉死"未知 result 不伪装"。
    import hashlib
    import sqlite3

    import ui.contract as C
    import database.sqlite_store as _SQ       # 沙箱那份：用它问真实库路径

    _hist_db = _SQ.db_path()
    A.save_state({
        "schema_version": 2,
        "network": {"ssid": "TEST-SSID", "ip": "10.9.9.9"},
        "history": [
            # ⚠ 顺序必须是**由旧到新**（与生产一致）：`record_event` 是 append、
            #   `hist[-1]` 才是最新，而 `events` 表按插入顺序发 id —— 实测把
            #   "新→旧"写进列表会导致 id 最大的反而是**最旧**那条，id 与时间对不上。
            {"t": "2026-01-01 00:00:01", "r": "brand-new-word", "ssid": "TEST-SSID",
             "password": "SHOULD-NOT-LEAK", "token": "SHOULD-NOT-LEAK",
             "drift": "内部摘要 deadbeef"},
            {"t": "2026-01-01 00:00:02", "r": "unconfirmed", "ssid": "TEST-SSID"},
            {"t": "2026-01-01 00:00:03", "r": "takeover-need", "ssid": "TEST-SSID"},
            {"t": "2026-01-01 00:00:04", "r": "skipped", "ssid": "OTHER-SSID",
             "reason": "not-campus"},
            {"t": "2026-01-01 00:00:05", "r": "failed", "ssid": "OTHER-SSID",
             "reason": "not-campus"},
            {"t": "2026-01-01 00:00:06", "r": "online", "ssid": "TEST-SSID",
             "drift": "内部摘要 a1b2c3"},
            {"t": "2026-01-01 00:00:07", "r": "login-ok", "ssid": "TEST-SSID"},
        ],
    })

    def _hist(query=None, method="GET"):
        _st, _h, _raw = _router_s.dispatch(method, "/api/history", query or {})
        return _st, _decode(_raw)

    def _hist_fp():
        if not os.path.isfile(_hist_db):
            return None
        _h = hashlib.sha256()
        with open(_hist_db, "rb") as _f:
            for _c in iter(lambda: _f.read(65536), b""):
                _h.update(_c)
        return _h.hexdigest()[:16]

    _fp_read_start = _hist_fp()

    # ---- A7.1 默认 limit + 字段齐全
    _st, _d0 = _hist()
    case("A7.1", "GET /api/history 默认 limit=50，八个顶层字段齐全且自洽"
         "（returned==len(items)、total==returned、has_more=False）",
         _st == 200 and _d0.get("ok") is True and _d0.get("limit") == 50
         and _d0.get("order") == "newest_first"
         and _d0.get("returned") == len(_d0.get("items") or [])
         and _d0.get("total") == _d0.get("returned")
         and _d0.get("has_more") is False,
         "%s %s" % (_st, {k: _d0.get(k) for k in
                          ("order", "limit", "total", "returned", "has_more")}))

    # ---- A7.2 limit=1
    _st, _d1 = _hist({"limit": "1"})
    case("A7.2", "limit=1：只回 1 条，且 has_more=True + 给了 next_before_id",
         _st == 200 and _d1.get("limit") == 1 and _d1.get("returned") == 1
         and _d1.get("has_more") is True and int(_d1.get("next_before_id") or 0) > 0,
         "returned=%s has_more=%s next=%s"
         % (_d1.get("returned"), _d1.get("has_more"), _d1.get("next_before_id")))

    # ---- A7.3 limit=500（允许的上限）
    _st, _d500 = _hist({"limit": "500"})
    case("A7.3", "limit=500：上限允许，取满全量时 has_more=False",
         _st == 200 and _d500.get("limit") == 500
         and len(_d500.get("items") or []) == _d500.get("total")
         and _d500.get("has_more") is False,
         "returned=%s total=%s" % (_d500.get("returned"), _d500.get("total")))

    # ---- A7.4 limit>500 → 夹到 500
    _st, _d4 = _hist({"limit": "999999"})
    case("A7.4", "limit=999999 被**夹到 500**（禁止无限返回全部台账）",
         _st == 200 and _d4.get("limit") == 500, "limit=%s" % _d4.get("limit"))

    # ---- A7.5 limit<=0 → 回落默认 50
    _st0, _d50 = _hist({"limit": "0"})
    _stn, _dn = _hist({"limit": "-3"})
    case("A7.5", "limit<=0 回落默认 50（与 /api/logs 的夹取/回落同一风格，不报错）",
         _st0 == 200 and _d50.get("limit") == 50 and _stn == 200
         and _dn.get("limit") == 50,
         "limit=0 → %s / limit=-3 → %s" % (_d50.get("limit"), _dn.get("limit")))

    # ---- A7.6 before_id 是**排他**游标
    _st, _p1 = _hist({"limit": "3"})
    _ids1 = [i.get("id") for i in _p1.get("items") or []]
    _cur1 = _p1.get("next_before_id")
    _st, _p2 = _hist({"limit": "3", "before_id": str(_cur1)})
    _ids2 = [i.get("id") for i in _p2.get("items") or []]
    case("A7.6", "before_id 排他：第二页整体 < 游标，且游标那条**不重复出现**",
         _st == 200 and bool(_ids1) and bool(_ids2) and _cur1 not in _ids2
         and max(_ids2) < min(_ids1),
         "第一页 %s / 游标 %s / 第二页 %s" % (_ids1, _cur1, _ids2))

    # ---- A7.7 / A7.8 / A7.9 翻页走到底：不重复 / 不漏行 / 排序
    _seen, _seen_ts, _cursor, _pages = [], [], None, 0
    _last = {}
    while True:
        _q = {"limit": "3"}
        if _cursor is not None:
            _q["before_id"] = str(_cursor)
        _st, _last = _hist(_q)
        if _st != 200 or not isinstance(_last, dict):
            break
        _seen += [i.get("id") for i in _last.get("items") or []]
        _seen_ts += [i.get("ts") for i in _last.get("items") or []]
        _pages += 1
        if not _last.get("has_more") or _pages > 50:
            break
        _cursor = _last.get("next_before_id")
    case("A7.7", "连续翻页**不重复**（游标左开右闭，重漏就红）",
         len(_seen) == len(set(_seen)) and _pages > 1,
         "%d 页共 %d 条，去重后 %d 条" % (_pages, len(_seen), len(set(_seen))))
    case("A7.8", "连续翻页**不漏行**（累计条数 == total）",
         len(_seen) == _last.get("total"),
         "累计 %d / total %s" % (len(_seen), _last.get("total")))
    case("A7.9", "排序 newest_first：全量 id 严格递减、时间不递增（后端定序）",
         bool(_seen) and all(a > b for a, b in zip(_seen, _seen[1:]))
         and all(a >= b for a, b in zip(_seen_ts, _seen_ts[1:])),
         "首=%s 尾=%s 首时间=%s 尾时间=%s"
         % (_seen[0] if _seen else None, _seen[-1] if _seen else None,
            _seen_ts[0] if _seen_ts else None, _seen_ts[-1] if _seen_ts else None))

    # ---- A7.12 畸形参数（不报错）
    _stma, _dma = _hist({"limit": "abc"})
    _st3, _d3 = _hist({"limit": "3"})                       # 基准：同一 limit 的首页
    _stmb, _dmb = _hist({"limit": "3", "before_id": "abc"})  # 畸形游标 → 当作首页
    case("A7.12", "畸形参数不报错：limit=abc → 回落 50；before_id=abc → 当作首页"
         "（与同 limit 的首页逐条相同）",
         _stma == 200 and _dma.get("limit") == 50 and _stmb == 200
         and [i.get("id") for i in _dmb.get("items") or []]
         == [i.get("id") for i in _d3.get("items") or []],
         "limit=abc → %s / before_id=abc → %s（基准 %s）"
         % (_dma.get("limit"),
            [i.get("id") for i in _dmb.get("items") or []],
            [i.get("id") for i in _d3.get("items") or []]))

    # ---- A7.13 extra 绝不外泄（白名单钉死）
    _st, _dall = _hist({"limit": "500"})
    _body = json.dumps(_dall, ensure_ascii=False)
    _keysets = {tuple(sorted((i or {}).keys())) for i in _dall.get("items") or []}
    _want = tuple(sorted(C.HISTORY_ITEM_FIELDS))
    _leak = [k for k in ("SHOULD-NOT-LEAK", "password", "token", "extra",
                         "drift", "内部摘要") if k in _body]
    case("A7.13", "**extra 绝不外泄**：每条恰好是白名单 8 键，响应体里没有 "
         "extra/drift/password/token 任何字样",
         _keysets == {_want} and not _leak,
         "键集=%s（期望 %s）/ 命中=%s"
         % (sorted(_keysets), list(_want), _leak or "无"))

    # ---- A7.14 result_text 由后端给
    _bad_rt = []
    for _i in _dall.get("items") or []:
        _r = _i.get("result")
        _want_rt = C.RUN_RESULT_TEXT.get(_r, _r or "无记录")
        if _i.get("result_text") != _want_rt:
            _bad_rt.append((_r, _i.get("result_text"), _want_rt))
    _unk = [i for i in _dall.get("items") or []
            if i.get("result") == "brand-new-word"]
    case("A7.14", "result_text 由后端给（与契约词表逐字一致）；协议外的 result "
         "**原样回传不伪装**",
         not _bad_rt and bool(_unk)
         and _unk[0].get("result_text") == "brand-new-word",
         "不一致=%s / 未知 result 的 result_text=%s"
         % (_bad_rt or "无", _unk[0].get("result_text") if _unk else "没播进去"))

    # ---- A7.15 / A7.16 只读：非 GET 一律 405（沿用既有框架语义）
    _st_post, _ = _hist(None, method="POST")
    _st_patch, _ = _hist(None, method="PATCH")
    _st_head, _ = _hist(None, method="HEAD")
    case("A7.15", "只读端点：POST /api/history → 405（没有写入口）",
         _st_post == 405, "%s" % _st_post)
    case("A7.16", "PATCH / HEAD → 405（既有框架语义，不新造方法）",
         _st_patch == 405 and _st_head == 405,
         "PATCH=%s HEAD=%s" % (_st_patch, _st_head))

    # ---- A7.17 只读：库指纹前后一致
    _fp_read_end = _hist_fp()
    case("A7.17", "只读：上面所有请求跑完，沙箱 campus.db 指纹**一字未变**",
         _fp_read_start is not None and _fp_read_start == _fp_read_end,
         "%s → %s" % (_fp_read_start, _fp_read_end))

    # ---- A7.10 / A7.11 破坏性用例放最后（会清空/删库）
    _con = sqlite3.connect(_hist_db)
    _con.execute("DELETE FROM events")
    _con.commit()
    _con.close()
    _st, _de = _hist({"limit": "500"})
    case("A7.10", "空台账（表在、没有行）→ items=[] · total=0 · has_more=False · next=0",
         _st == 200 and _de.get("items") == [] and _de.get("total") == 0
         and _de.get("has_more") is False and _de.get("next_before_id") == 0,
         "%s %s" % (_st, {k: _de.get(k) for k in
                          ("total", "returned", "has_more", "next_before_id")}))

    if os.path.isfile(_hist_db):
        os.remove(_hist_db)
    _st, _dm = _hist({"limit": "500"})
    case("A7.11", "库不存在 → 200 + items=[] + total=0，且**绝不建库**（文件仍不在）",
         _st == 200 and _dm.get("items") == [] and _dm.get("total") == 0
         and not os.path.isfile(_hist_db),
         "%s total=%s 库文件存在=%s" % (_st, _dm.get("total"),
                                       os.path.isfile(_hist_db)))

    # ================= A8 守望承载 API（2026-10-05 启动链修复）====================
    # 真实发布缺陷（v1.0.0）：安装.bat 的 ONLOGON 任务只跑 --watch，而 API 只有
    # 手动 --api 一个入口 ⇒ 生产形态里**没有任何东西写过 data/api.json**，用户
    # 双击界面永远 Backend unavailable。修复 = --watch 以**后台线程**承载同一个
    # server（方案 A，cli/main.py::_start_embedded_api）。本组在沙箱内真起
    # socket、真写发现文件，不碰生产 data/。
    A8 = SB.prepare()
    try:
        A8 = SB.load()
        for _n in [k for k in list(sys.modules)
                   if k.split(".")[0] in ("cli", "service")]:
            sys.modules.pop(_n, None)
        import importlib as _il8
        _il8.invalidate_caches()
        while SB.APP in sys.path:
            sys.path.remove(SB.APP)
        sys.path.insert(0, SB.APP)
        CLI_S = _il8.import_module("cli.main")
        _server_s8 = _il8.import_module("api.server")
        assert CLI_S.__file__.startswith(SB.APP), ("桩打到了非沙箱模块：%s"
                                                    % CLI_S.__file__)
        _disc_path = _server_s8.api_discovery_path()
        _saved_do_watch = CLI_S.do_watch
        CLI_S.do_watch = lambda *a, **k: 0        # RC_OK：只测"分支起没起 API"

        # -- A8.1 --no-api 显式关闭
        _rc = CLI_S.main(["--watch", "--no-api"])
        case("A8.1", "--watch --no-api → 不起 API（data/api.json 不出现）",
             _rc == 0 and not os.path.isfile(_disc_path), "rc=%s" % _rc)

        # -- A8.2 默认承载：发现文件由守望进程真实写出 + 真请求可达
        _rc = CLI_S.main(["--watch"])
        time.sleep(0.6)                           # 线程 bind + 写发现文件
        _disc = _server_s8.read_json(_disc_path) or {}
        _st = -1
        if _disc.get("port"):
            try:
                _st, _hd, _d = http_call(int(_disc["port"]), "GET",
                                         "/api/status?deep=0")
            except Exception:                     # noqa: BLE001
                _st = -1
        case("A8.2", "--watch 默认承载 API：data/api.json 由本进程真实写出"
             "且 /api/status 200（界面发现的正是这一份）",
             _rc == 0 and _disc.get("pid") == os.getpid() and _st == 200,
             "rc=%s pid=%s port=%s http=%s"
             % (_rc, _disc.get("pid"), _disc.get("port"), _st))

        # -- A8.3 防重复：第二次 --watch 的随身 API 被既有判据拒绝（文件原样不动）
        _before = dict(_disc)
        _rc2 = CLI_S.main(["--watch"])
        time.sleep(0.4)
        _after = _server_s8.read_json(_disc_path) or {}
        case("A8.3", "已有 API 在跑 → 第二次 --watch 的随身 API 被拒"
             "（端口/pid 原样，守望照常返回，绝不出现第二个 API）",
             _rc2 == 0 and _after.get("port") == _before.get("port")
             and _after.get("pid") == _before.get("pid"),
             "rc=%s port %s→%s pid %s→%s" % (_rc2, _before.get("port"),
                                              _after.get("port"),
                                              _before.get("pid"),
                                              _after.get("pid")))

        # -- A8.4 拒绝路径必须**返回**而不是挂死（2026-10-05 修复的另一半）：
        #     修复前 claim 失败走 srv.shutdown()，死等一个从未启动的 serve 循环
        #     → 线程永久卡住；子进程形态就是"第二个 --api 永不退出"。
        _box = {"done": False, "err": None}

        def _refused_run():
            try:
                _server_s8.serve_forever(port=0, stop_event=threading.Event())
            except OSError:
                _box["done"] = True
            except Exception as _e:                       # noqa: BLE001
                _box["err"] = repr(_e)

        _t8 = threading.Thread(target=_refused_run, daemon=True)
        _t8.start()
        _t8.join(5)
        case("A8.4", "claim 拒绝路径 5s 内返回 OSError（修复前挂死在"
             " shutdown() 的退出事件上 —— 子进程形态即『第二个 --api 永不退出』）",
             _box["done"] and not _t8.is_alive() and _box["err"] is None,
             "done=%s alive=%s err=%s" % (_box["done"], _t8.is_alive(),
                                           _box["err"]))

        CLI_S.do_watch = _saved_do_watch
    finally:
        SB.cleanup()

    # ================= 小结 =================
    failed = [c for c in CASES if not c["ok"]]
    print("\n" + "=" * 70)
    print("api_unit 小结：%d/%d 通过%s"
          % (len(CASES) - len(failed), len(CASES),
             "" if not failed else "；失败：" + ", ".join(c["id"] for c in failed)))
    print("=" * 70)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
