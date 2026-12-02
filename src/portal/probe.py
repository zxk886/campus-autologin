"""portal/probe.py

门户协议层：AILK 门户探测、RSA 加密、验证码 OCR、登录提交。

由 src/autologin.py 机械搬移而来（2026-10-01 分层重构），
**函数体未做任何改写**；跨模块依赖由工具按 AST 引用自动生成。
"""

import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

from core.constants import (FALLBACK_PARAMS, PROBE_FAST_DEADLINE, PROBE_TIMEOUT,
                            PROBE_TOTAL_DEADLINE, PROBE_URLS)
from core import settings as _S
from core.logio import log
from network.health import HEALTH_NO_IP, HEALTH_ONLINE, HEALTH_WIFI_DOWN
from network.http import http
from network.iface import local_ip


_PORTAL_RE = re.compile(r"https?://[^\s\"'<>]*?/index\.wlan\?[^\s\"'<>]*", re.I)
def _params_from_url(url):
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
    low = {k.lower(): v[0] for k, v in q.items() if v}
    if not low.get("wlanuserip"):
        return None
    return {
        "wlanuserip": low["wlanuserip"],
        "wlanacname": low.get("wlanacname") or FALLBACK_PARAMS["wlanacname"],
        "wlanacip": low.get("wlanacip") or FALLBACK_PARAMS["wlanacip"],
        "ssid": low.get("ssid") or FALLBACK_PARAMS["ssid"],
    }
def _classify_probe(url, status, headers, body):
    """把**单个**探针的响应归成四类证据之一。返回 `(kind, portal_url)`。

    `kind` 取值：
      · `portal` 认出校园门户（`Location` 含 `index.wlan`，或正文/跳转里有门户 URL）
      · `strong` `200 / 204` —— 拿到真实内容且**没被劫持**，这才算"已在线"
      · `weak`   有真实 HTTP 响应（404 / 非门户 3xx / 其它），说明链路通，但**不足以判在线**
      · `none`   探测失败（超时 / DNS / 连接被拒 …）

    ## 为什么把判定抽成独立函数

    并发之后"谁先回来"是不确定的，而**判定规则必须与串行时代逐字一致**。
    抽成纯函数才能把它逐条钉进离线断言（`unit_core` 的判定矩阵）；否则改并发时
    很容易顺手把判据也放松了 —— 而判据一放宽就会**静默漏认证**（门户用非
    `index.wlan` 的地址拦人时会被当成"在线"，用户上不了网而脚本以为一切正常），
    那比"多认证一次"重得多。
    """
    if status is None:
        return "none", None
    loc = headers.get("Location") or headers.get("location") or ""
    if loc and "index.wlan" in loc:
        return "portal", urllib.parse.urljoin(url, loc)
    text = (body or b"").decode("utf-8", "ignore")
    m = _PORTAL_RE.search(text) or _PORTAL_RE.search(loc)
    if m:
        return "portal", m.group(0)
    if status in (200, 204):
        return "strong", None
    return "weak", None
