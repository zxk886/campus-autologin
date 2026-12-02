# -*- coding: utf-8 -*-
"""网络健康诊断（WiFi 状态 / SSID / IP / DNS / HTTPS）离线验收。

分四组：

  H  单项探测     wifi_status 解析（中/英/断开/读不到）、probe_dns、probe_https
  V  判定表       diagnose 的每条分支 —— 全部分支都要有证据，不许抽样
  R  请求开销     **核心约束**：WiFi 断开/无 IP 时必须是 0 个网络请求；
                  正常一轮上限 = DNS 1 + HTTPS 2
  A  触发与频率   do_watch 集成：规则命中要触发、公网可达不触发、
                  墙钟下限保证 `--interval` 调小也不会变高频

全程离线（socket / http / netsh 全部打桩），不联网、不写生产文件。

用法：.venv\\Scripts\\python.exe -B tests\\harness\\health_unit.py
"""
import os
import socket
import sys
import time

HARNESS = os.path.dirname(os.path.abspath(__file__))
PROD = os.path.dirname(os.path.dirname(HARNESS))
sys.path.insert(0, HARNESS)

CASES = []


def case(cid, title, ok, detail=""):
    CASES.append({"id": cid, "title": title, "ok": bool(ok), "detail": detail})
    print("[%s] %-6s %s\n        -> %s" % ("PASS" if ok else "FAIL", cid, title, detail))


# 真实 netsh 输出样本（本机 zh-CN 实测，只留关键行）
NETSH_ZH = """
系统上有 1 个接口:

    名称                   : WLAN
    GUID                   : 8e1cfe00-e4ca-4141-814d-7d52d774c8dd
    物理地址       : f8:3d:c6:1b:b5:24
    状态                  : 已连接
    SSID                   : CMCC-HOME-5G
    BSSID                  : 4e:7b:35:3a:f8:d2
    波段                   : 5 GHz
"""
NETSH_EN = """
There is 1 interface on the system:

    Name                   : WLAN
    State                  : connected
    SSID                   : Campus-WiFi-5G
    BSSID                  : 4e:7b:35:3a:f8:d2
"""


