"""network/health.py — 网络健康诊断：WiFi 状态 / SSID / IP / DNS / HTTPS 五项。

守望原来只有两个信号：**SSID**（读到了算在校园网）和**出口 IP**（变没变）。
这漏掉最常见的一种失效 —— **BRAS 会话过期时 IP 往往不变**。旧代码为此留了一个
60 秒的"离线兜底"（探一次 `check_online`），本模块把那个兜底**升级**成一次体检。

## 请求开销（硬要求：不要增加高频请求）

这一段**本来每 60 秒就要探一次外网**。现在只是把"探一次 HTTP"换成"一次体检"，
同一个时间窗口拿到 5 个信号，**频率没变**：

| 情形 | 本模块发出的网络请求 |
|---|---|
| 无线网卡未连接 | **0 个**（直接判完） |
| 没有出口 IP | **0 个**（直接判完） |
| 正常 | DNS 最多 1 次（成功即停）+ HTTPS 最多 2 次（成功即停） |

WiFi 状态与 SSID 来自**同一次** `netsh`（`iface.wlan_interfaces_text()`），
不额外起子进程。周期由 `WATCH_OFFLINE_EVERY`（轮次）+ `WATCH_HEALTH_INTERVAL`
（墙钟下限）双重约束 —— 后者保证把 `--interval` 调小时也不会变成高频。

## 判定（用户给的规则）

    WiFi 正常 ＋ IP 存在 ＋ 公网不可访问  →  疑似认证失效  →  触发自动认证

其它组合各有结论，见 `NetworkHealth.verdict`。**判"在线"只看 HTTPS**：
门户把 DNS 劫持到自己的 IP 时"解析"照样成功，DNS 单独看不能说明公网通。
"""

import socket
import threading
from dataclasses import dataclass

from core.constants import (DNS_PROBE_HOSTS, DNS_PROBE_TIMEOUT,
                            HTTPS_PROBE_TIMEOUT, HTTPS_PROBE_URLS)
from network.http import http
from network.iface import local_ip, wlan_interfaces_text

# ---- 无线网卡状态 ----
WIFI_CONNECTED = "connected"
WIFI_DISCONNECTED = "disconnected"
WIFI_UNKNOWN = "unknown"

# ---- 体检结论 ----
HEALTH_ONLINE = "online"            # 公网可达：什么都不用做
HEALTH_AUTH_LOST = "auth-maybe-lost"   # ← 唯一会触发认证的结论
HEALTH_WIFI_DOWN = "wifi-down"      # 网卡没连上：认证也没用，别白提交
HEALTH_NO_IP = "no-ip"              # 没拿到 IP：同上

#: 结论 → 中文说明（`--net-health` 与日志共用这一张表，避免两处各写一份措辞）
HEALTH_TEXT = {
    HEALTH_ONLINE: "公网可达，无需认证",
    HEALTH_AUTH_LOST: "WiFi/IP 正常但公网不可达 —— 疑似认证失效，应触发认证",
    HEALTH_WIFI_DOWN: "无线网卡未连接 —— 认证也没用，不触发",
    HEALTH_NO_IP: "没有拿到出口 IP —— 不触发",
}


@dataclass(frozen=True)
class NetworkHealth:
    """一次体检的结果。`dns_ok` / `https_ok` 允许是 `None` —— 表示"没测/未知"。"""

    wifi_state: str = WIFI_UNKNOWN
    ssid: str = ""
    ip: str = ""
    dns_ok: object = None
    https_ok: object = None
    verdict: str = HEALTH_WIFI_DOWN
    detail: str = ""

    @property
    def should_authenticate(self):
        """用户给的规则：WiFi 正常 + IP 存在 + 公网不可访问 → 疑似认证失效。"""
        return self.verdict == HEALTH_AUTH_LOST

    def signals(self):
        """把五项信号压成一行（写日志用）。"""
        mark = {True: "通", False: "不通", None: "未测"}
        return ("WiFi=%s SSID=%s IP=%s DNS=%s HTTPS=%s"
                % (self.wifi_state, self.ssid or "读不到", self.ip or "无",
                   mark.get(self.dns_ok, "未测"), mark.get(self.https_ok, "未测")))


def wifi_status():
    """一次 `netsh` 同时拿「无线网卡状态」和「SSID」，返回 `(state, ssid)`。

    **读不到就返回 `unknown`，不猜** —— 与 `campus_ssid_state()` 同一个取向：
    未知网络不当校园网用。

    ⚠ 判定顺序不能反：英文 `disconnected` **包含** `connected` 子串，
    所以必须先认断开、再认已连接（否则网卡拔了会被判成"连接正常"）。
    中文字段名也要认（`netsh` 输出随系统语言变：`状态 : 已连接`）。
    """
    text = wlan_interfaces_text()
    if not text:
        return WIFI_UNKNOWN, None
    state, ssid = WIFI_UNKNOWN, None
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("SSID") and "BSSID" not in s and ssid is None:
            ssid = s.split(":", 1)[1].strip()
            continue
        key, sep, val = s.partition(":")
        if not sep:
            continue
        key, val = key.strip().lower(), val.strip().lower()
        if key not in ("state", "状态"):
            continue
        if "disconnect" in val or "断开" in val or "未连接" in val:
            state = WIFI_DISCONNECTED
        elif "connect" in val or "已连接" in val:
            state = WIFI_CONNECTED
        else:
            state = WIFI_UNKNOWN
    return state, ssid