# ---- 探测证据模型（2026-10-03 审计 F11 / 优化 briefing §三）--------------------
#: 三个状态。**刻意不设 `OFFLINE`** —— 理由见 `ProbeEvidence` 的类说明。
PROBE_ONLINE = "online"                   # 强证据：某个探针回了 200 / 204
PROBE_CAPTIVE_PORTAL = "captive-portal"   # 捕到门户重定向（明确未联网）
PROBE_UNKNOWN = "unknown"                 # 其余（弱证据 / 无证据 / 混合）
@dataclass(frozen=True)
class ProbeEvidence:
    """一次探测的**内部**证据模型；`check_online()` 是它上面的兼容层。

    ## 为什么是三态而不是"在线 / 离线"

    真实的证据**不是二值的**：强在线证据、门户证据、弱证据（404 / 非门户 3xx）、
    完全没有响应 —— 四类。把它们压成 `True/False` 会丢掉"到底看到了什么"，
    排查时无法区分"网络不通"与"网络通但被门户劫持"。

    **刻意不提供 `OFFLINE` 这个状态**：本项目的三个探针**全是外网地址**，
    所以"没有任何响应"恰恰是**未认证的常态**（包被静默丢弃），把它叫"离线"
    会暗示"网络故障"。内部叫 `UNKNOWN`，而**外部语义不变** ——
    `check_online()` 仍然返回 `(False, None)`，调用方一个都不用改。
    """

    state: str = PROBE_UNKNOWN
    portal_url: str = ""
    source: str = ""                 # 给出结论的那个探针（url）
    http_status: object = None       # 它的 HTTP 状态码
    elapsed_ms: int = 0              # 本次探测从发起到收口的墙钟耗时
    reason: str = ""                 # 人可读的"为什么落到这个状态"
    weak_seen: tuple = field(default_factory=tuple)   # ((url, status), …) 弱证据
    #: 三个探针里**有没有拿到过真实响应**（`none` = 探测失败，不算响应）。
    #:
    #: 2026-10-04 新增。它回答的是「还值不值得继续等」：**一个真实响应都没有时，
    #: 等到点也不会有** —— 实测未认证就是"三址全黑洞"（包被静默丢弃），而
    #: `check_online()` 会把它压成 `(False, None)`，与"有弱证据"无法区分。
    #: 调用方（`login_manager` 的离线复查退避）据此提前收口，避免无意义地
    #: 把 4s + 8s 睡满。⚠ 默认 True 是**保守值**（宁可多等，不漏认证）。
    has_response: bool = True

    def as_pair(self):
        """**兼容** `check_online()` 的二值返回：`(是否已联网, 门户 URL 或 None)`。

        这层映射是**契约的搬运工**，判定规则不在这里 —— 只做形状转换。
        """
        if self.state == PROBE_ONLINE:
            return True, None
        if self.state == PROBE_CAPTIVE_PORTAL:
            return False, self.portal_url or None
        return False, None
def _pick_evidence(found, elapsed_ms=0):
    """把"已到达的证据"折成 `ProbeEvidence`（`found` 是按**到达顺序**的三元组）。

    按到达顺序取（并发下的 FIRST_COMPLETED）：`portal` 与 `strong` 都是结论，
    谁先到谁说了算；`weak` / `none` 不构成结论 —— 它们只让调用方**继续等**。
    这正是"404 先到不能就此判在线，门户才是否认证的铁证"那条边界的实现。
    """
    weak = tuple((u, s) for (k, _p, s, u) in found if k == "weak")
    for kind, purl, status, purl_url in found:
        if kind == "portal":
            return ProbeEvidence(PROBE_CAPTIVE_PORTAL, purl or "", source=purl_url,
                                http_status=status, elapsed_ms=int(elapsed_ms),
                                reason="捕到门户重定向（明确未联网）", weak_seen=weak,
                                has_response=True)
        if kind == "strong":
            return ProbeEvidence(PROBE_ONLINE, "", source=purl_url,
                                http_status=status, elapsed_ms=int(elapsed_ms),
                                reason="拿到 200/204（唯一强在线证据）", weak_seen=weak,
                                has_response=True)
    if weak:
        _why = "只有弱证据 %d 条（%s），不足以判在线" % (
            len(weak), "、".join("%s→%s" % (u, s) for u, s in weak[:3]))
    else:
        _why = "三个探针都没有响应（未认证的常见形态：包被静默丢弃）"
    return ProbeEvidence(PROBE_UNKNOWN, reason=_why,
                        elapsed_ms=int(elapsed_ms), weak_seen=weak,
                        # ⚠ 只有「弱证据也没有」才是真正的**一个响应都没有**。
                        #   弱证据（404 / 非门户 3xx）也是真实响应，仍值得继续等。
                        has_response=bool(weak))