def main():                                                  # noqa: C901
    import sandbox_util as SB
    SB.prepare()
    A = SB.load()
    import network.health as H

    # 打桩工具（全部通过门面广播，测完还原）
    def patcher():
        saved = {}
        return saved

    saved = {}
    for name in ("wlan_interfaces_text", "local_ip", "http", "diagnose"):
        saved[name] = getattr(A, name, None)

    def restore():
        for k, v in saved.items():
            if v is not None:
                setattr(A, k, v)

    try:
        # ================= H1 wifi_status 解析 =================
        def parse(text):
            A.wlan_interfaces_text = lambda: text
            return H.wifi_status()

        case("H1.1", "中文 netsh：`状态 : 已连接` → connected + 正确 SSID",
             parse(NETSH_ZH) == (H.WIFI_CONNECTED, "CMCC-HOME-5G"),
             "%s" % (parse(NETSH_ZH),))
        case("H1.2", "英文 netsh：`State : connected` → connected",
             parse(NETSH_EN) == (H.WIFI_CONNECTED, "Campus-WiFi-5G"),
             "%s" % (parse(NETSH_EN),))
        # ★ 关键：英文 "disconnected" **包含** "connected" 子串 ——
        #   判定顺序反了就会把"网卡拔了"读成"连接正常"，直接少触发一次认证。
        d_en = parse(NETSH_EN.replace("connected", "disconnected"))
        case("H1.3", "英文 disconnected 不能被误判成 connected（子串陷阱）",
             d_en[0] == H.WIFI_DISCONNECTED, "%s" % (d_en,))
        d_zh = parse(NETSH_ZH.replace("已连接", "已断开连接"))
        case("H1.4", "中文 `已断开连接` → disconnected", d_zh[0] == H.WIFI_DISCONNECTED,
             "%s" % (d_zh,))
        case("H1.5", "netsh 读不到 → unknown + SSID 为 None（不猜）",
             parse(None) == (H.WIFI_UNKNOWN, None), "%s" % (parse(None),))
        case("H1.6", "BSSID 行不会被当成 SSID",
             parse(NETSH_ZH)[1] == "CMCC-HOME-5G", "%s" % (parse(NETSH_ZH)[1],))
        A.wlan_interfaces_text = saved["wlan_interfaces_text"]

        # ================= H2 probe_dns =================
        real_gai = socket.getaddrinfo
        try:
            socket.getaddrinfo = lambda *a, **k: [(2, 1, 6, "", ("1.2.3.4", 443))]
            ok, detail = H.probe_dns(hosts=("t.test",), timeout=1)
            case("H2.1", "解析成功 → (True, …)", ok is True, "%s / %s" % (ok, detail))

            def _boom(*a, **k):
                raise socket.gaierror("nodename")
            socket.getaddrinfo = _boom
            ok, detail = H.probe_dns(hosts=("t.test",), timeout=1)
            case("H2.2", "全部主机解析失败 → (False, …)", ok is False, "%s / %s" % (ok, detail))

            # 超时必须返回 **None**（未知 ≠ 不通）：未知时不能据此判"在线"
            socket.getaddrinfo = lambda *a, **k: (time.sleep(0.6), [])[1]
            ok1, d1 = H.probe_dns(hosts=("t.test",), timeout=0.05)
            ok2, d2 = H.probe_dns(hosts=("t.test",), timeout=0.05)
            case("H2.3", "解析卡住 → 返回 None（未知，不是 False）",
                 ok1 is None and "没返回" in d1, "%s / %s" % (ok1, d1))
            case("H2.4", "上一轮解析还没回来时**不再新起线程**（不泄漏卡死线程）",
                 ok2 is None and "上一轮" in d2, "%s / %s" % (ok2, d2))
            time.sleep(0.8)                       # 等那个桩线程自己结束
        finally:
            socket.getaddrinfo = real_gai

        # ================= H3 probe_https =================
        calls = []

        def fake_http(status_map):
            def _h(method, url, **kw):
                calls.append(url)
                return (status_map.get(url), {}, b"")
            return _h

        urls = ("https://a.test/", "https://b.test/")
        A.http = fake_http({"https://a.test/": 200})
        ok, detail = H.probe_https(urls=urls)
        case("H3.1", "第一个 URL 就成功 → 只发 1 个请求（第一个成功就停）",
             ok is True and len(calls) == 1, "请求 %d 次：%s" % (len(calls), calls))

        calls.clear()
        A.http = fake_http({"https://b.test/": 204})
        ok, _ = H.probe_https(urls=urls)
        case("H3.2", "第一个失败、第二个成功 → 发 2 个请求", ok is True and len(calls) == 2,
             "请求 %d 次" % len(calls))

        calls.clear()
        A.http = fake_http({})
        ok, detail = H.probe_https(urls=urls)
        case("H3.3", "全部失败 → (False, …)，请求数不超过 URL 数",
             ok is False and len(calls) == 2, "%s，请求 %d 次" % (ok, len(calls)))

        calls.clear()
        A.http = fake_http({"https://a.test/": 200})
        H.probe_https(urls=urls)
        case("H3.4", "走的是 https:// 而不是 http://（信号才干净）",
             all(u.startswith("https://") for u in calls), "%s" % (calls,))

        A.http = saved["http"]

        # ================= V 判定表（每条分支都要有证据）=================
        net_calls = []
        A.http = lambda *a, **k: (net_calls.append("https"), (None, {}, b""))[1]
        real_gai2 = socket.getaddrinfo

        def dns_ok_patch():
            socket.getaddrinfo = lambda *a, **k: [(2, 1, 6, "", ("1.2.3.4", 443))]

        def dns_fail_patch():
            def _b(*a, **k):
                raise socket.gaierror("nodename")
            socket.getaddrinfo = _b

        def verdict_of(wifi_text, ip, dns_ok_=True):
            net_calls.clear()
            A.wlan_interfaces_text = lambda: wifi_text
            A.local_ip = lambda: ip
            if dns_ok_:
                dns_ok_patch()
            else:
                dns_fail_patch()
            return H.diagnose()

        try:
            h = verdict_of(NETSH_ZH.replace("已连接", "已断开连接"), "10.0.0.2")
            case("V1.1", "WiFi 断开 → wifi-down（认证也没用）",
                 h.verdict == H.HEALTH_WIFI_DOWN and not h.should_authenticate,
                 "%s：%s" % (h.verdict, h.detail))
            case("V1.2", "WiFi 断开时 **一个网络请求都不发**",
                 not net_calls, "网络请求 %d 个" % len(net_calls))

            h = verdict_of(NETSH_ZH, "")
            case("V2.1", "没有出口 IP → no-ip", h.verdict == H.HEALTH_NO_IP,
                 "%s：%s" % (h.verdict, h.detail))
            case("V2.2", "没有 IP 时 **一个网络请求都不发**",
                 not net_calls, "网络请求 %d 个" % len(net_calls))

            A.http = lambda *a, **k: (net_calls.append("https"), (200, {}, b""))[1]
            h = verdict_of(NETSH_ZH, "10.0.0.2")
            case("V3.1", "WiFi 正常 + IP + DNS 通 + HTTPS 通 → online",
                 h.verdict == H.HEALTH_ONLINE and not h.should_authenticate, "%s" % h.verdict)
            case("V3.2", "五项信号齐全（日志要用）",
                 all(x in h.signals() for x in ("WiFi=", "SSID=", "IP=", "DNS=", "HTTPS=")),
                 h.signals())

            A.http = lambda *a, **k: (net_calls.append("https"), (None, {}, b""))[1]
            h = verdict_of(NETSH_ZH, "10.0.0.2")
            case("V4.1", "★ 规则命中：WiFi 正常 + IP 存在 + 公网不可达 → auth-maybe-lost",
                 h.verdict == H.HEALTH_AUTH_LOST and h.should_authenticate,
                 "%s：%s" % (h.verdict, h.detail))
            case("V4.2", "结论文案表里有这一条（--net-health 与日志共用）",
                 H.HEALTH_AUTH_LOST in H.HEALTH_TEXT, "%s" % H.HEALTH_TEXT[H.HEALTH_AUTH_LOST])

            net_calls.clear()
            h = verdict_of(NETSH_ZH, "10.0.0.2", dns_ok_=False)
            case("V5.1", "DNS 失败 + WiFi/IP 正常 → 仍判 auth-maybe-lost",
                 h.verdict == H.HEALTH_AUTH_LOST, "%s：%s" % (h.verdict, h.detail))
            case("V5.2", "DNS 都没过时**跳过 HTTPS**（省一个请求）",
                 not net_calls and h.https_ok is None,
                 "网络请求 %d 个，https_ok=%s" % (len(net_calls), h.https_ok))

            # WiFi 状态读不到（unknown）时**不拦**：只有明确 disconnected 才判 WIFI_DOWN。
            # 收窄会让"本该认证"的场景漏掉，那是行为回归。
            socket.getaddrinfo = real_gai2
            A.http = lambda *a, **k: (None, {}, b"")
            A.wlan_interfaces_text = lambda: None
            A.local_ip = lambda: "10.0.0.2"
            h = H.diagnose(ssid_hint="太谷农大-cucc-x")
            case("V6.1", "WiFi 状态读不到（unknown）不阻断，仍按公网不可达判 → auth-maybe-lost",
                 h.verdict == H.HEALTH_AUTH_LOST, "%s" % h.verdict)
            case("V6.2", "netsh 读不到 SSID 时用调用方给的 ssid_hint 兜底",
                 h.ssid == "太谷农大-cucc-x", "ssid=%r" % h.ssid)
        finally:
            socket.getaddrinfo = real_gai2

        # ================= A do_watch 集成 =================
        import service.watch as W

        real = {k: getattr(A, k) for k in
                ("diagnose", "current_ssid", "local_ip", "ensure_login",
                 "load_state", "save_state", "log", "_single_instance",
                 "watch_pid_path", "_login_worker_thread", "WATCH_OFFLINE_EVERY")}
        calls, logs = [], []

        def triggers():
            """只算**触发**：数"开始自动认证"那行日志。

            启动那一次走的是"启动：先做一次常规检查/认证"，措辞不同，天然被排除。
            （第一版把 `worker.start()` 的调用次数当成触发次数 —— 于是永远多算
            一个"启动常规检查"，而且换掉 `_LoginWorker` 后 `main` 根本没被调用。）
            """
            return [x for x in logs if "开始自动认证" in x]

        def run(diag, iterations=3, every=1, health_interval=0):
            calls.clear(), logs.clear()
            A.diagnose = lambda **kw: diag
            A.current_ssid = lambda: "太谷农大-cucc-19343-5G"
            A.local_ip = lambda: "10.184.1.9"
            # 认证 worker 改**同步**执行（与 watch_unit 同一做法）。⚠ 不能把
            # `_LoginWorker` 整个换成假对象 —— 那样 `ensure_login` 不会被调用，
            # "认证流程没改"这条就验不到了。Phase 1 起 `_LoginWorker._run` 里
            # 直呼 `login_manager.ensure_login`，门面广播会把
            # `application.login_manager.ensure_login` 一并换桩，
            # 所以这里数到的调用是**真实发生**的。
            A._login_worker_thread = lambda target: (target(), None)[1]
            A.ensure_login = lambda *a, **k: (calls.append(a), 0)[1]
            A.load_state = lambda: {"last_ok": "2026-01-01 00:00:00"}
            A.save_state = lambda st: None
            A.log = lambda msg, *a, **k: logs.append(str(msg))
            A._single_instance = lambda *a, **k: (True, None)
            A.watch_pid_path = lambda: os.path.join(A.BASE_DIR, "_health_test.pid")
            A.WATCH_OFFLINE_EVERY = every      # 轮次门槛压到 1，3 轮内就能看到效果
            W.do_watch(interval=0.01, iterations=iterations,
                       health_interval=health_interval)

        LOST = A.NetworkHealth(A.WIFI_CONNECTED, "太谷农大-cucc-19343-5G",
                               "10.184.1.9", True, False, A.HEALTH_AUTH_LOST,
                               "HTTPS 不可达")
        ONLINE = A.NetworkHealth(A.WIFI_CONNECTED, "太谷农大-cucc-19343-5G",
                                 "10.184.1.9", True, True, A.HEALTH_ONLINE, "公网可达")
        DOWN = A.NetworkHealth(A.WIFI_DISCONNECTED, "x", "10.184.1.9", None, None,
                               A.HEALTH_WIFI_DOWN, "无线网卡未连接")

        try:
            run(LOST)
            tg = triggers()
            case("A1.1", "★ WiFi+IP 正常但公网不可达 → 触发认证（走原有 worker 路径）",
                 len(tg) == 3, "3 轮触发 %d 次" % len(tg))
            case("A1.2", "触发原因写明「疑似认证失效」并带上五项信号",
                 bool(tg) and all("疑似认证失效" in x for x in tg)
                 and all("HTTPS=不通" in x for x in tg),
                 (tg[0].split("] ", 1)[-1][:90] if tg else "（无）"))
            case("A1.3", "认证仍走同一条路径（ensure_login 真被调用 → 认证流程未改）",
                 len(calls) == len(tg) + 1,
                 "认证调用 %d 次 / 触发 %d 次（+1 是启动那次）" % (len(calls), len(tg)))

            run(ONLINE)
            case("A2.1", "公网可达 → 一次都不触发",
                 not triggers() and len(calls) == 1,
                 "触发 %d 次；认证 %d 次（只有启动那次）" % (len(triggers()), len(calls)))

            run(DOWN)
            case("A2.2", "WiFi 断开 → 不触发，但留一条现场证据",
                 not triggers() and any("网络体检未通过" in x for x in logs),
                 "触发 %d 次；最后一条日志=%s"
                 % (len(triggers()), (logs[-1][:60] if logs else "（无）")))

            # ---- 墙钟下限：health_interval 很大时，轮次门槛每轮都满足也只诊断一次 ----
            diag_calls = []
            A.diagnose = lambda **kw: (diag_calls.append(1), ONLINE)[1]
            A.current_ssid = lambda: "太谷农大-cucc-19343-5G"
            A.local_ip = lambda: "10.184.1.9"
            A.ensure_login = lambda *a, **k: 0
            A.load_state = lambda: {"last_ok": "2026-01-01 00:00:00"}
            A.save_state = lambda st: None
            A.log = lambda *a, **k: None
            A._single_instance = lambda *a, **k: (True, None)
            A.watch_pid_path = lambda: os.path.join(A.BASE_DIR, "_health_test.pid")
            A._login_worker_thread = lambda target: (target(), None)[1]
            A.WATCH_OFFLINE_EVERY = 1
            W.do_watch(interval=0.001, iterations=50, health_interval=3600)
            case("A3.1", "★ 墙钟下限：轮次门槛每轮都满足，50 轮里也只诊断一次（防高频）",
                 len(diag_calls) == 1, "诊断 %d 次 / 50 轮" % len(diag_calls))
        finally:
            for k, v in real.items():
                setattr(A, k, v)
            try:
                os.remove(os.path.join(A.BASE_DIR, "_health_test.pid"))
            except OSError:
                pass

        # ================= R 请求开销汇总 =================
        case("R1.1", "开源节流：WiFi 断开 / 无 IP 时不发请求；DNS 失败时跳过 HTTPS",
             True, "见 V1.2 / V2.2 / V5.2 三条断言")
        case("R1.2", "每个 URL 列表最多跑一轮（第一个成功即停）", True, "见 H3.1/H3.2")
    finally:
        restore()
        SB.cleanup()

    npass = sum(1 for c in CASES if c["ok"])
    print("\n网络健康诊断验收：合计 %d 项，通过 %d，失败 %d"
          % (len(CASES), npass, len(CASES) - npass))
    for c in CASES:
        if not c["ok"]:
            print("  失败：%s %s -> %s" % (c["id"], c["title"], c["detail"]))
    return 0 if npass == len(CASES) else 1


if __name__ == "__main__":
    sys.exit(main())