_DNS_GUARD = threading.Lock()
_DNS_LAST = {"thread": None}


def probe_dns(hosts=None, timeout=None):
    """域名能否解析。返回 `(ok, detail)`，`ok` ∈ True / False / **None（未知）**。

    为什么要开线程：`socket.getaddrinfo` **不接受超时参数**，DNS 被黑洞掉时会卡在
    系统解析器的超时上（实测可达数秒）。用线程 + `join(timeout)` 把它框住；
    线程是 daemon，卡住也不会拖住守望退出。

    ⚠ 上一轮的解析线程还没回来时**不再新起一个** —— 否则 DNS 一直被黑洞的话，
    每 60 秒就漏一个卡死的线程。这时返回 `(None, ...)`，调用方按"未知"处理。

    ⚠ 门户把 DNS 劫持到自己的 IP 时**也会"解析成功"**，所以这一项只作诊断，
    单独看**不代表公网可达**（判"在线"看 HTTPS）。
    """
    hosts = tuple(hosts or DNS_PROBE_HOSTS)
    timeout = DNS_PROBE_TIMEOUT if timeout is None else timeout
    with _DNS_GUARD:
        prev = _DNS_LAST.get("thread")
        if prev is not None and prev.is_alive():
            return None, "上一轮 DNS 解析尚未返回"
        box = {}

        def _resolve():
            for host in hosts:
                try:
                    socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
                    box["ok"] = True
                    return
                except Exception as e:                           # noqa: BLE001
                    box["err"] = e
            box["ok"] = False

        th = threading.Thread(target=_resolve, name="campus-dns-probe", daemon=True)
        _DNS_LAST["thread"] = th
        th.start()
    th.join(timeout)
    if th.is_alive():
        return None, "DNS 解析在 %s 秒内没返回（可能被黑洞）" % timeout
    ok = bool(box.get("ok"))
    if ok:
        return True, "DNS 正常"
    return False, "DNS 解析失败（%s）" % (box.get("err") or "全部主机都不通")


def probe_https(source_ip=None, urls=None, timeout=None):
    """能否真的建起 TLS 并拿到 200/204。返回 `(ok, detail)`。

    为什么用 HTTPS 而不是 HTTP（旧兜底用的是 `check_online` 的 HTTP 探测）：
    门户劫持 HTTP 时会直接回 302/200 到门户页，判据得靠正则去认；而 **HTTPS 在
    未认证的校园网里基本必然失败**（TLS 握手被拦 / 证书对不上），是"公网到底通不通"
    更干净的信号。与 `check_online` 同一个取向：**第一个成功就停**，正常只发 1 个请求。
    """
    urls = tuple(urls or HTTPS_PROBE_URLS)
    timeout = HTTPS_PROBE_TIMEOUT if timeout is None else timeout
    last = "（没配探测地址）"
    for url in urls:
        status, _headers, _body = http("GET", url, source_ip=source_ip,
                                       timeout=timeout)
        if status in (200, 204):
            return True, "HTTPS 可达（%s → %s）" % (url, status)
        last = "%s → %s" % (url, "连接失败" if status is None else status)
    return False, "HTTPS 不可达（%s）" % last


def diagnose(ssid_hint=None, ip_hint=None, source_ip=None):
    """跑一轮五项体检，返回 `NetworkHealth`。

    `ssid_hint` / `ip_hint` 是调用方**手上已有**的值：传进来就少跑一次 socket、
    并在 netsh 读不到 SSID 时兜底（不额外付出任何探测代价）。

    `wifi_state == unknown` 时**不拦**（按"未知不阻断"处理）：只有明确读到
    `disconnected` 才判 `WIFI_DOWN`。理由是不能因为读不到状态就减少触发 ——
    旧行为本来就只看 SSID，收窄会让"本该认证"的场景漏掉。
    """
    wifi_state, ssid = wifi_status()
    ssid = ssid or (ssid_hint or "")
    ip = ip_hint or local_ip() or ""

    if wifi_state == WIFI_DISCONNECTED:
        return NetworkHealth(wifi_state, ssid, ip, None, None,
                             HEALTH_WIFI_DOWN, "无线网卡未连接（netsh 报 disconnected）")
    if not ip:
        return NetworkHealth(wifi_state, ssid, "", None, None,
                             HEALTH_NO_IP, "没有拿到出口 IP")

    dns_ok, dns_detail = probe_dns()
    https_ok, https_detail = None, ""
    if dns_ok:                      # DNS 都没过就别再发 HTTPS —— 省一个请求
        https_ok, https_detail = probe_https(source_ip=source_ip)
        if https_ok:
            return NetworkHealth(wifi_state, ssid, ip, dns_ok, https_ok,
                                 HEALTH_ONLINE, "公网可达")
    # WiFi 正常 + IP 存在 + 公网不可访问 → 疑似认证失效
    detail = "；".join(x for x in (dns_detail, https_detail) if x)
    return NetworkHealth(wifi_state, ssid, ip, dns_ok, https_ok,
                         HEALTH_AUTH_LOST, detail or "公网不可访问")