#: 在飞的探针线程数（**只用于可观测性**，不参与任何判定）。
#: 为什么要它：阻塞 socket 取消不了，探测只能"不再等"；万一以后有人在轮询里
#: 高频调 `check_online`，线程堆积会在日志里可见，而不是无声无息。
_INFLIGHT = {"n": 0}
_INFLIGHT_LOCK = threading.Lock()
def collect_probe_evidence(source_ip=None, timeout=PROBE_TIMEOUT):
    """跑一轮三探针并发探测，返回 `ProbeEvidence`（**内部**证据模型）。

    ## 2026-10-02：三探针**并发** + 分级收口（原为串行，最坏 3×timeout）

    改动的唯一理由是耗时。未认证时三个地址的包会被**静默丢弃**，串行实现只能一个
    一个等满 `timeout` —— 实测 3×6 = **18.02 秒**，而这十几秒里**一个新信息都不会
    产生**。并发之后总耗时由 deadline 封顶、与探针个数解耦：实测 **18.02 s → 1.2 s**。

    **判定规则一个字没改**（原样搬进 `_classify_probe`）：仍然只有 200/204 才算已在线。
    刻意**不**放宽成"任何真实响应都算在线" —— 那会在门户用别的地址拦人时造成
    **静默漏认证**，比多认证一次重得多。

    收口分两级（`PROBE_FAST_DEADLINE` / `PROBE_TOTAL_DEADLINE`）：
      · 拿到强证据(200/204) 或 门户证据 → **立刻返回**，不等其余探针；
      · 到 FAST 时点仍**一个响应都没有** → 立刻判未认证（继续等也不会有证据）；
      · 已拿到弱证据（有真实响应但下不了结论）→ 等到 TOTAL 再收口。

    ⚠ **剩余探针不会被取消**：`urllib` 走的是阻塞 socket，Python 无法中断它。
    这里只能做到"**不再等**它们" —— 线程是 daemon、不写任何共享状态、不提交认证，
    会在自己的 socket 超时内自然结束。别把"提前返回"误读成"提前中止了请求"。
    每次调用最多起 3 个短命线程；生产调用频率实测为"一次认证 5 次"。

    2026-10-03：返回值从二值 `(bool, url)` 换成 `ProbeEvidence`，
    `check_online()` 变成它上面的兼容层（外部语义逐字不变）。
    """
    fast = float(PROBE_FAST_DEADLINE)
    total = max(fast, float(PROBE_TOTAL_DEADLINE))
    cv = threading.Condition()
    found = []                     # [(kind, portal_url, status, probe_url), …] 按到达顺序
    t0 = time.time()

    def _probe(url):
        with _INFLIGHT_LOCK:
            _INFLIGHT["n"] += 1
        try:
            try:
                status, headers, body = http("GET", url, source_ip=source_ip,
                                             timeout=timeout)
            except Exception:                            # noqa: BLE001
                status, headers, body = None, {}, b""    # 宁可当"无证据"，也不让线程炸掉
            kind, purl = _classify_probe(url, status, headers, body)
            log("[探测] %s → %s（%.0f ms）" % (url, kind, (time.time() - t0) * 1000),
                echo=False, level="debug")
            with cv:
                found.append((kind, purl, status, url))
                cv.notify_all()
        finally:
            with _INFLIGHT_LOCK:
                _INFLIGHT["n"] -= 1

    for i, url in enumerate(PROBE_URLS):
        threading.Thread(target=_probe, args=(url,), daemon=True,
                         name="campus-portal-probe-%d" % (i + 1)).start()
    with _INFLIGHT_LOCK:
        _inflight_now = _INFLIGHT["n"]
    if _inflight_now > len(PROBE_URLS):
        # 本轮之外还有别的探针在飞 ⇒ 调用方在并发/高频探测。阻塞 socket 取消不了，
        # 所以要让它**可见**（默认 info 级别下不输出，排查时打开 log.level=debug 即可）。
        log("[探测] 同时在飞的探针 %d 个（本轮 %d）—— 调用方可能在并发/高频探测"
            % (_inflight_now, len(PROBE_URLS)), echo=False, level="debug")

    fast_at, deadline = t0 + fast, t0 + total
    n_probe = len(PROBE_URLS)
    with cv:
        while True:
            _elapsed = (time.time() - t0) * 1000
            ev = _pick_evidence(found, _elapsed)
            if ev.state != PROBE_UNKNOWN:
                log("[探测] 收口：%s（证据 %d 条，用时 %.0f ms）"
                    % (ev.state, len(found), _elapsed), echo=False, level="debug")
                return ev
            # "有没有拿到过**真实响应**"（`none` 是探测失败，不算响应）。
            # 它决定"还值不值得等"：一个真实响应都没有时，等到点也不会有 —— 实测
            # 未认证（三址全黑洞）就是这种形态，此时在 FAST 收口即可。
            has_response = any(k != "none" for (k, _p, _s, _u) in found)
            now = time.time()
            if len(found) >= n_probe:
                break            # 三个都回来了，不会再有新证据（DNS 快失败就是这种）
            if now >= deadline:
                break
            if not has_response and now >= fast_at:
                break
            cv.wait(max(0.0, (deadline if has_response else fast_at) - now))
    _elapsed = (time.time() - t0) * 1000
    ev = _pick_evidence(found, _elapsed)
    log("[探测] 收口：unknown（证据 %d 条，用时 %.0f ms，等满了 %s deadline）"
        % (len(found), _elapsed,
           "TOTAL" if any(k != "none" for (k, _p, _s, _u) in found) else "FAST"),
        echo=False, level="debug")
    return ev
def check_online(source_ip=None, timeout=PROBE_TIMEOUT, with_evidence=False):
    """**兼容层**：返回 `(是否已联网, 捕获到的门户重定向URL 或 None)`。

    2026-10-03 起本函数只是 `collect_probe_evidence()` 上面的一层**形状转换**
    （`ProbeEvidence.as_pair()`）：判定规则全部在证据模型里，这里**不含任何判据**。
    外部语义与 2026-10-02 **逐字一致** ——
      · 只有 200/204 才算已联网
      · 捕到门户 → `(False, 门户URL)`
      · 其余（弱证据 / 无证据）→ `(False, None)`
    ⚠ 尤其注意：**弱证据绝不会被当成在线**。判据一放宽就会**静默漏认证**
    （门户用非 `index.wlan` 的地址拦人时被当成"在线"，用户上不了网而脚本以为正常），
    那比"多认证一次"重得多。

    ## `with_evidence=True`（2026-04，为冷启动优化）
    唯一需要 `has_response`（"三个探针有没有拿到过真实响应"）的调用方是
    `login_manager` 的离线复查退避块：**探针一个响应都没有时**（= 未认证的常态，
    包被静默丢弃）再等 4s+8s 毫无意义，据此提前收口。
    ⚠ **默认 False ⇒ 返回值与调用形态逐字不变**，既有调用方一个都不用改；
    `unit_core` / `watch_unit` / `live_verify_unit` 的桩也已做成**行为等价**的双形态
    （见 `sandbox_util.Stubs.install(has_response=…)`）。
    """
    ev = collect_probe_evidence(source_ip, timeout)
    return ev if with_evidence else ev.as_pair()
def resolve_portal(source_ip=None, probe=None):
    """返回 (portal_base, params)。优先用真实重定向里的参数。

    `probe` 是调用方**已经探测过的结果** `(是否在线, 门户URL)`：传了就不再探测。
    这个结果在 main() 里本来就在手上 —— 为了同样的信息再探一遍纯属白等，
    这里只是把结果传进来复用。不传（None）就自己探一次，给需要"重新探"的场景用。
    """
    if probe is None:
        probe = check_online(source_ip)
    portal_url = probe[1]
    if portal_url:
        p = _params_from_url(portal_url)
        if p:
            sp = urllib.parse.urlsplit(portal_url)
            return "%s://%s" % (sp.scheme, sp.netloc), p
    params = dict(FALLBACK_PARAMS)
    params["wlanuserip"] = source_ip or local_ip() or ""
    # Phase 3：兜底门户地址走配置中枢（①CLI > ②env > ③config.json > ④常量）。
    # ⚠ 不能用 `from core.constants import PORTAL_BASE` 那种 import 期绑定 ——
    #   一是那样就绕过了配置链，二是验收沙箱的 `A.PORTAL_BASE = x` 会失去作用
    #   （全仓约定是"可打桩的名字必须**调用时**解析"，见 autologin 的属性广播注释）。
    #   `portal_base()` 内部正是 `getattr(core.constants, "PORTAL_BASE")`。
    return _S.portal_base(), params
def portal_index_url(portal_base, params):
    return "%s/index.wlan?%s" % (portal_base, urllib.parse.urlencode(params))
def portal_state(source_ip=None, probe=None, health=None):
    """门户状态快照（**可能发网络请求**，返回 dict：state / text / portal_base / has_params）。

    `state` 四态：
      · `online`       已能上公网，无须认证（`check_online` 成功）
      · `need-auth`    捕获到了门户（`index.wlan` 重定向）→ 认证链路正常，只差提交
      · `unreachable`  连门户都够不着（没重定向、也没在线）
      · `unknown`      没测（浅探测模式）

    省请求的两条短路（与 `network.health` 同一取向：**能不探就不探**）：
      · 传 `health` 且结论是"公网可达" → 直接判 `online`，**一个请求都不发**；
      · 传 `health` 且网卡没连 / 没 IP → 直接判 `unreachable`，同样不发请求
        （这两个前提下探测必然失败，白等一轮 deadline）。
      · 传 `probe`（`check_online` 的结果）时复用，不再探第二遍。

    判"待认证"的**依据是重定向里的 `wlanuserip`**：只有捕到带参数的 `index.wlan`
    才说明门户认得出这台设备、能给出认证参数 —— 这正是 `resolve_portal()` 要的东西。
    捕到重定向但参数不全时也算 `need-auth`，只是 `has_params=False`（如实上报，
    别为了让文案好看就假装参数齐了 —— 那会让界面把"必然失败的认证"当成可提交）。

    ## 返回 dict 的第五个键：`probe_ms`（2026-10-06 Phase 2-A 新增）

    **口径 B** 的门户探测耗时（毫秒，`int`）—— 供 `/api/status` 的
    `network.probe_ms` 接出（ADR v1.1 §5.2 / D-8 裁定它归 `network` 段）。
    语义 = `ProbeEvidence.elapsed_ms`：一轮三探针从起线程到收口的墙钟，
    **含** DNS/TCP/TLS/HTTP 首包与收口等待，**不含**凭据解密与门户参数解析。

    `None` = **本轮没有做门户探测**（**不是 0** —— 0 与"测得极快"无法区分）：
      · 上面两条 `health` 短路（已在线 / 网卡没连 / 没 IP）⇒ 一个请求都没发；
      · 调用方传了 `probe=` 复用已有结果 ⇒ 本轮没有"本次耗时"。
    判定规则、探测次数、耗时特性**都没有改变** —— 只是不再把已算出的耗时丢掉。
    """
    probe_ms = None
    if health is not None:
        verdict = getattr(health, "verdict", "")
        if verdict == HEALTH_ONLINE:
            return {"state": "online", "text": "已在线（免认证）",
                    "portal_base": "", "has_params": False, "probe_ms": probe_ms}
        if verdict in (HEALTH_WIFI_DOWN, HEALTH_NO_IP):
            return {"state": "unreachable",
                    "text": "不可达（%s）" % (getattr(health, "detail", "") or "没有网络"),
                    "portal_base": "", "has_params": False, "probe_ms": probe_ms}
    if probe is None:
        # 2026-10-06 Phase 2-A：**不丢耗时**。
        # 用文档化的 `with_evidence=True` 拿完整证据（`check_online` 本体就是
        # `collect_probe_evidence().as_pair()`，这里只是要多一个 `elapsed_ms`；
        # **判定规则一个字没改**，探测次数与耗时特性也完全不变）。
        # 刻意仍走 `check_online`：harness 的 `sandbox_util.Stubs` 打的就是它，
        # 换成直接调 `collect_probe_evidence` 会让既有的桩**拦不住**（真发网络请求）。
        _ev = check_online(source_ip, with_evidence=True)
        probe = _ev.as_pair()
        # 口径 B（门户探测耗时）的单位与语义见 `ProbeEvidence.elapsed_ms`：
        # 从"起探针线程"到"收口"的墙钟，含 DNS/TCP/TLS/HTTP 首包与收口等待。
        probe_ms = int(getattr(_ev, "elapsed_ms", 0) or 0)
    online, portal_url = probe
    if online:
        return {"state": "online", "text": "已在线（免认证）",
                "portal_base": "", "has_params": False, "probe_ms": probe_ms}
    params = _params_from_url(portal_url) if portal_url else None
    if params:
        sp = urllib.parse.urlsplit(portal_url)
        base = "%s://%s" % (sp.scheme, sp.netloc)
        return {"state": "need-auth", "text": "待认证（已捕获门户 %s）" % base,
                "portal_base": base, "has_params": True, "probe_ms": probe_ms}
    if portal_url:
        return {"state": "need-auth", "text": "待认证（捕获到重定向但参数不全）",
                "portal_base": "", "has_params": False, "probe_ms": probe_ms}
    return {"state": "unreachable", "text": "不可达（未捕获到门户重定向）",
            "portal_base": "", "has_params": False, "probe_ms": probe_ms}
