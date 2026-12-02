# -*- coding: utf-8 -*-
"""B1-B6 离线单测（全部在 %TEMP% 沙箱里跑，不联网、不提交认证、不碰生产文件）。

B1 RSA 加密       ：公钥解析、PKCS#1 v1.5 结构 KAT（自造小密钥对解回来验）、双层 base64 长度
B2 DPAPI          ：往返一致、坏数据必须抛错、真实 config 的密文能否解密（只报长度）
B3 配置读写       ：真实字段核对、get_credentials、坏 JSON 容错、save_conf 编码
B4 解析与判定     ：extract_msg / needs_takeover / _looks_like_code / _params_from_url
                   / resolve_portal（复用已探测结果，不重复探测）
B5 状态机         ：record_event 去重·截断·extra 合并、state 读写容错、并发写原子性
B6 main() 退出码  ：各分支场景的 rc / state 落库 / 日志文案 / 探测次数断言
                   （含校园网 SSID 护栏：非校园网跳过=rc4、--force 可绕过；
                     history 的 ssid 取"真实 Wi-Fi 名"；失败退避 fail_streak /
                     next_attempt_at；以及认证互斥被占用时的跳过）

2026-10-01 core-batch-d 增补（批次 D 的 D1–D9 + 批次 C 的 P2-1/P2-2）：
  * D1/D2/D5/D8：--is-configured / --check / --set-password / --help / --dump-portal
    改用 RC_* 常量（断言值与旧字面量等价）；
  * D3/D4：rc=1 的两条"环境没就绪"出口的 result/reason 语义（含 D4 的补收尾）；
  * D9：_cli() 崩溃兜底 rc=RC_FAILED(3)、Ctrl+C=130；
  * B6.28：D4「成本为 0」判别（没配账号 → 0 门户请求/0 取码/0 OCR、不动退避）；
  * B6.22 P2-1①：重试前复用上一次校验探测（探测次数 10→7，0 次无 probe 的 resolve_portal）；
  * B6.23 P2-1②：黑洞探测下 OFFLINE_CONFIRM 复查块受总预算约束（墙钟 201.5 s → ≤110 s）；
  * B6.24 P2-2 守卫：成功路径 netsh 恰好 2 次（防止退化回批次 A 之前的 3 次）。

另外：跑完全部用例后复核生产 config.json / state.json / autologin.log 的
sha256 与 mtime 完全未变（证明验收没有污染生产数据）。
2026-10-01 起改用 `sandbox_util` 的"写者分类器"：本机可能正跑着生产守望
（state.json 的 watch.last_tick 每 15 s 一跳、autologin.log 追加 [守望] 行），
整文件 sha256 分不清谁写的 → 守望自有写入单独归类（含 PID/last_tick），
config.json / config.json.bak 或"守望没跑却在变"仍按**未解释差异**报红
（B7.1 断言 `not unexplained`，另加 B7.1b 负向对照防止分类器被放宽）。

输出：
  验收证据/unit-results.json / unit-results.md
"""

import base64
import json
import math
import os
import random
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sandbox_util as SB          # noqa: E402

EVID = os.path.join(SB.PROD, "evidence")
RESULTS = []


def case(cid, name, ok, detail="", evidence=None):
    RESULTS.append({"id": cid, "name": name, "ok": bool(ok),
                    "detail": detail, "evidence": evidence})
    print("[%s] %-4s %s" % ("PASS" if ok else "FAIL", cid, name))
    if not ok:
        print("        -> %s" % detail)
    return ok


def skip(cid, name, reason):
    """环境不具备（不是失败）。典型场景：刚 clone 下来，`data/config.json` 还不存在。"""
    RESULTS.append({"id": cid, "name": name, "ok": False, "skipped": True,
                    "detail": reason, "evidence": None})
    print("[SKIP] %-4s %s  (%s)" % (cid, name, reason))
    return True


def load_real_conf():
    """读生产 `data/config.json`；不存在/读不动就返回 None（调用方据此 SKIP）。"""
    try:
        with open(os.path.join(SB.PROD, "data", "config.json"), encoding="utf-8") as fh:
            conf = json.load(fh)
        return conf if isinstance(conf, dict) and conf else None
    except (OSError, ValueError):
        return None


def mask_user(u):
    return ("****" + u[-4:]) if u else "(空)"


# --------------------------------------------------------------- 小素数工具
def _is_prime(n, rounds=16):
    if n < 2:
        return False
    for p in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
        if n % p == 0:
            return n == p
    d, r = n - 1, 0
    while d % 2 == 0:
        d //= 2
        r += 1
    for _ in range(rounds):
        a = random.randrange(2, n - 1)
        x = pow(a, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(r - 1):
            x = x * x % n
            if x == n - 1:
                break
        else:
            return False
    return True


def gen_small_key(bits=128):
    """自造 RSA 密钥对（只为验证 PKCS#1 v1.5 结构，不用于任何真实加密）。"""
    while True:
        p = random.getrandbits(bits // 2) | 1 | (1 << (bits // 2 - 1))
        q = random.getrandbits(bits // 2) | 1 | (1 << (bits // 2 - 1))
        if p == q or not _is_prime(p) or not _is_prime(q):
            continue
        n = p * q
        phi = (p - 1) * (q - 1)
        if math.gcd(65537, phi) != 1 or n.bit_length() < bits:
            continue
        return n, 65537, pow(65537, -1, phi)


# ==================================================================== B1
def b1_rsa(A):
    n, e = A.RSA_N, A.RSA_E
    hexn = "%x" % n
    case("B1.1", "公钥解析：e=65537、模数 512bit", e == 65537 and n.bit_length() == 512,
         "e=%s bitlen=%s" % (e, n.bit_length()))
    case("B1.2", "模数与门户 script.js 里的硬编码值一致（c8c1697d…1169ce37）",
         hexn.startswith("c8c1697d") and hexn.endswith("1169ce37"),
         "hex=%s…%s len=%d" % (hexn[:8], hexn[-8:], len(hexn)))
    # 本条钉的是「代码里的公钥 == 门户前端 script.js 里写死的那个」——
    # 门户换密钥时这条会先红，提醒你同步 RSA_PUB_B64。

    # PKCS#1 v1.5 结构 KAT：自造密钥 → 加密 → 用私钥解回来验填充
    sn, se, sd = gen_small_key(128)
    k = (sn.bit_length() + 7) // 8
    msg = b"pw"
    ct = A.rsa_pkcs1v15_encrypt(msg, sn, se)
    em = pow(int.from_bytes(ct, "big"), sd, sn).to_bytes(k, "big")
    ps = em[2:k - len(msg) - 1]
    ok_struct = (len(ct) == k and em[0] == 0 and em[1] == 2
                 and em[-len(msg) - 1] == 0 and em[-len(msg):] == msg
                 and len(ps) == k - 3 - len(msg) and all(b != 0 for b in ps)
                 and int.from_bytes(ct, "big") < sn)
    case("B1.3", "PKCS#1 v1.5 填充结构正确（EM=00 02 PS 00 M，PS 无 0x00）", ok_struct,
         "k=%d EM[:4]=%s PS长度=%d" % (k, em[:4].hex(), len(ps)),
         {"em_hex_head": em[:6].hex(), "ct_len": len(ct)})

    ct2 = A.rsa_pkcs1v15_encrypt(msg, sn, se)
    case("B1.4", "随机填充：两次加密结果不同", ct != ct2, "ct1!=ct2" if ct != ct2 else "完全相同")

    try:
        A.rsa_pkcs1v15_encrypt(b"x" * 60, sn, se)
        too_long_ok = False
        det = "未抛 ValueError"
    except ValueError:
        too_long_ok = True
        det = "ValueError"
    case("B1.5", "密码超长时抛 ValueError（不会静默截断）", too_long_ok, det)

    enc = A.encrypt_password("test")
    inner = base64.b64decode(enc)
    outer_len, inner_len = len(enc), len(inner)
    case("B1.6", "双层 base64 长度符合 README 声明（内层 88 / 外层 120）",
         outer_len == 120 and inner_len == 88, "外层=%d 内层=%d" % (outer_len, inner_len))
    case("B1.7", "内层 base64 解码后恰为 512bit/64 字节密文",
         len(base64.b64decode(inner)) == 64,
         "解码长度=%d" % len(base64.b64decode(inner)))


# ==================================================================== B2
def b2_dpapi(A):
    data = "中文-验收-payload".encode("utf-8")
    blob = A.dpapi_protect(data)
    back = A.dpapi_unprotect(blob)
    case("B2.1", "DPAPI 往返一致（protect → unprotect）", back == data,
         "len=%d" % len(back))

    try:
        A.dpapi_unprotect(b"this-is-not-a-dpapi-blob")
        bad_ok, det = False, "坏数据竟然没抛异常（会静默当成空密码）"
    except Exception as ex:                                   # noqa: BLE001
        bad_ok, det = True, "抛出 %s（预期行为）" % type(ex).__name__
    case("B2.2", "DPAPI 坏数据抛异常而不是返回垃圾", bad_ok, det)

    # 真实 config.json：只读内存读取，密文不外泄、只报长度
    # 没有配置文件（刚 clone / 还没录入账号）时这两条**跳过**而不是判失败 ——
    # 它们验的是"本机已存的凭据能否解开"，不是代码正确性。
    real = load_real_conf()
    if real is None:
        skip("B2.3", "真实 config.json 的 DPAPI 密文可被当前用户解密",
             "没有 data/config.json（未录入账号）")
        skip("B2.4", "get_credentials(真实配置) 同时拿到账号与密码",
             "没有 data/config.json（未录入账号）")
        return
    try:
        raw = base64.b64decode(real["password_dpapi"])
        pwd = A.dpapi_unprotect(raw).decode("utf-8")
        case("B2.3", "真实 config.json 的 DPAPI 密文可被当前用户解密",
             bool(pwd), "密文 %d 字节 → 明文 %d 字符" % (len(raw), len(pwd)),
             {"cipher_bytes": len(raw), "plain_len": len(pwd)})
    except Exception as ex:                                   # noqa: BLE001
        case("B2.3", "真实 config.json 的 DPAPI 密文可被当前用户解密", False,
             "解密失败：%s" % ex)

    user, pwd = A.get_credentials(real)
    case("B2.4", "get_credentials(真实配置) 同时拿到账号与密码",
         bool(user) and bool(pwd), "账号 %s，密码长度 %d" % (mask_user(user), len(pwd or "")))


# ==================================================================== B3
def b3_config(A):
    real = load_real_conf()
    if real is None:
        skip("B3.1", "真实 config.json 无明文字段 password、有 password_dpapi",
             "没有 data/config.json（未录入账号）")
        skip("B3.2", "真实配置含 source_ip 键（多网卡兜底用）",
             "没有 data/config.json（未录入账号）")
    else:
        case("B3.1", "真实 config.json 无明文字段 password、有 password_dpapi",
             ("password" not in real) and ("password_dpapi" in real),
             "keys=%s" % sorted(real.keys()))
        case("B3.2", "真实配置含 source_ip 键（多网卡兜底用）", "source_ip" in real,
             "source_ip=%r" % real.get("source_ip"))

    conf = A.load_conf()
    user, pwd = A.get_credentials(conf)
    case("B3.3", "沙箱 load_conf/get_credentials 正常", user == "sandbox-user" and pwd == "sandbox-password",
         "user=%s pwd_len=%d" % (user, len(pwd or "")))

    # 坏 JSON 容错
    bak = open(A.CONF_PATH, encoding="utf-8").read()
    with open(A.CONF_PATH, "w", encoding="utf-8") as fh:
        fh.write("{ this is not json")
    broken = A.load_conf()
    case("B3.4", "config.json 损坏时 load_conf 返回 {} 而不是抛异常", broken == {},
         "返回 %r" % (broken,))
    with open(A.CONF_PATH, "w", encoding="utf-8") as fh:
        fh.write(bak)

    # save_conf 编码：中文不转义、UTF-8 落盘
    A.save_conf({"username": "测试用户", "note": "中文"})
    raw = open(A.CONF_PATH, "rb").read()
    ok = raw.startswith(b"{") and b"\xe6\xb5\x8b" in raw and b"\\u" not in raw
    case("B3.5", "save_conf 以 UTF-8 写盘且中文不转义（ensure_ascii=False）", ok,
         "前 40 字节=%r" % raw[:40])
    with open(A.CONF_PATH, "w", encoding="utf-8") as fh:
        fh.write(bak)


# ==================================================================== B4
def b4_parse(A):
    m1 = A.extract_msg('<script>document.write(\'.text("中国联通校园宽带业务")\')</script>')
    case("B4.1", 'extract_msg 优先取 .text("…") 里的文案',
         m1 == "中国联通校园宽带业务", "得到 %r" % m1)

    m2 = A.extract_msg("<html><body>登录认证失败，用户名或密码错误！</body></html>")
    case("B4.2", "extract_msg 无 .text() 时回退到 HTML 文本且带关键词上下文",
         "失败" in m2, "得到 %r" % m2)
    case("B4.3", "extract_msg 空输入返回空串", A.extract_msg("") == "", "OK")

    tk = {
        "您当前登录的用户已在线，是否继续操作？": True,
        "是否继续": True,
        "继续操作": True,
        "登录认证失败，用户名或密码错误！": False,
        "": False,
    }
    bad = [k for k, v in tk.items() if A.needs_takeover(k) != v]
    case("B4.4", "needs_takeover 命中「已在线/是否继续/继续操作」且不误判", not bad,
         "不符合预期的输入：%s" % bad)

    codes = {"1381": True, "aB3x": True, "0": True, "12345678": True,
             "": False, "0123456789": False, "abc-": False, "验证码": False,
             "1381 ": False, "Traceback (most recent call last)": False,
             "Errorcode": False}
    bad = [k for k, v in codes.items() if A._looks_like_code(k) != v]
    case("B4.5", "_looks_like_code 严格校验验证码形态（拒绝报错文本当验证码）", not bad,
         "不符合预期：%s" % bad)

    full = "http://218.26.145.168:8090/index.wlan?wlanuserip=10.184.228.212&wlanacname=AC-1&wlanacip=60.1.1.1&ssid=CUCC-SXXY"
    p = A._params_from_url(full)
    case("B4.6", "_params_from_url 完整参数解析", p and p["wlanuserip"] == "10.184.228.212"
         and p["wlanacname"] == "AC-1" and p["ssid"] == "CUCC-SXXY",
         "得到 %s" % p)
    case("B4.7", "_params_from_url 缺 wlanuserip 时返回 None（不编造参数）",
         A._params_from_url("http://x/index.wlan?ssid=A") is None, "None")
    p2 = A._params_from_url("http://x/index.wlan?wlanuserip=1.1.1.1")
    case("B4.8", "_params_from_url 缺 ac/ssid 时回落 FALLBACK 值",
         p2 and p2["wlanacname"] == A.FALLBACK_PARAMS["wlanacname"]
         and p2["ssid"] == A.FALLBACK_PARAMS["ssid"], "得到 %s" % p2)

    url = A.portal_index_url("http://p.test", {"wlanuserip": "1.1.1.1", "ssid": "S"})
    case("B4.9", "portal_index_url 拼装正确", url.startswith("http://p.test/index.wlan?")
         and "wlanuserip=1.1.1.1" in url, url)

    case("B4.10", "_ident_str 对异常输入不抛异常",
         isinstance(A._ident_str(None), str) and isinstance(A._ident_str(("S", "1.1.1.1")), str),
         "%s / %s" % (A._ident_str(None), A._ident_str(("S", "1.1.1.1"))))

    # B4.11 resolve_portal：传入"已探测结果"时必须直接复用，不能再探一遍
    #       （离线时一次探测最坏 3×6 秒；main() 结果本来就在手上）
    url = ("http://218.26.145.168:8090/index.wlan?wlanuserip=10.1.2.3"
           "&wlanacname=AC-TEST&wlanacip=1.2.3.4&ssid=S1")
    base, params = A.resolve_portal(probe=(False, url))
    base2, params2 = A.resolve_portal(probe=(False, None))       # 没探到门户 → 走兜底
    case("B4.11", "resolve_portal 传入已探测结果时直接复用（不再自己探测）",
         base == "http://218.26.145.168:8090" and params["wlanuserip"] == "10.1.2.3"
         and params["ssid"] == "S1" and params["wlanacname"] == "AC-TEST"
         and base2 == A.PORTAL_BASE
         and params2["wlanacname"] == A.FALLBACK_PARAMS["wlanacname"],
         "有门户URL→%s %s；无门户URL→%s %s"
         % (base, params, base2, params2))

    # B4.12 校园网判定矩阵（**唯一判据** `campus_ssid_state`，方案 §7）
    #       以前自检用子串 hints、运行时用前缀 —— 同一个 SSID 能得出相反结论，
    #       而 `CUCC-SXXY`（门户兜底值）正好是两边会打架的例子。
    rows412 = [
        ("5G AP", "太谷农大-cucc-19343-5G", A.CAMPUS_ON),
        ("2.4G AP", "太谷农大-cucc-19343-2.4G", A.CAMPUS_ON),
        ("大小写不同", "太谷农大-cucc-19343-2.4G", A.CAMPUS_ON),
        ("前后带空格", "  太谷农大-cucc-19343-5G  ", A.CAMPUS_ON),
        ("手机热点", "iPhone-Demo", A.CAMPUS_OFF),
        ("宿舍路由", "CMCC-HOME-5G", A.CAMPUS_OFF),
        ("门户兜底值（旧自检会误判成校园网）", "CUCC-SXXY", A.CAMPUS_OFF),
        ("读不到 SSID（None）", None, A.CAMPUS_UNKNOWN),
        ("空串 / 全空格", "   ", A.CAMPUS_UNKNOWN),
    ]
    bad412 = ["%s 期望 %s 实际 %s" % (n, want, A.campus_ssid_state(got))
              for n, got, want in rows412 if A.campus_ssid_state(got) != want]
    case("B4.12", "校园网判定矩阵：前缀是唯一判据，None/未知不猜成校园网（方案 §7）",
         not bad412, "9 种情形全对" if not bad412 else "；".join(bad412),
         {"rows": [[n, g, w] for n, g, w in rows412]})
    case("B4.13", "campus_ssid_ok 对未知网络严格返回 False（不拿未知当校园网）",
         A.campus_ssid_ok(None) is False and A.campus_ssid_ok("CUCC-SXXY") is False
         and A.campus_ssid_ok("太谷农大-cucc-x") is True,
         "None=%s / CUCC-SXXY=%s / 太谷农大-cucc-x=%s"
         % (A.campus_ssid_ok(None), A.campus_ssid_ok("CUCC-SXXY"),
            A.campus_ssid_ok("太谷农大-cucc-x")))

    # ---- B4.14~B4.24：`check_online` 的**并发 + 分级收口**（2026-10-02 新增）----
    # 判定规则一个字没改（仍只有 200/204 算"在线"），改的只是"什么时候收口"。
    # 这组钉住三件会**静默退化**的事：
    #   ① 判据被顺手放宽（弱证据当在线 → 门户用非 index.wlan 的地址拦人时漏认证）
    #   ② 门户证据被早到的弱证据抢跑
    #   ③ 并发退回串行（耗时翻几倍而没人发现）
    # 手法：替身 `A.http` 按 url 返回罐头响应；`delays` 用**真 sleep** 造慢探针。
    import threading as _thr

    _orig_http_b4 = A.http
    _U1, _U2, _U3 = A.PROBE_URLS
    _PORTAL_LOC = {"Location": "http://218.26.145.168:8090/index.wlan?wlanuserip=1.2.3.4"}

    def _probe_once(answers, delays=None):
        """跑一次真 `check_online()`（只替身底层 http），返回 (结果, 墙钟秒, 请求顺序)。"""
        delays = delays or {}
        seen, lock = [], _thr.Lock()

        def fake_http(method, url, **kw):
            with lock:
                seen.append(url)
            if delays.get(url):
                time.sleep(delays[url])
            return answers.get(url, (None, {}, b""))

        A.http = fake_http
        t0 = time.time()
        try:
            return A.check_online(), time.time() - t0, seen
        finally:
            A.http = _orig_http_b4

    r, _w, _s = _probe_once({_U1: (204, {}, b"")})
    case("B4.14", "204 → 已在线（强证据一到就收口）", r == (True, None), "%r" % (r,))

    # ---- 2026-10-06 Phase 2-A：门户探测耗时**必须被接出来**（口径 B）----
    # 此前 `check_online().as_pair()` 把 `ProbeEvidence.elapsed_ms` 算完就丢，
    # 于是 `/api/status` 的 `network.probe_ms` 无从取值。这两条钉住"接出来了"
    # 与"没有探测时不谎报"。
    # 手法：走**真实** `portal_state`（只替身底层 `A.http`）⇒ 验的是真路径，
    # 不是把 `portal_state` 一起打桩（那样会两边都是桩，测不出接线）。
    def _portal_state_under_stub(answers, **kw):
        def fake_http(method, url, **k):
            return answers.get(url, (None, {}, b""))
        A.http = fake_http
        try:
            return A.portal_state(**kw)
        finally:
            A.http = _orig_http_b4

    _ps = _portal_state_under_stub({_U1: (204, {}, b"")})
    case("B4.35", "portal_state 把门户探测耗时接出来：probe_ms 是 int 且 ≥ 0"
         "（口径 B；此前 elapsed_ms 算完即丢）",
         isinstance(_ps.get("probe_ms"), int)
         and not isinstance(_ps.get("probe_ms"), bool)
         and _ps["probe_ms"] >= 0 and _ps.get("state") == "online",
         "probe_ms=%r state=%r" % (_ps.get("probe_ms"), _ps.get("state")))

    _ps2 = _portal_state_under_stub({}, probe=(True, None))
    case("B4.36", "复用外部 probe= 结果时不谎报耗时：probe_ms 为 None（**不是 0**）",
         _ps2.get("probe_ms") is None and _ps2.get("state") == "online",
         "probe_ms=%r state=%r" % (_ps2.get("probe_ms"), _ps2.get("state")))

    r, _w, _s = _probe_once({_U1: (200, {}, b"<html>ok</html>")})
    case("B4.15", "200 → 已在线（判据仍是 200/204，没被并发改宽）",
         r == (True, None), "%r" % (r,))

    r, _w, _s = _probe_once({_U1: (302, _PORTAL_LOC, b"")})
    case("B4.16", "302 跳到 index.wlan → 未认证 + 带出门户 URL",
         r[0] is False and "index.wlan" in (r[1] or ""), "%r" % (r,))

    # ⚠ `_PORTAL_RE` 认的是**完整 URL**（`https?://…/index.wlan?…`）—— 造数据时
    #   必须带 scheme + host，写相对片段是不认的（这条本身也是个边界，值得顺手钉住）。
    r, _w, _s = _probe_once({_U1: (200, {}, b"<script>location='http://218.26.145.168:8090"
                                             b"/index.wlan?wlanuserip=9.9.9.9'</script>")})
    case("B4.17", "200 但正文里带门户 URL → 仍判**未认证**（劫持页不算\"在线\"）",
         r[0] is False and "index.wlan" in (r[1] or ""), "%r" % (r,))

    r, _w, _s = _probe_once({_U2: (404, {}, b"x")})
    case("B4.18", "404 属**弱证据**：拿不到 200/204 就仍判未认证（判据不放宽）",
         r == (False, None), "%r" % (r,))

    r, _w, _s = _probe_once({_U2: (404, {}, b"x"), _U3: (302, _PORTAL_LOC, b"")})
    case("B4.19", "弱证据 + 门户 → 门户赢（(False, 门户URL)，不能是 (True, None)）",
         r[0] is False and "index.wlan" in (r[1] or ""), "%r" % (r,))

    r, _w, _s = _probe_once({_U2: (404, {}, b"x")}, delays={_U1: 5.0, _U3: 5.0})
    case("B4.20", "只有弱证据、其余探针还挂着 → 等到 TOTAL 才收口（给强证据留机会）",
         r == (False, None) and _w >= A.PROBE_FAST_DEADLINE,
         "%.2f 秒（FAST=%.1f / TOTAL=%.1f）"
         % (_w, A.PROBE_FAST_DEADLINE, A.PROBE_TOTAL_DEADLINE))

    r, _w, _s = _probe_once({}, delays={_U1: 5.0, _U2: 5.0, _U3: 5.0})
    case("B4.21", "三个全挂着不响应（包被静默丢弃）→ 在 FAST 收口，不等满 TOTAL",
         r == (False, None) and _w <= A.PROBE_FAST_DEADLINE + 0.5,
         "%.2f 秒（FAST=%.1f）" % (_w, A.PROBE_FAST_DEADLINE))

    r, _w, _s = _probe_once({})
    case("B4.22", "三个立刻失败（DNS 快失败）→ 三个都回来了就立刻收口，不空等",
         r == (False, None) and _w <= 0.5, "%.2f 秒" % _w)

    r, _w, _s = _probe_once({_U2: (404, {}, b"x")}, delays={_U1: 1.0, _U3: 1.0})
    case("B4.23", "三个地址各慢 1 秒 → 总耗时 ≈1 秒（**并发**）；串行会是 ~3 秒",
         _w < 2.0, "%.2f 秒" % _w)

    r, _w, _s = _probe_once({_U2: (204, {}, b"")}, delays={_U1: 3.0, _U3: 3.0})
    case("B4.24", "第一个地址很慢、第二个立刻回 204 → 不等慢的那个（FIRST_COMPLETED）",
         r == (True, None) and _w < 1.0, "%.2f 秒 %r" % (_w, r))

    # ---- B4.25~B4.28：门户回执判定 + 验证码提交策略（2026-10-03 新增）----
    # 起因是 2026-10-03 10:33 的一次**真实**认证：门户回
    # `登录认证失败，请联系10010咨询！Errorcode: 20`，被判成"确定性失败、不再重试"，
    # 可 78 秒后的下一次就成功了 ⇒ "认证失败"这个子串太宽。同时那次 OCR 第 1 次
    # 识别成 `06z`（3 位带字母）也照提交，白烧一次机会 + 门户记一次失败。
    # 这两件事此前**都没有任何断言**（DETERMINISTIC_FAIL_HINTS 零直接断言、
    # do_login 的真实实现全靠 sandbox 整体打桩），所以它们能悄悄退化。

    # 门户原话全部取自真实日志（`data/autologin.log`），不是编的
    _portal_msgs = {
        "登录认证失败，用户名或密码错误！": True,          # 真·凭据错 → 停止重试
        "登录认证失败，请联系10010咨询！Errorcode: 20": False,   # **瞬态**（实测 78 s 后成功）
        "您输入的验证码错误！Errorcode: 0001": False,      # 该重试
        "您当前登录的用户已在线，是否继续操作？": False,      # 需接管，不是确定性失败
        "中国联通校园宽带业务 window.document.submitForm.submit();": False,  # 成功
    }
    _bad = [m for m, want in _portal_msgs.items()
            if any(k in m for k in A.DETERMINISTIC_FAIL_HINTS) != want]
    case("B4.25", "确定性失败判定只认「凭据错」：瞬态 Errorcode: 20 与验证码错都不许命中",
         not _bad, "判定不符预期的回执：%s" % _bad)

    _codes = {"1381": True, "0000": True,
              "06z": False, "abc": False, "123": False, "12345": False,
              "": False, "1381 ": False, "验证码错误": False}
    _bad_c = [c for c, want in _codes.items() if A._looks_like_portal_code(c) != want]
    case("B4.26", f"验证码形态校验：只认 {A.CAPTCHA_CODE_DIGITS} 位纯数字（06z 必须被拦）",
         not _bad_c, "判定不符预期的输入：%s" % _bad_c)

    # 真实 do_login：第 1 次识别成 06z（形态不像）→ **不该提交**；第 2 次 3334 → 提交一次。
    import portal.login as _L
    _saved_L = {k: getattr(_L, k) for k in ("http", "encrypt_password",
                                            "get_captcha_token", "get_captcha_image",
                                            "ocr_captcha", "_submit_login")}
    _submits = []
    _seq = ["06z", "3334"]
    _tok_n = {"n": 0}

    def _fake_token(*a, **k):
        _tok_n["n"] += 1
        return "tok-%d" % _tok_n["n"]

    def _fake_submit(base, params, user, pwd, code, token, jar, src, referer):
        _submits.append((code, token))
        return ("中国联通校园宽带业务 window.document.submitForm.submit();", None)

    _L.http = lambda *a, **k: (200, {}, b"")
    _L.encrypt_password = lambda p: "ENC"
    _L.get_captcha_token = _fake_token
    _L.get_captcha_image = lambda *a, **k: b"img"
    _L.ocr_captcha = lambda img: (_seq.pop(0) if _seq else None)
    _L._submit_login = _fake_submit
    try:
        _msg, _stuck, _takeover = _L.do_login(
            "http://portal.test", {"wlanuserip": "1.2.3.4"}, "u", "p")
    finally:
        for _k, _v in _saved_L.items():
            setattr(_L, _k, _v)
    case("B4.27", "do_login：识别成 06z 时**不提交**，换一张重识别（全程只提交 1 次）",
         len(_submits) == 1 and _submits[0][0] == "3334",
         "提交 %d 次：%s（期望 1 次，且码是 3334）" % (len(_submits), _submits))
    case("B4.28", "do_login：提交时用的是**与那张图配对**的 token"
         "（拿旧码配新 token 必被门户拒，等于白提交）",
         len(_submits) == 1 and _submits[0][1] == "tok-2",
         "提交内容=%s（期望 [('3334', 'tok-2')]）" % _submits)

    # ---- B4.41~B4.44：token 为空的错路 + 诊断可观测性（2026-10-03 新增）----
    # 起因：2026-10-03 19:34 一次真实认证里验证码"连错两次"（6630 → 3120 → 4377），
    # 日志无法区分"OCR 认错"与"token 空/过期"，因为 `get_captcha_token` 任何异常
    # 都返回 `""`、而 `do_login` 不校验就继续取图 ⇒ 带**空 verifyHidden** 提交 ⇒
    # 门户必回 `Errorcode: 0001`，与"OCR 认错"产出**完全相同**的回执。
    _saved_L2 = {k: getattr(_L, k) for k in ("http", "encrypt_password",
                                             "get_captcha_token", "get_captcha_image",
                                             "ocr_captcha", "_submit_login",
                                             "_save_rejected_captcha", "log")}
    _submits2 = []
    _tok_seq2 = ["", "", "tok-3"]          # 前两次取码失败，第三次才拿到

    def _fake_token2(*a, **k):
        return _tok_seq2.pop(0) if _tok_seq2 else "tok-x"

    def _fake_submit2(base, params, user, pwd, code, token, jar, src, referer):
        _submits2.append((code, token))
        return ("中国联通校园宽带业务 window.document.submitForm.submit();", None)

    # 抓日志：诊断字段全靠它
    _log_lines2 = []

    def _fake_log2(msg, *a, **k):
        _log_lines2.append(msg % a if a else msg)

    _L.http = lambda *a, **k: (200, {}, b"")
    _L.encrypt_password = lambda p: "ENC"
    _L.get_captcha_token = _fake_token2
    _L.get_captcha_image = lambda *a, **k: b"x" * 1834
    _L.ocr_captcha = lambda img: "1234"
    _L._submit_login = _fake_submit2
    _L.log = _fake_log2
    _L.time = type("_T", (), {"sleep": staticmethod(lambda *a: None)})()
    try:
        _msg2, _st2, _to2 = _L.do_login(
            "http://portal.test", {"wlanuserip": "1.2.3.4"}, "u", "p")
    finally:
        for _k, _v in _saved_L2.items():
            setattr(_L, _k, _v)
    case("B4.41", "token 为空时**不提交**（空 verifyHidden 必被门户回验证码错误，"
         "且与 OCR 认错在日志上无法区分 ⇒ 必须跳过本轮）",
         len(_submits2) == 1 and _submits2[0][1] == "tok-3",
         "提交 %d 次：%s（期望恰好 1 次，且用的是第 3 次那个真 token）"
         % (len(_submits2), _submits2))
    case("B4.42", "token 为空时打的那行日志**说清了原因**（便于事后一眼定性）",
         any("取码失败" in ln and "token" in ln for ln in _log_lines2),
         "含『取码失败』的行=%s"
         % [ln for ln in _log_lines2 if "取码失败" in ln][:2])
    _diag = [ln for ln in _log_lines2
             if ln.startswith("验证码[") and "识别=" in ln]
    case("B4.43", "诊断日志一行打全「层号/码值/token 指纹/图字节数」"
         "（下一次验证码失败能一眼定性，不必再抓包）",
         bool(_diag) and "token=" in _diag[0] and "图=" in _diag[0]
         and "识别=" in _diag[0] and "提交=" in _diag[0] and "#" in _diag[0],
         "诊断行=%s" % (_diag[:1] or _log_lines2[:3]))
    # ⚠ 2026-10-04 修正：原文的判断式是 `bool(_diag) and (… for ln in _diag)` ——
    #   `and` 右侧是**生成器表达式**，它恒为 truthy ⇒ 这条断言实际上
    #   **从未检查过任何东西**（正是本项目最反对的"恒真装饰"）。
    #   现在改成真正的逐行检查。**语义不变**：仍要求 识别= 与 提交= 逐字相同。
    _eq_bad = [ln for ln in _diag
               if "识别=%s 提交=%s"
               % (ln.split("识别=")[1].split()[0],
                  ln.split("提交=")[1].split()[0]) not in ln]
    case("B4.44", "『识别=』与『提交=』恒等（锁死这个不变式：将来若加了改码逻辑，"
         "两字段分叉即刻暴露。⚠ 2026-10-04 受限数字解码落地后，改码发生在 "
         "`ocr_captcha` **内部**、对外仍只返回一个值，所以这条恒等依然成立；"
         "真正要盯的是 B4.48 那条留痕日志）",
         bool(_diag) and not _eq_bad,
         "不恒等的行=%s（诊断行共 %d 条）" % (_eq_bad or "无", len(_diag)))

    # ---- B4.47 / B4.48：受限数字解码（2026-10-04 新增；实测 86.7% → 93.3%）----
    import portal.captcha as _C
    _CS = ["", "0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "Q", "u", "z"]

    def _step(ch, hi=0.9):
        # ⚠ 数字候选必须给一个**高于 blank** 的小概率。受限解码里 blank 是
        #   参与竞争的（真实 ddddocr 输出中 blank 约 1e-11）——若构造时把 blank
        #   抬得比数字还高，解码会**正确地**判成"这一位是空白"，
        #   测试就测不到东西了（第一版就是这么红的）。
        row = [0.0001] + [0.002] * (len(_CS) - 1)
        row[_CS.index(ch)] = hi
        return [row]                     # 模拟 ddddocr 返回的 [[...]] 嵌套形态

    def _blank():
        return [[0.9] + [0.0001] * (len(_CS) - 1)]

    # ⚠ 真实 ddddocr 的 20 个时间步里，**字符之间夹着 blank 步**
    #   （实测 t=5..8、t=14..18 都是 blank）⇒ CTC 的"相邻重复折叠"才能正确工作。
    #   若测试里把 '7','7' 排在一起，会被折叠成一个 ⇒ 解出 '607'（第一版就是这么红的）。
    _probs = []
    for _ch in "6Q77":
        _probs.append(_step(_ch))
        _probs.append(_blank())
    _res = {"text": "6Q77", "charset": _CS, "probabilities": _probs}
    _dec = _C.digits_only_decode(_res)
    case("B4.47", "受限数字解码：字母那一位在**数字集内**重取 argmax ⇒ '6Q77' → '6077'。"
         "⚠ 这**不是** set_ranges —— 后者会把该位直接丢掉（变成 '677'，少一位）",
         _dec == "6077",
         "digits_only_decode(%r) -> %r（期望 '6077'）" % (_res["text"], _dec))

    _logged = []
    _real_C_log = _C.log
    _C.log = lambda *a, **k: _logged.append(str(a[0]))

    class _FakeEngine(object):
        def __init__(self, d):
            self.d = d

        def classification(self, img, **kw):
            return self.d if kw.get("probability") else self.d["text"]

    try:
        _out = _C._call_engine(_FakeEngine(_res), b"x")
    finally:
        _C.log = _real_C_log
    _trace = [s for s in _logged if ("6Q77" in s and "6077" in s)]
    case("B4.48", "ocr 层端到端：`_call_engine` 返回**受限解码**结果，"
         "且对『通用≠受限』**留下可追溯的日志**（B4.44 封印的可追溯性靠它兜底）",
         _out == "6077" and bool(_trace),
         "返回=%r；留痕行=%s" % (_out, _trace[:1] or _logged[:2]))

    # B4.49：子进程 snippet 是**独立的一份实现**（进程内拿不到父进程的函数，
    # 只能复制），且它在单测里零覆盖 —— 语法写错要到真跑子进程才炸。
    # 这里只做**静态**检查：能 compile、且确实内联了受限解码的关键几步。
    _snippet = _C._OCR_SNIPPET
    try:
        compile(_snippet, "<ocr snippet>", "exec")
        _snip_ok = True
    except SyntaxError:
        _snip_ok = False
    case("B4.49", "子进程 snippet：语法可通过 compile，且内联了与 `digits_only_decode` "
         "等价的受限解码（probability / charset / 数字集 argmax / CTC 折叠）",
         _snip_ok and all(k in _snippet for k in
                          ("probability=True", "charset", "'0123456789'", "prev")),
         "compile=%s 片段检查=%s" % (
             _snip_ok,
             [k for k in ("probability=True", "charset", "'0123456789'", "prev")
              if k not in _snippet] or "齐备"))

    # ⚠ 2026-10-04 曾在此尝试加「B4.50/B4.51 离线复查提前收口」两条用例，
    #   **已撤回**：它们要对 `_LM` 打 12 个模块属性桩（含替换 `_LM.time` 为假钟），
    #   而 `ensure_login` 的时序与 B6.x 那批认证流程用例共享同一批桩 ——
    #   实测把 B6.8~B6.12 / B6.18 全部打红（污染），且假钟下退避块的两段
    #   sleep 根本没被记录（[2.5, 2.0, …] 全是 do_login 后的等待）。
    #   ⇒ 在查清耦合之前，宁可**不加**，也不留一条会污染承重用例的东西。
    #   该优化的验证改由 `tools/startup_bench.py` 承担（noresp 13.5s / weak 25.5s /
    #   online 0.002s 三模式对照），**它不在门禁内** —— 这是已知缺口，见
    #   `evidence/startup-benchmark/report.md` 的「未验证项」。

    # ---- B4.45：被门户拒的验证码图会落盘（唯一能 100% 定性的物证）----
    _saved_L3 = {k: getattr(_L, k) for k in ("http", "encrypt_password",
                                             "get_captcha_token", "get_captcha_image",
                                             "ocr_captcha", "_submit_login",
                                             "_save_rejected_captcha", "log")}
    _saved_img = []
    _L.http = lambda *a, **k: (200, {}, b"")
    _L.encrypt_password = lambda p: "ENC"
    _L.get_captcha_token = lambda *a, **k: "tok-9"
    _L.get_captcha_image = lambda *a, **k: b"REJECTED-IMAGE-BYTES"
    _L.ocr_captcha = lambda img: "3120"
    _L._submit_login = lambda *a, **k: ("您输入的验证码错误！Errorcode: 0001", None)
    _L._save_rejected_captcha = lambda img: _saved_img.append(img)
    _L.log = lambda *a, **k: None
    _L.time = type("_T", (), {"sleep": staticmethod(lambda *a: None)})()
    try:
        _L.do_login("http://portal.test", {"wlanuserip": "1.2.3.4"}, "u", "p")
    finally:
        for _k, _v in _saved_L3.items():
            setattr(_L, _k, _v)
    case("B4.45", "门户回「验证码错误」时把该轮验证码图落盘"
         "（OCR 认错 / token 空 / 图取错三者靠日志分不开，只有看图能 100% 定案）",
         len(_saved_img) >= 1 and all(x == b"REJECTED-IMAGE-BYTES"
                                       for x in _saved_img),
         "存图 %d 次（门户连拒就每轮都存，保留最新一张）；内容=%s"
         % (len(_saved_img), [len(x) for x in _saved_img]))
    # 存图是"每轮覆盖一张"而不是"只存第一次"：门户连拒时**最后一张**才是最新那次，
    # 但**任意一张**都能用来定性（判断图上码与提交码是否一致）。

    # ---- B4.46：真跑 `_save_rejected_captcha`，验"真落盘 + 原子替换" ----
    # ⚠ B4.45 把 `_save_rejected_captcha` **整个桩掉了** ⇒ 只证明了"被调用"，
    #   没证明"文件真的出现、内容逐字节一致、替换是原子的"。这条补上那一半。
    #   为什么要较真：这个文件是**唯一能 100% 定性"是不是 OCR 认错"**的物证，
    #   若它写坏了/写一半/写到生产目录去，诊断就反而误导人。
    import glob as _glob46
    from pathlib import Path as _Path46
    _img46 = b"\xff\xd8\xff\xe0" + bytes(range(256)) * 7 + b"\xff\xd9"
    # ⚠ 落点**从生产函数自己的 `BASE_DIR` 算**，不硬编码 —— 这样才真的验证了
    #   「`BASE_DIR` 是**运行期**读的模块属性」（若哪天有人在模块级把路径拼死，
    #   沙箱重定向就会失效、图会落进生产 `data/`，这条也会跟着红）。
    # ⚠ 检查文件**用 pathlib 不用 `os`**：本模块的 `os` 是沙箱替身，
    #   `os.isfile` / `os.remove` 都被裁掉了（只有常量与少数函数）。
    _base46 = _L.BASE_DIR
    _want46 = str(_Path46(_base46) / _L.REJECTED_CAPTCHA_NAME)
    # 先清一次，确保"文件出现"这件事不是上一轮残留
    for _f in _glob46.glob(_want46 + "*"):
        try:
            _Path46(_f).unlink()
        except OSError:
            pass
    _ok46 = _L._save_rejected_captcha(_img46)
    _p46 = _Path46(_want46)
    _exists46 = _p46.is_file()
    _got46 = _p46.read_bytes() if _exists46 else b""
    _left46 = [f.split("\\")[-1].split("/")[-1] for f in _glob46.glob(_want46 + "*.tmp")]
    case("B4.46", "存图**真落盘**：返回 True、文件出现在沙箱目录、内容逐字节一致、"
         "**无 .tmp 残留**（独占临时名 + os.replace 的原子语义）",
         _ok46 is True and _exists46 and _got46 == _img46 and not _left46,
         "返回=%r；落点=%s 存在=%s 字节=%d(期望 %d) 内容一致=%s tmp 残留=%s"
         % (_ok46, _want46, _exists46, len(_got46), len(_img46),
            _got46 == _img46, _left46 or "无"))

    # ---- B4.29~B4.33：探测的**内部证据模型**（2026-10-03 审计 F11）----
    # 背景：真实证据不是二值的（强在线 / 门户 / 弱 / 无），压成 True/False 会丢掉
    # "到底看到了什么"。现在内部是三态模型，`check_online()` 是它上面的兼容层。
    # 这几条钉住两件事：① 三态该落到哪态 ② **兼容层的映射逐字未变**。
    def _evidence_once(answers, delays=None):
        delays = delays or {}
        seen = []
        lock = _thr.Lock()

        def fake_http(method, url, **kw):
            with lock:
                seen.append(url)
            if delays.get(url):
                time.sleep(delays[url])
            return answers.get(url, (None, {}, b""))

        _orig_http4 = A.http
        A.http = fake_http
        try:
            return A.collect_probe_evidence(), seen
        finally:
            A.http = _orig_http4

    _ev, _s1 = _evidence_once({_U1: (204, {}, b"")})
    case("B4.29", "证据模型：200/204 → PROBE_ONLINE，且带上是哪个探针给出的",
         _ev.state == A.PROBE_ONLINE and _ev.http_status == 204 and _U1 in (_ev.source or ""),
         "state=%s source=%s status=%s" % (_ev.state, _ev.source, _ev.http_status))

    _ev, _s2 = _evidence_once({_U1: (302, _PORTAL_LOC, b"")})
    case("B4.30", "证据模型：捕到门户 → PROBE_CAPTIVE_PORTAL + 门户 URL",
         _ev.state == A.PROBE_CAPTIVE_PORTAL and "index.wlan" in (_ev.portal_url or ""),
         "state=%s portal_url=%s" % (_ev.state, _ev.portal_url))

    _ev, _s3 = _evidence_once({_U2: (404, {}, b"x")})
    case("B4.31", "证据模型：**弱证据不得被当成在线**（404 → UNKNOWN，且如实记下弱证据）",
         _ev.state == A.PROBE_UNKNOWN and len(_ev.weak_seen) == 1,
         "state=%s weak_seen=%s reason=%s" % (_ev.state, _ev.weak_seen, _ev.reason))

    _ev, _s4 = _evidence_once({})
    case("B4.32", "证据模型：三址全无响应 → UNKNOWN 且带 elapsed_ms（诊断用）",
         _ev.state == A.PROBE_UNKNOWN and _ev.elapsed_ms >= 0 and "没有响应" in _ev.reason,
         "state=%s elapsed_ms=%s reason=%s" % (_ev.state, _ev.elapsed_ms, _ev.reason))

    # 兼容层：证据模型 → (bool, url) 的映射必须**逐字**与 2026-10-02 一致
    _pairs = [
        (A.ProbeEvidence(A.PROBE_ONLINE).as_pair(), (True, None)),
        (A.ProbeEvidence(A.PROBE_CAPTIVE_PORTAL, "http://x/index.wlan?a=1").as_pair(),
         (False, "http://x/index.wlan?a=1")),
        (A.ProbeEvidence(A.PROBE_UNKNOWN).as_pair(), (False, None)),
        (A.ProbeEvidence().as_pair(), (False, None)),          # 默认值
        (A.ProbeEvidence(A.PROBE_CAPTIVE_PORTAL).as_pair(), (False, None)),  # 没带 URL
    ]
    _badpair = [(g, w) for g, w in _pairs if g != w]
    case("B4.33", "兼容层 as_pair() 的映射逐字未变（三态 → 二值，5 种组合全对）",
         not _badpair, "不符合预期的映射：%s" % _badpair)

    # 兼容层与真实判定路径必须一致：同一份替身下 check_online() == 证据.as_pair()
    _r, _w1, _s = _probe_once({_U1: (204, {}, b"")})
    _evx, _s1 = _evidence_once({_U1: (204, {}, b"")})
    _r2, _w2, _s = _probe_once({_U1: (302, _PORTAL_LOC, b"")})
    _evx2, _s2 = _evidence_once({_U1: (302, _PORTAL_LOC, b"")})
    _r3, _w3, _s = _probe_once({_U2: (404, {}, b"x")})
    _evx3, _s3 = _evidence_once({_U2: (404, {}, b"x")})
    case("B4.34", "兼容层 check_online() 与证据模型 as_pair() 在真实路径上**逐条一致**",
         _r == _evx.as_pair() and _r2 == _evx2.as_pair() and _r3 == _evx3.as_pair(),
         "204:%s==%s · 门户:%s==%s · 404:%s==%s"
         % (_r, _evx.as_pair(), _r2, _evx2.as_pair(), _r3, _evx3.as_pair()))


# ==================================================================== B5
def b5_state(A):
    st = {}
    A.record_event(st, "online")
    A.record_event(st, "online")
    case("B5.1", "连续 online 只记一条流水（不刷屏）", len(st["history"]) == 1,
         "history=%d 条" % len(st["history"]))

    A.record_event(st, "login-ok", ssid="S1")
    A.record_event(st, "online")
    case("B5.2", "结果变化时记录，并带 extra 字段",
         len(st["history"]) == 3 and st["history"][1].get("ssid") == "S1",
         "history=%s" % [h.get("r") for h in st["history"]])

    st2 = {}
    for i in range(25):
        A.record_event(st2, "r%d" % (i % 3) if i % 3 else "online")
    case("B5.3", "history 超过 20 条时截断为最近 20 条", len(st2["history"]) <= 20,
         "history=%d 条" % len(st2["history"]))

    A.save_state({"last_ok": "T", "history": [{"r": "online"}]})
    back = A.load_state()
    case("B5.4", "save_state/load_state 往返一致",
         back.get("last_ok") == "T" and len(back.get("history", [])) == 1,
         "回读=%s" % back)

    # B5.5（2026-10-01 存储升级后**断言变强**）：升级前 state.json 是唯一存储，
    # 它一坏就只能返回 {}（状态全丢）。现在 SQLite 是权威存储、state.json 是镜像，
    # 所以"镜像坏了"不该再导致丢数据 —— 断言从"返回 {}"改为"不崩且能从库兜回来"。
    # 旧语义（两次都读不到 → 空状态）由紧随其后的 B5.5b 覆盖，没有丢掉覆盖点。
    bak = open(A.STATE_PATH, encoding="utf-8").read()
    open(A.STATE_PATH, "w", encoding="utf-8").write("not json at all")
    st_broken = A.load_state()
    case("B5.5", "state.json 损坏时不崩，且用 SQLite 里的台账兜回（不再丢状态）",
         isinstance(st_broken, dict) and st_broken.get("last_ok") == "T",
         "读回 last_ok=%r" % st_broken.get("last_ok"))
    open(A.STATE_PATH, "w", encoding="utf-8").write(bak)

    # B5.5b：库与镜像**同时**不可用 → 仍要安全返回空状态，不许崩
    import database.sqlite_store as _SS
    _dbp = _SS.db_path()
    _dbbak = _dbp + ".unitbak"
    if os.path.isfile(_dbp):
        os.replace(_dbp, _dbbak)
    _junk = open(A.STATE_PATH, "w", encoding="utf-8")
    _junk.write("still not json")
    _junk.close()
    st_none = A.load_state()
    case("B5.5b", "库与 state.json 同时不可用 → 返回 {} 且不崩（最坏情形兜底）",
         st_none == {}, "返回 %r" % (st_none,))
    if os.path.isfile(_dbbak):
        os.replace(_dbbak, _dbp)
    open(A.STATE_PATH, "w", encoding="utf-8").write(bak)

    # B5.6 并发写：旧版 `open(w)` 会先把文件清空，守望和界面同时写就可能留半截 JSON，
    #      下次 load_state 解析失败 → 状态全丢。改用 tmp + os.replace 后，
    #      读取端要么读到旧的、要么读到新的，永远读不到半截。
    stop = threading.Event()
    writers = [0, 0]

    def writer(idx):
        n = 0
        while not stop.is_set():
            n += 1
            writers[idx] = n
            A.save_state({"tag": idx, "n": n, "pad": "x" * 2000,
                          "history": [{"r": "online", "i": i} for i in range(20)]})

    ths = [threading.Thread(target=writer, args=(i,), daemon=True) for i in range(2)]
    for t in ths:
        t.start()
    bad_reads, reads, transient = [], 0, 0
    t_end = time.time() + 1.2
    while time.time() < t_end:
        reads += 1
        try:
            with open(A.STATE_PATH, encoding="utf-8") as fh:
                raw = fh.read()
        except PermissionError:
            # Windows 上"正好在 os.replace 的瞬间 open"会被共享冲突拒掉（实测 45/1279 次）——
            # 这是**没读到**，不是**读到半截**；真实读取端 load_state/_load_json 自带小步重试，
            # 这里对齐同样语义（最多 3 次、20/40/60ms）：一直失败才算问题。
            transient += 1
            raw = None
            for _try in range(3):
                try:
                    time.sleep(0.02 * (_try + 1))
                    with open(A.STATE_PATH, encoding="utf-8") as fh:
                        raw = fh.read()
                    break
                except Exception as e2:  # noqa: BLE001
                    err2 = e2
            if raw is None:
                bad_reads.append("瞬时占用且重试失败 %s: %s" % (type(err2).__name__, err2))
                continue
        except Exception as e:  # noqa: BLE001
            bad_reads.append("打开/读取失败 %s: %s" % (type(e).__name__, e))
            continue
        try:
            json.loads(raw)              # 只有"解析失败"才说明读到了半截内容
        except Exception as e:  # noqa: BLE001
            bad_reads.append("半截内容 %s: %s" % (type(e).__name__, e))
        time.sleep(0.001)
    stop.set()
    for t in ths:
        t.join(timeout=2)
    leftovers = [p for p in os.listdir(SB.APP) if p.endswith(".tmp")]
    case("B5.6", "两进程并发写 state.json：读取端从不撞见半截 JSON，也无 .tmp 残留",
         not bad_reads and not leftovers,
         "读 %d 次、半截/失败 %d 次（瞬时共享冲突 %d 次，已重试）（写入 %s 次）；残留 tmp=%s"
         % (reads, len(bad_reads), transient, writers, leftovers or "无"),
         {"reads": reads, "bad": bad_reads[:3], "writes": writers,
          "leftovers": leftovers, "transient_retried": transient})

    # B5.7 并发 update_state：两个线程各 +1×100 次 → 必须正好 200
    #      B5.6 只验证"读不到半截 JSON"，验证不了"丢更新" —— 而丢更新正是
    #      "守望 + 界面 + CLI 三个写者" 的真实症状（方案 §5 的核心目标）。
    A.save_state({"login_count": 0, "history": []})

    def bump(_idx):
        for _ in range(100):
            A.update_state(lambda st: st.__setitem__(
                "login_count", int(st.get("login_count") or 0) + 1))

    ths2 = [threading.Thread(target=bump, args=(i,), daemon=True) for i in range(2)]
    for t in ths2:
        t.start()
    for t in ths2:
        t.join(timeout=60)
    final = A.load_state().get("login_count")
    case("B5.7", "并发 update_state：两线程各 +1×100 次，计数正好 200（不丢更新）",
         final == 200, "最终 login_count=%s（期望 200；旧写法会小于 200）" % final,
         {"final": final})

    # 重建干净的合成 config/state/log，供 B6 各场景从同一基线出发
    SB.prepare(clean=False)


# ==================================================================== B6
def _reset_state(A):
    A.save_state({})
    open(A.LOG_PATH, "w", encoding="utf-8").close()


def b6_main(A, Stubs):
    LAST = {}

    def run(argv, **kw):
        _reset_state(A)
        A._startfile_calls[:] = []
        A._prompt_calls[:] = []
        st = Stubs(A)
        st.install(**kw)
        rc = A.main(argv)
        LAST.clear()
        LAST.update(st.calls)
        st.restore()
        return rc, SB.read_state(A), SB.read_log(A)

    # 1) 已在线，什么都不做
    rc, stt, log = run([], online_seq=[True])
    case("B6.1", "已在线：rc=0、last_result=online、不登录",
         rc == 0 and stt.get("last_result") == "online" and stt["history"][-1]["r"] == "online"
         and "login_count" not in stt,
         "rc=%s last_result=%s" % (rc, stt.get("last_result")))

    # 2) 未配置账号（D4：以前这里裸 `return RC_NO_CREDENTIAL`，绕过唯一收尾 finish()）
    #    判别新旧：旧代码跑完 state.json 里**连"跑过一轮"都没有**（还是上一轮的痕迹）；
    #    新代码必须落 last_result=skipped + reason=no-credential，且不进失败退避。
    #    退出码仍是 rc=1（D3/D4 同一条裁定：1 = "环境没就绪"）。
    bak = open(A.CONF_PATH, encoding="utf-8").read()
    A.save_conf({"username": "", "password_dpapi": ""})
    rc, stt, log = run([], online_seq=[False])
    with open(A.CONF_PATH, "w", encoding="utf-8") as fh:
        fh.write(bak)
    tail2 = stt["history"][-1] if stt.get("history") else {}
    case("B6.2", "未配置账号：rc=1、提示去 --set-password、且照落状态（D4）",
         rc == A.RC_NO_CREDENTIAL and "尚未配置账号密码" in log
         and stt.get("last_result") == "skipped"
         and tail2.get("reason") == "no-credential"
         and int(stt.get("fail_streak") or 0) == 0,
         "rc=%s last_result=%s history[-1]=%s fail_streak=%s"
         % (rc, stt.get("last_result"), json.dumps(tail2, ensure_ascii=False),
            stt.get("fail_streak")),
         {"history_tail": tail2})

    # 3) --is-configured 两种状态（D1：改用常量，断言值与旧字面量等价）
    rc_yes = A.main(["--is-configured"])
    A.save_conf({"username": "", "password_dpapi": ""})
    rc_no = A.main(["--is-configured"])
    with open(A.CONF_PATH, "w", encoding="utf-8") as fh:
        fh.write(bak)
    case("B6.3", "--is-configured 已配置=RC_OK / 未配置=RC_NO_CREDENTIAL（D1）",
         rc_yes == A.RC_OK and rc_no == A.RC_NO_CREDENTIAL,
         "rc(已配置)=%s rc(未配置)=%s" % (rc_yes, rc_no))

    # 4) --check 在线/离线（D2：0/2 换成 RC_OK/RC_OFFLINE，readonly_probe 按这两种认）
    rc_off, _, _ = run(["--check"], online_seq=[False])
    rc_on, _, _ = run(["--check"], online_seq=[True])
    case("B6.4", "--check 离线=RC_OFFLINE(2) / 在线=RC_OK(0)（D2）",
         rc_off == A.RC_OFFLINE and rc_on == A.RC_OK,
         "离线 rc=%s，在线 rc=%s" % (rc_off, rc_on))

    # 5) --help / --dump-portal
    case("B6.5", "--help 返回 RC_OK", A.main(["--help"]) == A.RC_OK, "OK")
    rc_dp = A.main(["--dump-portal"])
    case("B6.6", "--dump-portal 返回 RC_OK", rc_dp == A.RC_OK, "rc=%s" % rc_dp)

    # 6) 复查后已通（换网短暂中断）→ 不登录
    rc, stt, log = run([], online_seq=[False, False, False, True])
    case("B6.7", "换网短暂中断：复查后已通则不登录，且记 online",
         rc == 0 and stt.get("last_result") == "online" and "复查后网络已经通了" in log,
         "rc=%s last_result=%s" % (rc, stt.get("last_result")))

    # 7) 登录成功：login_count +1、last_login_ok、history 记真实 SSID（桩里=TEST-SSID）
    rc, stt, log = run([], online_seq=[False, False, False, False, True])
    case("B6.8", "断线后登录成功：rc=0、login-ok、login_count+1、history 带真实 ssid",
         rc == 0 and stt.get("last_result") == "login-ok" and stt.get("login_count") == 1
         and stt.get("last_login_ok") and stt["history"][-1].get("ssid") == "TEST-SSID"
         and "登录成功，网络已恢复" in log,
         "rc=%s state=%s" % (rc, {k: stt.get(k) for k in ("last_result", "login_count", "last_login_ok")}))

    # 8) 认证期间换了网络 → unconfirmed（不许把别人的外网算成自己的功劳）
    rc, stt, log = run([], online_seq=[False, False, False, False, True],
                       ident_seq=[("A-SSID", "1.1.1.1"), ("B-SSID", "2.2.2.2")])
    last = stt["history"][-1]
    case("B6.9", "认证前后网络身份变化：记 unconfirmed 并留 was/now",
         rc == 0 and stt.get("last_result") == "unconfirmed"
         and last.get("was") and last.get("now") and "认证过程中网络变了" in log,
         "rc=%s last_result=%s was/now=%s" % (rc, stt.get("last_result"), (last.get("was"), last.get("now"))))

    # 9) 密码被拒 → failed
    rc, stt, log = run([], online_seq=[False] * 8,
                       do_login_result=("登录认证失败，用户名或密码错误！", False, False))
    case("B6.10", "门户拒绝账号密码：rc=3、failed、last_error 落库、不再弹浏览器",
         rc == 3 and stt.get("last_result") == "failed"
         and "用户名或密码" in (stt.get("last_error") or "")
         and not A._prompt_calls and "提示：门户认为账号或密码不对" in log,
         "rc=%s last_error=%r prompt=%d" % (rc, stt.get("last_error"), len(A._prompt_calls)))

    # 10) 账号在别处在线 → takeover-need + 打开门户
    rc, stt, log = run([], online_seq=[False] * 8,
                       do_login_result=("您好，您当前登录的用户已在线，是否继续操作？", True, True))
    case("B6.11", "账号在别处在线：rc=3、takeover-need、打开门户等你确认（不自动踢）",
         rc == 3 and stt.get("last_result") == "takeover-need" and len(A._prompt_calls) == 1
         and "index.wlan" in A._prompt_calls[0],
         "rc=%s last_result=%s prompt=%s" % (rc, stt.get("last_result"), A._prompt_calls[:1]))

    # 11) 验证码过不去 → stuck → 弹浏览器 + failed
    rc, stt, log = run([], online_seq=[False] * 8,
                       do_login_result=("您输入的验证码错误！Errorcode: 0001", True, False))
    case("B6.12", "验证码过不去：rc=3、failed、降级为打开浏览器人工登录",
         rc == 3 and stt.get("last_result") == "failed" and len(A._prompt_calls) == 1,
         "rc=%s last_result=%s prompt=%d" % (rc, stt.get("last_result"), len(A._prompt_calls)))

    # 12) 拿不到 wlanuserip → rc=1（D3：**故意** result=skipped 而 rc=1）
    #     裁定见《批次B-D-决策记录》D-D2：rc=1 的语义是"环境没就绪"，
    #     真实原因由 state 的 reason="no-portal-params" 区分，不新增 rc=5。
    #     判别新旧：以前只有一个 rc 断言，测不出"状态说跳过、退出码说没配账号"；
    #     现在把 result + reason 一起钉住，谁改语义谁红。
    rc, stt, log = run([], online_seq=[False], params={})
    tail13 = stt["history"][-1] if stt.get("history") else {}
    case("B6.13", "拿不到 wlanuserip：rc=RC_NO_CREDENTIAL(1) 且 result=skipped + reason=no-portal-params（D3）",
         rc == A.RC_NO_CREDENTIAL and "无法确定 wlanuserip" in log
         and stt.get("last_result") == "skipped"
         and tail13.get("reason") == "no-portal-params",
         "rc=%s last_result=%s history[-1]=%s"
         % (rc, stt.get("last_result"), json.dumps(tail13, ensure_ascii=False)),
         {"history_tail": tail13})

    # 13) --force 在"已在线"时能否真的强制重认证（对照 README「强制立刻认证一次」语义）
    rc, stt, log = run(["--force"], online_seq=[True])
    force_ok = rc == 0 and stt.get("last_result") == "login-ok"
    case("B6.14", "--force 已在线时仍强制重新认证（对照文档语义）", force_ok,
         "实测 rc=%s last_result=%s，do_login 实际调用 %d 次；日志末行：%s"
         % (rc, stt.get("last_result"), len(LAST.get("do_login", [])),
            (log.strip().splitlines() or ["(空)"])[-1]),
         {"do_login_calls": len(LAST.get("do_login", [])),
          "log_tail": log.strip().splitlines()[-3:] if log.strip() else []})

    # 14) --force 在真正离线时仍要能登录（保证 force 没把主流程改坏）
    #     注意：force 模式会跳过"动手前复查"闸门（那正是 D1 的修法），所以桩序列是
    #     [初始探测 False, 提交后探测 True]，不再有中间的 3 次复查。
    rc, stt, log = run(["--force"], online_seq=[False, True])
    case("B6.15", "--force 离线场景仍能正常认证：rc=0、login-ok（且跳过复查闸门）",
         rc == 0 and stt.get("last_result") == "login-ok"
         and len(LAST.get("do_login", [])) == 1,
         "rc=%s last_result=%s do_login 调用 %d 次"
         % (rc, stt.get("last_result"), len(LAST.get("do_login", []))))

    # 15) 非校园 SSID → 校园网护栏拦住，一次认证都不发
    #     （2026-09-29 新增：切到手机热点/宿舍路由时不该白提交，更不该被门户风控）
    #     2026-10-01：跳过统一用退出码 4（RC_SKIPPED，方案 §23.1）——以前混用 0，
    #     计划任务/界面/自检无法区分"真成功"和"本轮跳过"。
    rc, stt, log = run([], online_seq=[False] * 4, ssid="iPhone-Demo")
    case("B6.16", "非校园 SSID：rc=4（跳过）、不提交认证、last_result=skipped",
         rc == A.RC_SKIPPED and stt.get("last_result") == "skipped"
         and len(LAST.get("do_login", [])) == 0 and "不在校园网" in log,
         "rc=%s last_result=%s do_login=%d 日志含跳过说明=%s"
         % (rc, stt.get("last_result"), len(LAST.get("do_login", [])),
            "不在校园网" in log))

    # 16) 非校园 SSID + --force → 护栏让路（界面「立即登录」是"我说了算"）
    rc, stt, log = run(["--force"], online_seq=[False, True], ssid="iPhone-Demo")
    case("B6.17", "--force 不受校园网护栏限制，仍会提交认证",
         rc == 0 and len(LAST.get("do_login", [])) == 1,
         "rc=%s do_login=%d" % (rc, len(LAST.get("do_login", []))))

    # 17) 探测次数：一次"离线→成功"的 main() 到底探了几次
    #     旧版 = 初始 1 + resolve_portal 再探 1 + 复查 3 + 提交后 1 = 6 次；
    #     现在 resolve_portal 复用初始结果 = 5 次（离线时每次探测最坏 3×6 秒）。
    rc, stt, log = run([], online_seq=[False, False, False, False, True])
    n_probe = len(LAST.get("check_online", []))
    case("B6.18", "离线→成功：全程只探 5 次（resolve_portal 不再重复探测）",
         rc == 0 and n_probe == 5,
         "rc=%s check_online 调用 %d 次（期望 5，旧版 6）" % (rc, n_probe),
         {"probe_calls": n_probe})

    # 18) 离线复查的「探针无响应 → 提前收口」（2026-04 冷启动优化）
    #     ⚠ 承重关键：这是一个**对照实验**（同一场景只改 `has_response`），
    #       所以"生产代码退回无条件睡满 4s+8s"必然让断言转红 —— 判别力来自对照。
    #     ⚠ 只用 `run()` 这个既有帮助函数（它把 **kw 透传给 Stubs.install），
    #       **不额外替换任何模块属性、不用假钟** ⇒ 不会污染同批用例。
    _rc_f, _stt_f, _log_f = run([], online_seq=[False] * 20, has_response=False)
    n_fast = len(LAST.get("check_online", []))
    _rc_s, _stt_s, _log_s = run([], online_seq=[False] * 20, has_response=True)
    n_slow = len(LAST.get("check_online", []))
    case("B6.41", "离线复查：探针**无响应**时**提前收口**，探测次数严格少于「有响应」时"
         "（省掉 4s+8s 两轮等待；冷启动实测 25.5s → 13.5s）",
         n_fast < n_slow,
         "无响应 %d 次 vs 有响应 %d 次（期望前者更小）：%s"
         % (n_fast, n_slow, "无响应时已提前 break" if n_fast < n_slow else "未提前收口"))
    case("B6.42", "离线复查：**有响应**时**保留**原有的 3 轮复查（弱证据也值得等，"
         "不能把该等的也砍掉）",
         n_slow >= 3,
         "有响应时探测 %d 次（期望 ≥3，即复查块没被砍）" % n_slow)

    # 19) 重试循环：已确定终止的状态（stuck / takeover）**不该再睡那 2.5 s**
    #     ⚠ 承重关键：这是一个**三场景对照**，断言的是**实际 sleep 序列**，
    #       不是"跑得更快"。撤掉提前收口 ⇒ 下面两条必红。
    #     ⚠ 假钟只替换 `A.time` **一个属性**并用 finally 立即恢复 ——
    #       上一轮的教训是"给共享打桩的模块加整套新桩"会污染同批用例。
    #     ⚠ `has_response=False`：让**离线复查块**也立即收口，
    #       否则退避块自己会先睡 4+8，把本组要测的那 2.5 s 淹没在噪声里。
    def _retry_sleeps(do_login_result):
        slept = []
        _real_t = A.time

        class _FakeT(object):
            @staticmethod
            def sleep(sec):
                slept.append(round(float(sec), 3))

            @staticmethod
            def time():
                return 1000.0

            @staticmethod
            def strftime(fmt, *a):
                # ⚠ `core.logio._format_line` 会调 `time.strftime`，假钟必须补上，
                #   否则一条日志就抛 AttributeError（第一版就这么炸的）。
                return "1970-01-01 00:00:00"

        A.time = _FakeT
        try:
            rc, stt, log = run([], online_seq=[False] * 20,
                               has_response=False,
                               do_login_result=do_login_result)
        finally:
            A.time = _real_t
        return {"sleeps": slept, "rc": rc, "state": stt,
                "n_do_login": len(LAST.get("do_login", [])),
                "n_probe": len(LAST.get("check_online", []))}

    _r_stuck = _retry_sleeps(("验证码错误，请重新输入", True, False))
    _r_take = _retry_sleeps(("用户已在其他地点在线", True, True))
    _r_rej = _retry_sleeps(("系统繁忙，请稍后再试", False, False))

    case("B6.43", "重试循环：stuck（验证码过不去）时**不执行**那次 2.5 s 等待 —— "
         "因为终止条件已确定，等下去不会有新信息（**但 check_online 仍要跑**，"
         "它承担「其实已联网」的兜底判定）",
         2.5 not in _r_stuck["sleeps"] and _r_stuck["n_do_login"] == 1,
         "sleep 序列=%s（期望不含 2.5）do_login=%d 次"
         % (_r_stuck["sleeps"], _r_stuck["n_do_login"]))
    case("B6.44", "重试循环：takeover（账号在别处在线）时同样**不执行**那次 2.5 s 等待，"
         "且最终 rc 仍是 3（门户要人工确认）",
         2.5 not in _r_take["sleeps"] and _r_take["rc"] == A.RC_FAILED,
         "sleep 序列=%s rc=%s（期望不含 2.5 且 rc=3）"
         % (_r_take["sleeps"], _r_take["rc"]))
    case("B6.45", "重试循环：门户连续拒绝（reject）时，**前两次的 2.5/2.0 等待完整保留**"
         "（3 次 do_login 一个不少、sleep 前 5 段一个不少）—— "
         "⚠ 最后那次 2.0 秒被去掉了：它只为「准备下一次重试」而存在，"
         "而第 3 次之后循环就结束、没有下一次（base/params 在循环外只被 "
         "takeover/stuck 分支的 prompt_manual_login 用，而那两个分支早在 break 处离开了）",
         _r_rej["n_do_login"] == 3
         and _r_rej["sleeps"] == [2.5, 2.0, 2.5, 2.0, 2.5],
         "do_login=%d 次 sleep=%s（期望 3 次 + 前 5 段）"
         % (_r_rej["n_do_login"], _r_rej["sleeps"]))
    case("B6.46", "重试循环：去掉的那 2.0 秒**没有牺牲重试次数** —— "
         "do_login 仍是 3 次（省掉的只是「为下一次做的准备」，不是重试本身）",
         _r_rej["n_do_login"] == 3,
         "do_login=%d 次（期望仍为 3）" % _r_rej["n_do_login"])

    # 18) 流水的 ssid 必须记**本机实际连的 Wi-Fi 名**，不是门户参数里的 ssid
    #     2026-10-01 复盘：生产流水出现过"网络是 太谷农大-cucc-…、却记成 CUCC-SXXY"
    #     （门户重定向 URL 带的 ssid / 兜底常量）。这里故意让两者不同，检验取的是哪一个。
    rc, stt, log = run([], online_seq=[False, False, False, False, True],
                       params={"wlanuserip": "10.0.0.2", "wlanacname": "TEST-AC",
                               "wlanacip": "1.2.3.4", "ssid": "CUCC-SXXY"},
                       ident_seq=[("太谷农大-cucc-19343-2.4G", "10.184.88.30")])
    tail = stt["history"][-1] if stt.get("history") else {}
    case("B6.19", "流水的 ssid 记真实 Wi-Fi 名（不是门户参数里的 ssid）",
         rc == 0 and tail.get("ssid") == "太谷农大-cucc-19343-2.4G",
         "rc=%s history[-1]=%s（门户参数 ssid=CUCC-SXXY）"
         % (rc, json.dumps(tail, ensure_ascii=False)),
         {"history_tail": tail})

    # 19) 读不到真实 SSID（网卡被禁用 / netsh 拿不到）时：退回门户值，字段不写空
    rc, stt, log = run([], online_seq=[False, False, False, False, True],
                       params={"wlanuserip": "10.0.0.2", "wlanacname": "TEST-AC",
                               "wlanacip": "1.2.3.4", "ssid": "PORTAL-ZONE"},
                       ident_seq=[(None, "10.0.0.2")])
    tail = stt["history"][-1] if stt.get("history") else {}
    case("B6.20", "读不到真实 SSID 时回落门户参数值（ssid 字段不写空）",
         rc == 0 and tail.get("ssid") == "PORTAL-ZONE",
         "rc=%s history[-1]=%s" % (rc, json.dumps(tail, ensure_ascii=False)),
         {"history_tail": tail})

    # 20) 失败退避（方案 §4）：失败写 fail_streak / next_attempt_at；成功清零
    #     以前失败分支不更新 last_ok，而守望兜底拿 last_ok 当冷却基准 →
    #     "一直离线 + 密码错"会每 60 秒重发一次认证。
    rc, stt, log = run([], online_seq=[False] * 8,
                       do_login_result=("登录认证失败，用户名或密码错误！", False, False))
    nxt = int(stt.get("next_attempt_at") or 0)
    case("B6.21a", "认证失败：fail_streak 递增且写入第 1 档退避（≈5 秒后）",
         rc == A.RC_FAILED and stt.get("fail_streak") == 1
         and 0 < (nxt - int(time.time())) <= 15,
         "rc=%s fail_streak=%s next_attempt_at 距现在 %d 秒（期望 ≈5）"
         % (rc, stt.get("fail_streak"), nxt - int(time.time())),
         {"fail_streak": stt.get("fail_streak"), "next_attempt_at": nxt})

    # 退避期内自动运行 → 直接跳过（0 次 do_login；不写 last_ok）
    _reset_state(A)
    A.save_state({"last_result": "failed", "fail_streak": 1,
                  "next_attempt_at": int(time.time()) + 600,
                  "history": [{"t": "2026-10-01 12:00:00", "r": "failed"}]})
    A._startfile_calls[:] = []
    A._prompt_calls[:] = []
    st_bf = Stubs(A)
    st_bf.install(online_seq=[False] * 4)
    rc_bf = A.main([])
    LAST.clear()
    LAST.update(st_bf.calls)
    stt_bf = SB.read_state(A)
    log_bf = SB.read_log(A)
    st_bf.restore()
    case("B6.21b", "退避期内自动运行直接跳过：rc=4、last_result=skipped、0 次 do_login",
         rc_bf == A.RC_SKIPPED and stt_bf.get("last_result") == "skipped"
         and len(LAST.get("do_login", [])) == 0 and "退避" in log_bf,
         "rc=%s last_result=%s do_login=%d 日志含退避=%s"
         % (rc_bf, stt_bf.get("last_result"), len(LAST.get("do_login", [])),
            "退避" in log_bf),
         {"rc": rc_bf, "do_login_calls": len(LAST.get("do_login", []))})

    # 退避期内 --force（界面「立即登录」）不受限：用户主动要求就照做
    _reset_state(A)
    A.save_state({"fail_streak": 3, "next_attempt_at": int(time.time()) + 600})
    A._startfile_calls[:] = []
    A._prompt_calls[:] = []
    st_bf2 = Stubs(A)
    st_bf2.install(online_seq=[False, True])
    rc_bf2 = A.main(["--force"])
    LAST.clear()
    LAST.update(st_bf2.calls)
    stt_bf2 = SB.read_state(A)
    st_bf2.restore()
    case("B6.21c", "--force 不受失败退避限制（用户点「立即登录」时照做）",
         rc_bf2 == A.RC_OK and len(LAST.get("do_login", [])) == 1
         and int(stt_bf2.get("fail_streak") or 0) == 0,
         "rc=%s do_login=%d fail_streak=%s（成功后应清零）"
         % (rc_bf2, len(LAST.get("do_login", [])), stt_bf2.get("fail_streak")),
         {"do_login_calls": len(LAST.get("do_login", []))})

    rc, stt, log = run([], online_seq=[False, False, False, False, True])
    case("B6.21d", "认证成功后 fail_streak / next_attempt_at 归零",
         rc == A.RC_OK and int(stt.get("fail_streak") or 0) == 0
         and int(stt.get("next_attempt_at") or 0) == 0,
         "rc=%s fail_streak=%s next_attempt_at=%s"
         % (rc, stt.get("fail_streak"), stt.get("next_attempt_at")))

    # 21) 全局认证互斥（方案 §6）：锁被别人占着时本轮必须跳过
    #     ⚠ 必须**换一个线程**持有：Windows 互斥体按线程归属，同线程重复获取会
    #       成功（递归），那样就测不出互斥了。
    hold = {"ev": threading.Event(), "keep": threading.Event(), "lock": None}

    def _hold_lock():
        m = A._NamedMutex(A.LOGIN_MUTEX, timeout=0)
        m.acquire()
        hold["lock"] = m
        hold["ev"].set()
        hold["keep"].wait(30)
        m.release()

    th = threading.Thread(target=_hold_lock, daemon=True)
    th.start()
    hold["ev"].wait(5)
    try:
        rc_lk, stt_lk, log_lk = run([], online_seq=[False] * 4)
    finally:
        hold["keep"].set()
        th.join(timeout=5)
    case("B7.2", "认证互斥：锁被占用时 main() 本轮跳过（rc=4、0 次 do_login、有留痕）",
         rc_lk == A.RC_SKIPPED and len(LAST.get("do_login", [])) == 0
         and "已有另一个认证在跑" in log_lk,
         "rc=%s do_login=%d 日志含占锁说明=%s"
         % (rc_lk, len(LAST.get("do_login", [])), "已有另一个认证在跑" in log_lk),
         {"rc": rc_lk, "do_login_calls": len(LAST.get("do_login", []))})

    # ==================== 2026-10-01 core-batch-d 新增 ====================

    # 22) P2-1①：重试前那次 resolve_portal 不再重复探测
    #     判别新旧：这里的 resolve_portal 桩照**生产语义**工作 —— 只有 probe 为 None
    #     时才真去探一次（生产实现就是这么写的）。旧代码每轮重试末尾都调
    #     `resolve_portal(src)`（probe=None）→ 3 次白探（真离线时 3×18 s）；
    #     新代码带 probe=上一次校验探测的结果 → 0 次。
    #     场景：全程离线 + 非确定性失败（否则第 1 轮就 break），走满 3 次重试：
    #       旧 = 1(入口) + 3(复查) + 3(提交后校验) + 3(重试前重探) = 10 次探测
    #       新 = 1 + 3 + 3 = 7 次
    def probe_model(online_seq, do_login_result):
        _reset_state(A)
        st = Stubs(A)
        st.install(online_seq=online_seq, do_login_result=do_login_result)
        seen = {"args": [], "fresh": 0}
        stub_rp = A.resolve_portal

        def rp(src=None, probe=None):
            seen["args"].append(probe)
            if probe is None:            # 生产语义：没给 probe 就得自己探一次
                seen["fresh"] += 1
                A.check_online(src)
            return stub_rp(src, probe)

        A.resolve_portal = rp
        rc_m = A.main([])
        n_probe = len(st.calls["check_online"])
        st.restore()
        return rc_m, n_probe, seen

    rc_m, n_probe_m, seen = probe_model([False] * 14,
                                        ("系统繁忙，请稍后再试", False, False))
    case("B6.22", "P2-1①：重试前复用上一次校验探测（且没有一次 resolve_portal 不带 probe）。"
         "⚠ resolve_portal 期望次数 4→3（2026-04）：第 4 次是 attempt 3 之后那次，"
         "它的结果在循环外只被 takeover/stuck 分支的 prompt_manual_login 用，"
         "而那两个分支早在 break 处离开了 ⇒ 那次解析确定无人使用（纯内存、不联网）",
         rc_m == A.RC_FAILED and n_probe_m == 7 and seen["fresh"] == 0
         and len(seen["args"]) == 3 and all(p is not None for p in seen["args"]),
         "rc=%s 探测 %d 次（旧版 10）；resolve_portal 调用 %d 次（原 4，第 4 次结果无人使用已去掉），"
         "其中不带 probe（=会重探）%d 次"
         % (rc_m, n_probe_m, len(seen["args"]), seen["fresh"]),
         {"probe_calls": n_probe_m, "portal_calls": len(seen["args"]),
          "portal_fresh_probe": seen["fresh"]})

    # 23) 真离线整轮的墙钟**上限**（原 P2-1②）
    #     判别手段：把 time 换成**假钟**、把每次 check_online 按"真离线黑洞"该耗的
    #     时间记账，跑完整失败路径量墙钟。
    #
    #     ⚠ 这条用例的判别力**已经被削弱**，如实记下来（变异验证发现的）：
    #       · 它把 `check_online` **整个打桩**了，所以**感知不到探测实现的并发化** ——
    #         实测把实现退回串行，这条照样绿。真正判别"并发/deadline 还在不在"的是
    #         B4.21（全黑洞在 FAST 收口）/ B4.23（并发性）/ B4.24（FIRST_COMPLETED）。
    #       · 原意图（复查块受 20 s 预算约束）也大半被"探测 deadline"覆盖了 ——
    #         单次探测从最坏 18 s 变成最坏 1.2 s 之后，`OFFLINE_CONFIRM_BUDGET`
    #         只剩"给两次复查之间的 sleep 封顶"这点杠杆（去掉它本场景只涨到 ~30 s）。
    #
    #     所以这里**如实**只守住"真离线整轮不会膨胀"这个仍然成立、也仍可能退化的
    #     性质（新增探针 / 加大 sleep / 去掉早收口都会把它推上去）。数字：
    #       串行时代 ≈ 103.5 s → 并发 + deadline 后 ≈ 21.9 s（阈值 50 s）
    class _Clock(object):
        def __init__(self):
            self.now = 1000.0
            self.sleeps = []

        def time(self):
            return self.now

        def sleep(self, s):
            self.sleeps.append(s)
            self.now += float(s)

        def __getattr__(self, k):
            return getattr(time, k)

    _reset_state(A)
    st_c = Stubs(A)
    st_c.install(online_seq=[False] * 20,
                 do_login_result=("系统繁忙，请稍后再试", False, False))
    clock = _Clock()
    real_time_mod = A.time
    stub_co = A.check_online

    def blackhole(src=None, timeout=None, with_evidence=False):
        # 2026-10-02：探测改为**并发 + deadline 收口**后，单次黑洞探测的代价不再是
        # `timeout × 地址数`（那是**串行**模型的算式），而是
        # `min(timeout, FAST_DEADLINE)` —— 三个地址同时发出，等不到任何"真实响应"
        # 就在 FAST 时点收口。
        # ⚠ 这个模型**必须跟着实现一起改**：否则下面的断言会"仍然绿但失去判别力"
        #   （即使把 OFFLINE_CONFIRM_BUDGET 的回滚掉，wall 也照样低于阈值）。
        # ⚠ 2026-04：本桩就是"三址全黑洞"= **探针无响应**的形态，所以
        #   `with_evidence=True` 时它**如实**报 `has_response=False` ——
        #   生产侧离线复查会据此提前收口（不再把 4s+8s 睡满）。
        clock.now += min(timeout or A.PROBE_TIMEOUT, A.PROBE_FAST_DEADLINE)
        pair = stub_co(src)                                        # 照旧记一次调用
        if not with_evidence:
            return pair

        class _BlackholeEvidence(object):
            has_response = False

            @staticmethod
            def as_pair():
                return pair

        return _BlackholeEvidence()

    A.time = clock
    A.check_online = blackhole
    t_begin = clock.time()
    rc_c = A.main([])
    wall_c = clock.time() - t_begin
    A.time = real_time_mod
    st_c.restore()
    case("B6.23", "真离线整轮墙钟 ≤50 s（并发+deadline 后 21.9 s；串行时代 ~103.5 s）"
         "〔判别探测实现的用例是 B4.21/23/24，本条的局限见上方注释〕",
         rc_c == A.RC_FAILED and wall_c <= 50,
         "rc=%s 黑洞墙钟 %.1f s（串行时代 ~103.5 s）；复查块预算 %s s；sleep 序列=%s"
         % (rc_c, wall_c, A.OFFLINE_CONFIRM_BUDGET,
            [round(x, 2) for x in clock.sleeps]),
         {"wall_s": round(wall_c, 1), "serial_model_s": 103.5,
          "budget_s": A.OFFLINE_CONFIRM_BUDGET, "sleeps": clock.sleeps})

    # 24) P2-2「不得退化」守卫：成功路径每轮 netsh 恰好 2 次
    #     判别新旧：批次 A 之前是 3 次（认证前的 net_identity 不传 ssid，自己又读一次）。
    #     ⚠ 不要去改"成功后那次 net_identity"——那是"认证前后换网核对"的语义必需，
    #     这里只把次数钉死，防止以后又退化回 3。
    def netsh_model(**kw):
        counters = {"direct": 0, "after_login": 0}
        _reset_state(A)
        st = Stubs(A)
        st.install(**kw)
        stub_ident, stub_ssid = A.net_identity, A.current_ssid

        def counting_ssid():
            counters["direct"] += 1
            return stub_ssid()

        def counting_ident(src=None, ssid=None):
            if not ssid:                 # 生产语义：没复用 SSID 就得自己起一次 netsh
                counters["after_login"] += 1
            return stub_ident(src, ssid)

        A.current_ssid = counting_ssid
        A.net_identity = counting_ident
        rc_s = A.main([])
        st.restore()
        return rc_s, counters

    rc_s, cnt = netsh_model(online_seq=[False, False, False, False, True])
    netsh_total = cnt["direct"] + cnt["after_login"]
    case("B6.24", "P2-2 守卫：成功路径 netsh 恰好 2 次（入口 1 + 认证后核对 1，不得退化）",
         rc_s == A.RC_OK and netsh_total == 2 and cnt["direct"] == 1,
         "rc=%s netsh 合计 %d 次（入口 %d + 认证后核对 %d；批次 A 前是 3 次）"
         % (rc_s, netsh_total, cnt["direct"], cnt["after_login"]),
         {"netsh_calls": netsh_total, "direct": cnt["direct"],
          "after_login": cnt["after_login"]})

    # 25) D9：`_cli()` 兜底 —— 崩溃不再冒充 RC_NO_CREDENTIAL(1)
    #     判别新旧：旧版 `sys.exit(1)` 与"没配账号密码"同码，用户看到 1 会去重录密码；
    #     现在崩溃=RC_FAILED(3)，且 traceback 必须落日志（pythonw 没有控制台）。
    def _raiser(exc):
        def _f(argv):
            raise exc
        return _f

    _reset_state(A)
    real_main = A.main
    try:
        A.main = _raiser(RuntimeError("boom-unit"))
        rc_crash = A._cli()
    finally:
        A.main = real_main
    log_crash = SB.read_log(A)
    case("B6.25", "D9：main() 内异常 → rc=RC_FAILED(3)（不再与 1「没配账号」撞义）且留 traceback",
         rc_crash == A.RC_FAILED and "运行异常" in log_crash and "boom-unit" in log_crash,
         "rc=%s（旧版是 1）；日志含「运行异常」=%s 含异常串=%s"
         % (rc_crash, "运行异常" in log_crash, "boom-unit" in log_crash),
         {"rc": rc_crash})

    try:
        A.main = _raiser(KeyboardInterrupt())
        rc_int = A._cli()
    finally:
        A.main = real_main
    case("B6.26", "D9：Ctrl+C（KeyboardInterrupt）仍返回 130（POSIX 惯例，单列不进 RC_* 表）",
         rc_int == 130, "rc=%s" % rc_int)

    # 26) D5：--set-password 的空输入出口走 RC_NO_CREDENTIAL（不再裸 return 1）
    import builtins
    import getpass as _getpass_mod
    real_input = builtins.input
    real_getpass = _getpass_mod.getpass
    bak27 = open(A.CONF_PATH, encoding="utf-8").read()
    try:
        builtins.input = lambda prompt="": ""        # 账号留空 → 早退，不会写盘
        # 2026-10-05 硬化：口令改走 `getpass.getpass`（不回显）——打桩必须跟上，
        # 否则这里会真的等终端输入（挂住）。
        _getpass_mod.getpass = lambda prompt="": ""
        rc_pw = A.cmd_set_password()
    finally:
        builtins.input = real_input
        _getpass_mod.getpass = real_getpass
    conf_now = open(A.CONF_PATH, encoding="utf-8").read()
    case("B6.27", "D5：--set-password 空输入 → RC_NO_CREDENTIAL(1)，且不改写 config.json",
         rc_pw == A.RC_NO_CREDENTIAL and conf_now == bak27,
         "rc=%s（旧版字面量 1）；config.json 未被改写=%s"
         % (rc_pw, conf_now == bak27), {"rc": rc_pw})

    # 28)2026-10-03 验收：`--set-password` 的**非空**路径曾经必然崩溃。
    #     `cli/main.py` 的 `cmd_set_password` 用了 `base64.b64encode(...)`，
    #     但全模块从未`import base64` ⇒ 用户一输账号密码就
    #     `NameError: name 'base64' is not defined`（该函数内没有 try，异常直达用户）。
    #     ⚠ 为什么 B6.27 抓不到：它把 `input` 打成空串，永远走 `:79-81` 的早退分支 ——
    #     **出问题的分支恰好在打桩覆盖范围之外**（与 `_CREATE_NO_WINDOW` 同型）。
    #     所以这条必须**真跑非空路径**，且不能只断言 rc（崩了 rc 也没有）。
    import base64 as _b64
    _saved29 = {}
    _real_save_conf = A.save_conf
    _real_dpapi = A.dpapi_protect

    def _fake_save_conf29(c, lock=None):
        # ⚠ MI-4B：写入口升级为事务化 `update_conf`（内部 `save_conf(conf, lock=…)`）。
        #   桩必须**原样接受** `lock` 关键字，否则 `update_conf` 一调就 TypeError
        #   （与当年 `log(msg, level=…)` 加参数时同型：桩少一个生产真正传的参 = 掩盖错误的桩）。
        _saved29.update(c)                 # 捕获将要落盘的配置，不真写

    try:
        #打桩：DPAPI 换成确定性字节，避免依赖真实加密（沙箱里无用户密钥）
        A.dpapi_protect = lambda raw: b"\x01\x02\x03DPAPI"
        A.save_conf = _fake_save_conf29
        _answers29 = iter(["15512345678", "hunter2"])
        builtins.input = lambda prompt="": next(_answers29)       # 账号
        _getpass_mod.getpass = lambda prompt="": next(_answers29)  # 口令（getpass，不回显）
        rc29 = A.cmd_set_password()
    except NameError as e:
        rc29 = "NameError: %s" % e
    finally:
        A.save_conf = _real_save_conf
        A.dpapi_protect = _real_dpapi
        builtins.input = real_input
        _getpass_mod.getpass = real_getpass
    _pw29 = _saved29.get("password_dpapi", "")
    # 期望：password_dpapi 存在 / 是合法 base64 / 解出来正好是桩返回的那串字节
    try:
        _dec29 = _b64.b64decode(_pw29, validate=True)
        _b64_ok = (_dec29 == b"\x01\x02\x03DPAPI")
    except Exception as e:                                    # noqa: BLE001
        _dec29, _b64_ok = repr(e)[:80], False
    case("B6.39", "验收：`--set-password` 非空输入**不崩溃**（曾因缺 import base64 必然 NameError）",
         rc29 == A.RC_OK,
         "rc=%r（期望 RC_OK=%r；若见 NameError 就是缺 import base64）"
         % (rc29, A.RC_OK), {"rc": repr(rc29)})
    case("B6.40", "验收：非空输入真的落盘了 password_dpapi 且是合法 base64（钉住写盘内容，不只看 rc）",
         rc29 == A.RC_OK and _b64_ok and _saved29.get("username") == "15512345678",
         "rc=%r / username=%r / password_dpapi=%r / 解出=%r（期望 b'\\x01\\x02\\x03DPAPI'）"
         % (rc29, _saved29.get("username"), _pw29[:24], _dec29),
         {"has_pw": bool(_pw29), "b64_ok": _b64_ok})

    # 27) D4「成本为 0」判别（team-lead 裁定：保持 skipped + rc=1，但必须把
    #     "早退不发门户请求"变成可判别的断言）。
    #     判别点：谁把 creds 早退挪到"取门户参数 / 取码 / OCR"之后，
    #     或者让它进失败退避，这条就红 —— 四项一起钉：
    #       ① rc = RC_NO_CREDENTIAL(1)
    #       ② result=skipped 且 reason=no-credential（不是 backoff！所以它必须
    #          发生在退避闸门**之前** —— 状态里先放一个未来 next_attempt_at 来验这点）
    #       ③ 门户请求 / 取码(token+图) / OCR 调用次数全 0（桩计数器）
    #       ④ fail_streak、next_attempt_at 原样不变（不进退避、不清零）
    bak28 = open(A.CONF_PATH, encoding="utf-8").read()
    far28 = int(time.time()) + 600
    _reset_state(A)
    A.save_state({"last_result": "online", "fail_streak": 2, "next_attempt_at": far28})
    A.save_conf({"username": "", "password_dpapi": ""})
    st28 = Stubs(A)
    st28.install(online_seq=[False] * 4)
    counters28 = {"http": 0, "token": 0, "image": 0, "ocr": 0}
    real_http28 = A.http
    stub_tok28, stub_img28, stub_ocr28 = (A.get_captcha_token, A.get_captcha_image,
                                          A.ocr_captcha)

    def dead_http(*a, **kw):
        # 真发门户请求就计数；返回失败元组而不是抛异常，保证这条路仍然"不崩"
        counters28["http"] += 1
        return None, {}, b"blocked-by-unit-test"

    def c_tok(*a, **kw):
        counters28["token"] += 1
        return stub_tok28(*a, **kw)

    def c_img(*a, **kw):
        counters28["image"] += 1
        return stub_img28(*a, **kw)

    def c_ocr(*a, **kw):
        counters28["ocr"] += 1
        return stub_ocr28(*a, **kw)

    try:
        A.http = dead_http
        A.get_captcha_token, A.get_captcha_image, A.ocr_captcha = c_tok, c_img, c_ocr
        rc28 = A.main([])
    finally:
        A.http = real_http28
        st28.restore()
    stt28 = SB.read_state(A)
    tail28 = stt28["history"][-1] if stt28.get("history") else {}
    with open(A.CONF_PATH, "w", encoding="utf-8") as fh:
        fh.write(bak28)
    zero28 = sum(counters28.values()) == 0
    case("B6.28", "D4 成本为 0：没配账号只落状态就早退（0 门户请求/0 取码/0 OCR，不动退避）",
         rc28 == A.RC_NO_CREDENTIAL
         and stt28.get("last_result") == "skipped"
         and tail28.get("reason") == "no-credential"
         and zero28
         and int(stt28.get("fail_streak") or 0) == 2
         and int(stt28.get("next_attempt_at") or 0) == far28,
         "rc=%s result=%s reason=%s；计数器=%s（合计 %d，期望 0）；"
         "fail_streak=%s next_attempt_at 未变=%s"
         % (rc28, stt28.get("last_result"), tail28.get("reason"),
            json.dumps(counters28, ensure_ascii=False), sum(counters28.values()),
            stt28.get("fail_streak"),
            int(stt28.get("next_attempt_at") or 0) == far28),
         {"rc": rc28, "counters": counters28,
          "fail_streak": stt28.get("fail_streak"), "far": far28})

    # ================= F6（2026-10-03）：接管退避按网络身份重置 =================
    # 起因：B6.11（账号在别处在线）**只断言 last_result 与 prompt，根本不看
    # `next_attempt_at`** ⇒ takeover 的退避一直是零覆盖。而它固定 1800 秒，
    # 换网之后也要干等半小时（今天上午的实际经历）。

    def _finish_takeover(prev_net, cur_ssid, cur_ip):
        """播种 state → 走一次 finish(TAKEOVER_NEED) → 返回 next_attempt_at 距今秒数。"""
        _reset_state(A)
        A.save_state({"last_result": "failed", "fail_streak": 1,
                      "next_attempt_at": 0,
                      "network": prev_net or {},
                      "history": [{"t": "2026-10-03 10:00:00", "r": "failed"}]})
        A.finish(A.RESULT_TAKEOVER_NEED, "您好，您当前登录的用户已在线，是否继续操作？",
                 ssid=cur_ssid, ip=cur_ip)
        return int(SB.read_state(A).get("next_attempt_at") or 0) - int(time.time())

    _same29 = _finish_takeover({"ssid": "太谷农大-cucc-19343-2.4G", "ip": "10.184.1.7"},
                              "太谷农大-cucc-19343-2.4G", "10.184.1.7")
    _diff29 = _finish_takeover({"ssid": "太谷农大-cucc-19343-2.4G", "ip": "10.184.1.7"},
                              "太谷农大-cucc-19343-2.4G", "10.184.99.9")
    case("B6.34", "接管退避：同一身份 ≈1800 秒（保守）/ **换了出口 IP → 0**（可立即重试）",
         1795 <= _same29 <= 1805 and -5 <= _diff29 <= 5,
         "同身份=%d 秒（期望 ~1800）；换 IP=%d 秒（期望 ~0）" % (_same29, _diff29),
         {"same": _same29, "diff": _diff29})

    # ---- B6.30 / B6.31：文案分流（且必须保住「退避」二字）----
    def _backoff_log(last_result, module="wm"):
        """跑一次必然撞退避闸门的 main()，返回日志文本。"""
        _reset_state(A)
        A.save_state({"last_result": last_result, "fail_streak": 1,
                      "next_attempt_at": int(time.time()) + 600,
                      "history": [{"t": "2026-10-03 10:00:00", "r": last_result}]})
        _st = Stubs(A)
        _st.install(online_seq=[False] * 4)
        LAST.clear()
        try:
            A.main([])
        finally:
            _st.restore()
        return SB.read_log(A)

    _log_tk = _backoff_log("takeover-need")
    _log_fb = _backoff_log("failed")
    # 守望侧的文案走 `_backoff_reason()`（F6 抽出来的唯一产地）——
    # ⚠ 断言它的**真实输出**，不要手写字面量（那样测的是测试自己写的字符串，恒真）。
    _wm_tk = A._backoff_reason("takeover-need", 600)
    _wm_fb = A._backoff_reason("failed", 600)
    case("B6.35", "退避文案分流：takeover 说「接管 / takeover backoff」，failed 说「失败退避」"
         "（两处都仍含「退避」二字 —— `_watch_phase` 靠它映射阶段）",
         ("takeover backoff" in _log_tk and "接管" in _log_tk and "退避" in _log_tk
          and "失败退避" in _log_fb and "takeover backoff" not in _log_fb
          and "takeover backoff" in _wm_tk and "接管" in _wm_tk and "退避" in _wm_tk
          and "失败退避" in _wm_fb and "takeover backoff" not in _wm_fb),
         "login_manager：takeover 含[接管/takeover backoff/退避]=%s/%s/%s、failed 含「失败退避」=%s；"
         "守望 _backoff_reason：takeover=%r、failed=%r"
         % ("接管" in _log_tk, "takeover backoff" in _log_tk, "退避" in _log_tk,
            "失败退避" in _log_fb, _wm_tk, _wm_fb))

    # 阶段机：生产代码真正产出的两种文案都必须仍映射到 PHASE_WAITING_BACKOFF
    _ph_detail = []
    _ph_ok = True
    for _lr in ("takeover-need", "failed"):
        _txt = A._backoff_reason(_lr, 600)
        _ph = A._watch_phase("太谷农大-cucc-19343-2.4G", _txt, "failed")
        _ph_detail.append("%s→%s" % (_lr, _ph))
        if _ph != A.PHASE_WAITING_BACKOFF:
            _ph_ok = False
    case("B6.36", "两种退避文案（**生产代码的真实输出**）都仍被 `_watch_phase` 映射到 "
         "PHASE_WAITING_BACKOFF（文案里去掉「退避」二字会让阶段**静默**退化成 OFFLINE）",
         _ph_ok, "；".join(_ph_detail),
         {"phases": _ph_detail})

    # ---- B6.32：skipped 不动退避（离线快版本）+ 接管/失败封顶值一致 ----
    _reset_state(A)
    _far32 = int(time.time()) + 600
    A.save_state({"last_result": "online", "fail_streak": 2,
                  "next_attempt_at": _far32,
                  "history": [{"t": "2026-10-03 10:00:00", "r": "online"}]})
    A.finish(A.RESULT_SKIPPED, "本轮跳过", extra={"reason": "probe"})
    _st32 = SB.read_state(A)
    case("B6.37", "① skipped 不动退避（B6.28 的离线快版本）"
         "② 接管等待 == 失败封顶 == 1800 秒（断言**数值关系**；"
         "写对象身份会恒真无鉴别力 —— constants 与 domain 是同一个对象）",
         int(_st32.get("next_attempt_at") or 0) == _far32
         and int(_st32.get("fail_streak") or 0) == 2
         and A.next_backoff(5) == A.TAKEOVER_BACKOFF == 1800,
         "next_attempt_at 未变=%s；fail_streak 未变=%s；"
         "next_backoff(5)=%s TAKEOVER_BACKOFF=%s"
         % (int(_st32.get("next_attempt_at") or 0) == _far32,
            int(_st32.get("fail_streak") or 0) == 2,
            A.next_backoff(5), A.TAKEOVER_BACKOFF),
         {"far": _far32, "takeover": A.TAKEOVER_BACKOFF})

    # ---- B6.33：静态守卫 —— 启发式的前提（next_attempt_at 只由 finish 写）----
    # 退避文案分流靠 `last_result` 推断来源，成立的前提是「`last_result` 与
    # `next_attempt_at` 永远由同一次 finish() 一起写」。这条把前提钉住：
    # 将来若有人在别处写 `st["next_attempt_at"]`，分流就会误判 ⇒ 必须先看到它红。
    import ast as _ast33
    import os as _os33          # unit_core 顶部没有 import os，这里局部引入
    # 本文件在 tests/harness/ 下 ⇒ 要剥三层才是仓库根
    _root33 = _os33.path.dirname(_os33.path.dirname(
        _os33.path.dirname(_os33.path.abspath(__file__))))
    _sites33 = []
    for _dirp, _dirs, _fs in _os33.walk(_os33.path.join(_root33, "src")):
        _dirs[:] = [d for d in _dirs if d != "__pycache__"]
        for _f in _fs:
            if not _f.endswith(".py"):
                continue
            _p33 = os.path.join(_dirp, _f)
            with open(_p33, encoding="utf-8") as _fh33:
                _tree33 = _ast33.parse(_fh33.read())
            for _n33 in _ast33.walk(_tree33):
                if not isinstance(_n33, _ast33.Assign):
                    continue
                for _t33 in _n33.targets:
                    # ⚠ **不限定变量名**：只认字面量 `st["next_attempt_at"]` 的话，
                    #   别人写 `st_now["next_attempt_at"] = …` 就溜过去了 ——
                    #   而那正是本条要防的事（变异⑦ 就是这么跑的）。
                    if (isinstance(_t33, _ast33.Subscript)
                            and isinstance(_t33.slice, _ast33.Constant)
                            and _t33.slice.value == "next_attempt_at"):
                        _rel33 = _os33.path.relpath(_p33, _root33).replace("\\", "/")
                        _sites33.append("%s:%d%s" % (
                            _rel33, _n33.lineno,
                            "" if isinstance(_t33.value, _ast33.Name)
                            and _t33.value.id == "st" else "(变量非 st)"))
    case("B6.38", "静态：`[\"next_attempt_at\"] = `（**任意变量名**）的全部赋值点都在 "
         "database/store.py（退避文案分流靠 last_result 推断来源，前提是这两个字段同源）",
         bool(_sites33) and all(s.startswith("src/database/store.py") for s in _sites33),
         "赋值点：%s" % (_sites33 or "无"),
         {"sites": _sites33})

    # 28) D20：OCR 子进程的解释器候选链（.venv → python_path.txt → 系统 python）
    #     判别新旧：以前 `_ocr_with_bundled_venv` 只认 <BASE_DIR>\.venv\...\python.exe，
    #     候选取不到就 `return None` → 明明别处装了 ddddocr 也白降级"弹浏览器"；
    #     现在逐个候选试、命中者连级别+路径写进日志。
    import subprocess as _sp

    real_sp_run = _sp.run

    class _FakeCompleted(object):
        def __init__(self, out=b"", err=b""):
            self.stdout, self.stderr, self.returncode = out, err, 0

    miss29 = os.path.join(SB.APP, "nonexistent", ".venv", "Scripts", "python.exe")
    spacey29 = os.path.join(SB.APP, "Program Files", "Py Space", "python.exe")
    help_text = b"usage: ddddocr [-h] ...\n(help printed to stdout by ddddocr)\n"

    calls29 = []

    def fake_run29(argv, **kw):
        calls29.append({"argv": list(argv), "kw": dict(kw)})
        if "nonexistent" in argv[0]:            # 候选起动不了（文件不在）
            raise FileNotFoundError(2, "系统找不到指定的文件。", argv[0])
        if "Py Space" in argv[0]:               # 第二个候选才"装了 ddddocr"
            return _FakeCompleted(b"A7K3")
        return _FakeCompleted(help_text, b"ModuleNotFoundError: No module named 'ddddocr'")

    real_cands29 = A._ocr_interpreter_candidates
    _reset_state(A)
    try:
        A._ocr_interpreter_candidates = lambda: [("项目 .venv", miss29),
                                                 ("python_path.txt 记的解释器", spacey29)]
        _sp.run = fake_run29
        code29 = A._ocr_with_bundled_venv(b"\xff\xd8fake-jpeg")
    finally:
        _sp.run = real_sp_run
        A._ocr_interpreter_candidates = real_cands29
    log29 = SB.read_log(A)
    a29 = calls29[-1]["argv"] if calls29 else []
    case("B6.29", "D20：候选①不可用→自动试候选②（含空格路径按 list 传参、命中者写进日志）",
         code29 == "A7K3" and len(calls29) == 2 and len(a29) == 4
         and a29[0] == spacey29 and a29[1] == "-c" and a29[2] == A._OCR_SNIPPET
         and a29[3].endswith(".jpg") and " " in a29[0]
         and "shell" not in calls29[-1]["kw"]
         and "python_path.txt 记的解释器" in log29 and spacey29 in log29,
         "返回=%r；候选调用 %d 次；末次 argv=%s（长度 %d，argv[0] 带空格=%s，无 shell=%s）；"
         "日志含命中级别+路径=%s"
         % (code29, len(calls29), a29[:1], len(a29), " " in (a29[0] if a29 else ""),
            "shell" not in calls29[-1]["kw"],
            ("python_path.txt 记的解释器" in log29 and spacey29 in log29)),
         {"argv": a29, "code": code29, "calls": [c["argv"][0] for c in calls29],
          "log_tail": log29.strip().splitlines()[-2:]})

    # 29) D20：所有候选都不可用 → 返回 None 且不抛（保持"降级弹浏览器"）
    calls30 = []

    def fake_run30(argv, **kw):
        calls30.append(list(argv))
        return _FakeCompleted(help_text, b"Traceback (most recent call last):\nModuleNotFoundError")

    real_cands30 = A._ocr_interpreter_candidates
    _reset_state(A)
    raised30 = False
    try:
        A._ocr_interpreter_candidates = lambda: [("项目 .venv", miss29),
                                                 ("系统 python", spacey29)]
        _sp.run = fake_run30
        try:
            code30 = A._ocr_with_bundled_venv(b"\xff\xd8fake-jpeg")
        except Exception as e:                  # noqa: BLE001 —— 抛出来就算红
            raised30 = True
            code30 = "RAISED:%r" % (e,)
    finally:
        _sp.run = real_sp_run
        A._ocr_interpreter_candidates = real_cands30
    log30 = SB.read_log(A)
    case("B6.30", "D20：三个候选全不可用 → 返回 None 且不抛（把「帮助信息打到 stdout」也当失败）",
         (not raised30) and code30 is None and len(calls30) == 2
         and "都试过了" in log30 and "非验证码内容" in log30,
         "返回=%r（抛了=%s）；试了 %d 个候选；日志含汇总=%s 含形态校验=%s"
         % (code30, raised30, len(calls30), "都试过了" in log30,
            "非验证码内容" in log30),
         {"code": code30, "tried": [c[0] for c in calls30], "raised": raised30})

    # 30) D20：候选解析 —— python_path.txt 容错 + §25 归一化（pythonw→python）+ 过滤
    import shutil as _sh
    hint31 = os.path.join(SB.APP, "python_path.txt")
    prod_pw = os.path.join(SB.PROD, ".venv", "Scripts", "pythonw.exe")
    prod_px = os.path.join(SB.PROD, ".venv", "Scripts", "python.exe")
    sub31 = []
    try:
        # (a) python_path.txt 记的是 pythonw.exe → 归一化成 python.exe 并被采用
        with open(hint31, "w", encoding="utf-8") as fh:
            fh.write(prod_pw + "\n")
        got31 = dict(A._ocr_interpreter_candidates())
        pw_ok31 = os.path.isfile(prod_pw) and os.path.isfile(prod_px)
        if pw_ok31:
            sub31.append(("pythonw→python 归一化",
                          got31.get("python_path.txt 记的解释器") == prod_px))
        # 没有 .venv（刚 clone / 没建虚拟环境）时这条子断言的前提不成立 ——
        # 它验的是"本机 .venv 里的 pythonw 能被归一化"，不是代码属性；
        # 同一段逻辑由下面 (f) 的纯函数断言覆盖，故这里不收录而不是判失败。
        # (b) 内容坏（不是存在的文件）→ 跳过、不抛
        with open(hint31, "w", encoding="utf-8") as fh:
            fh.write("这不是一个存在的路径\n\n")
        got31b = dict(A._ocr_interpreter_candidates())
        sub31.append(("坏内容跳过（不抛）", "python_path.txt 记的解释器" not in got31b))
        # (c) 空文件 → 跳过
        open(hint31, "w", encoding="utf-8").close()
        sub31.append(("空文件跳过",
                      "python_path.txt 记的解释器" not in dict(A._ocr_interpreter_candidates())))
        # (d) 沙箱里没有 .venv → 第一级被 isfile 过滤（生产才有）
        sub31.append(("不存在的 .venv 被过滤", "项目 .venv" not in got31b))
        # (e) 系统 python：which 选得到就必须在候选里；WindowsApps 占位程序不算
        wp31 = _sh.which("python")
        if wp31 and "\\WindowsApps\\" not in os.path.normcase(wp31):
            sub31.append(("系统 python 入选", "系统 python" in got31b))
        # (f) 纯函数：None/空串/带引号/不存在的 pythonw
        # 最后一条依赖"目标 python.exe 真实存在"（不存在就原样返回），
        # 没有 .venv 时一并跳过，其余边界照常断言。
        norm_edge = (A._normalize_python_exe(None) is None
                     and A._normalize_python_exe("  ") is None
                     and A._normalize_python_exe('"%s"' % prod_px) == prod_px)
        if pw_ok31:
            norm_edge = norm_edge and A._normalize_python_exe(prod_pw) == prod_px
        sub31.append(("_normalize_python_exe 边界", norm_edge))
    finally:
        try:
            os.remove(hint31)
        except OSError:
            pass
    bad31 = [n for n, ok in sub31 if not ok]
    case("B6.31", "D20：候选解析（python_path.txt 容错 + §25 归一化 + 存在性过滤）",
         not bad31 and len(sub31) >= 4,
         "%d 项子断言全过：%s" % (len(sub31), "；".join(n for n, ok in sub31))
         if not bad31 else "失败：%s（通过 %s）"
         % ("；".join(bad31), "；".join(n for n, ok in sub31 if ok)),
         {"subchecks": [[n, ok] for n, ok in sub31]})

    # 32) P1-11 / §21：OCR 失败进冷却，到点自动重试（不再一票否决到进程重启）
    #     旧实现是 `_ocr_failed` 布尔量：一旦失败就永久返回 None，直到重启程序 ——
    #     用户中途把识别组件装好了也恢复不了。现在改成时间冷却。
    calls_ocr = []
    real_engine32 = A._ocr_engine
    real_bundled32 = A._ocr_with_bundled_venv
    real_failed32 = A._ocr_failed_at
    saved_dddd = sys.modules.get("ddddocr", "__absent__")
    try:
        A._ocr_engine = None
        A._ocr_failed_at = 0.0
        sys.modules["ddddocr"] = None       # 让 `import ddddocr` 必然 ImportError
        A._ocr_with_bundled_venv = lambda img: (calls_ocr.append(img), None)[1]
        _reset_state(A)
        r1 = A.ocr_captcha(b"img")                        # 两条路都不通 → 进冷却
        r2 = A.ocr_captcha(b"img")                        # 冷却期内 → 不再白跑
        n_cool = len(calls_ocr)
        A._ocr_failed_at = time.time() - A.OCR_RETRY_COOLDOWN - 1   # 假装过了 10 分钟
        r3 = A.ocr_captcha(b"img")                        # 冷却结束 → 再试一次
        n_retry = len(calls_ocr)
        log32 = SB.read_log(A)
    finally:
        A._ocr_engine = real_engine32
        A._ocr_with_bundled_venv = real_bundled32
        A._ocr_failed_at = real_failed32
        if saved_dddd == "__absent__":
            sys.modules.pop("ddddocr", None)
        else:
            sys.modules["ddddocr"] = saved_dddd
    case("B6.32", "P1-11/§21：OCR 失败进 10 分钟冷却，到点自动重试（不再一票否决到重启）",
         r1 is None and r2 is None and r3 is None
         and n_cool == 1 and n_retry == 2 and "冷却结束" in log32,
         "三次返回=%s/%s/%s；冷却期内调用识别 %d 次（期望 1）；到点后累计 %d 次"
         "（期望 2）；日志含「冷却结束」=%s"
         % (r1, r2, r3, n_cool, n_retry, "冷却结束" in log32),
         {"cool_window_calls": n_cool, "after_retry_calls": n_retry,
          "cooldown": A.OCR_RETRY_COOLDOWN})


# ==================================================================== B9
def b9_console_decode(A):
    """Windows 控制台命令的**多编码解码**（2026-10-03 F4）。

    为什么这组单测必须存在：`core/proc.py::_pid_alive` /
    `service/watch.py::_process_cmdline` 这两个调用点**全被沙箱打桩掉了**
    （watch_unit 里十几处），改它们的解码方式**不会让任何现有用例变红** ——
    "改了没人会红"正是零覆盖的典型症状。所以解码本身与调用点都必须有断言。

    为什么放 `unit_core` 而不是 `watch_unit`：那里有 W16「整轮单测零 spawn」，
    而本组要**构造假的 GBK 字节**（真起子进程会污染 spawn 计数）。
    `unit_core` 没有 spawn 守卫，且本来就跑纯函数单测（B1 RSA / B2 DPAPI）。
    """
    d = A.decode_console_output

    case("B9.1", "decode_console_output：GBK 字节正确解出中文"
         "（本机 tasklist 就是 GBK —— 修复前在这里抛 UnicodeDecodeError）",
         d("中文".encode("gbk")) == "中文",
         "输入 %r → 输出 %r" % ("中文".encode("gbk")[:12], d("中文".encode("gbk"))))

    case("B9.2", "decode_console_output：UTF-8 字节同样正确"
         "（本机 netsh 是 UTF-8 —— 同一套 helper 必须同时吃下两种编码）",
         d("中文".encode("utf-8")) == "中文",
         "输入 %r → 输出 %r" % ("中文".encode("utf-8")[:12], d("中文".encode("utf-8"))))

    # 性质式：200 块**随机**字节（固定种子可复现）必须全部解出 str。
    # ⚠ 刻意不挑特定字节 —— 第一版挑了 b"\x80\x81\xfe\xff"，实测它虽然
    #   utf-8/gbk 都解不出，但断言仍然恒真：因为**函数末尾那行 latin-1 兜底**
    #   才是本体，编码表里删掉 latin-1 什么也没发生。性质式才真正锁住永不抛。
    import random as _rnd_mod
    _rnd = _rnd_mod.Random(20261003)
    _bad = []
    for _i in range(200):
        _raw = bytes(_rnd.randrange(256) for _ in range(64))
        try:
            if not isinstance(d(_raw), str):
                _bad.append("第 %d 块返回非 str" % _i)
        except Exception as e:                              # noqa: BLE001
            _bad.append("第 %d 块抛了 %r" % (_i, e))
    case("B9.3", "decode_console_output：200 块随机字节**全部解出 str、永不抛**"
         "（末尾 latin-1 兜底的意义就在这里；固定种子可复现）",
         not _bad, "失败的块：%s" % (_bad[:3] or "无"))

    case("B9.4", "decode_console_output：None / b'' → 空串"
         "（`_pid_alive` 的 `r.stdout or \"\"` 依赖这个契约）",
         d(None) == "" and d(b"") == "",
         "None→%r  b''→%r" % (d(None), d(b"")))

    case("B9.5", "decode_console_output：传 str 原样返回（幂等，防二次解码）",
         d("已是 str") == "已是 str", "str 幂等")

    # ---- B9.6 / B9.7：静态门禁，把今天的结论永久钉住 ----
    # ⚠ 必须用 **AST** 扫，不能用 `"text=True" in 源码文本` 那种字符串查找 ——
    #   本文件与 core/proc.py 的注释里就写着 "text=True" / "0x08000000" 这些字面
    #   （那是在解释"以前错在哪"），字符串查找会把**注释**当成代码 ⇒ 假红。
    import ast as _ast
    import io as _io
    import os as _os
    _root = _os.path.dirname(_os.path.dirname(_os.path.dirname(
        _os.path.abspath(__file__))))
    _subs, _hard, _noflag, _notimeout, _wrap = [], [], [], [], []
    for _dirpath, _dirs, _fs in _os.walk(_os.path.join(_root, "src")):
        _dirs[:] = [x for x in _dirs if x != "__pycache__"]
        for _f in _fs:
            if not _f.endswith(".py"):
                continue
            _rel = _os.path.relpath(_os.path.join(_dirpath, _f), _root)
            _rel = _rel.replace("\\", "/")
            _src = _io.open(_os.path.join(_dirpath, _f), encoding="utf-8",
                            errors="replace").read()
            # ⚠ 2026-10-03（本轮）：原来只扫含 "subprocess" 字样的文件 —— 那会**漏掉
            #   `network/iface.py` 这类"只调 run_windows_text、自己不 import
            #   subprocess"的文件，而它们同样会 spawn 子进程。
            if "subprocess" not in _src and "run_windows_text" not in _src:
                continue
            try:
                _tree = _ast.parse(_src)
            except SyntaxError:
                _subs.append("%s(语法错)" % _rel)
                continue
            for _node in _ast.walk(_tree):
                if isinstance(_node, _ast.Call):
                    _fn = _node.func
                    _nm = (_fn.attr if isinstance(_fn, _ast.Attribute)
                           else (_fn.id if isinstance(_fn, _ast.Name) else ""))
                    if _nm == "run_windows_text":
                        # 封装调用点：`run_windows_text` 的 timeout 默认 **None**
                        # （= 不设超时）⇒ 调用点不显式传就等于"忘了设"。
                        _wrap.append("%s:%d" % (_rel, _node.lineno))
                        if "timeout" not in set(k.arg for k in _node.keywords):
                            _notimeout.append("%s:%d(run_windows_text)"
                                              % (_rel, _node.lineno))
                        continue
                    if _nm not in ("run", "Popen", "check_output", "call"):
                        continue
                    _subs.append("%s:%d" % (_rel, _node.lineno))
                    _kw_names = set(k.arg for k in _node.keywords)
                    for _kw in _node.keywords:
                        # text=False 等价于"不设"，只有真值才算踩坑
                        if _kw.arg == "text" and not (
                                isinstance(_kw.value, _ast.Constant)
                                and _kw.value.value is False):
                            _subs[-1] += "(text=真值!)"
                    if "creationflags" not in _kw_names:
                        # 每个子进程调用都必须带 creationflags —— 否则会闪一个黑窗
                        _noflag.append("%s:%d" % (_rel, _node.lineno))
                    if "timeout" not in _kw_names:
                        # B9.10：每个子进程调用都必须显式带 timeout —— 否则一条卡住的
                        # 命令（taskkill / schtasks / 诊断工具）能把守望或 CLI 拖死。
                        # ⚠ 只查"关键字在不在"，不查值：`timeout=None` 是**显式声明
                        #   "本调用不设超时"**，属有意为之，门禁不替它做决定。
                        _notimeout.append("%s:%d" % (_rel, _node.lineno))
                elif isinstance(_node, _ast.Constant) and _node.value == 0x08000000:
                    _hard.append("%s:%d" % (_rel, _node.lineno))

    _bad_text = [x for x in _subs if "text=真值" in x]
    case("B9.6", "静态：src/ 里所有 subprocess 调用点都**没有真的传 text=真值**"
         "（text=True 不带 encoding = 按 locale 严格解码 = GBK 输出的死路）",
         not _bad_text,
         "踩坑处：%s（AST 扫到 %d 个子进程调用点）"
         % (_bad_text or "无", len(_subs)))

    _hard2 = [x for x in _hard if not x.startswith("src/core/constants.py")]
    case("B9.7", "静态：① 0x08000000 只在 core/constants.py ② 每个子进程调用都带 "
         "creationflags（否则会闪一个黑窗）",
         not _hard2 and not _noflag,
         "仍硬编码：%s；缺 creationflags：%s（AST 扫到 %d 个子进程调用点 / %d 处字面量）"
         % (_hard2 or "无", _noflag or "无", len(_subs), len(_hard)))

    case("B9.10", "静态：src/ 里**每个会 spawn 子进程的调用点**都显式带 timeout —— "
         "既包括直接 `subprocess.*`，也包括 `run_windows_text()`（它的 timeout 默认 "
         "None = 不设超时，不传就等于忘了）。缺了的话一条卡住的命令能把守望 / CLI 拖死；"
         "`timeout=None` 也算显式，表示有意不设超时",
         not _notimeout,
         "缺 timeout：%s（AST 扫到 %d 个直接 subprocess 调用点 + %d 个 "
         "run_windows_text 调用点）"
         % (_notimeout or "无", len(_subs), len(_wrap)))

    # ---- B9.8 / B9.9：调用点行为（打桩 run_windows_text ⇒ 零 spawn）----
    class _R(object):
        def __init__(self, out, rc=0, err=""):
            self.stdout, self.stderr, self.returncode = out, err, rc

    _real_rc = A.run_windows_text
    try:
        A.run_windows_text = lambda argv, timeout=None: _R('"python.exe","1"\r\n')
        _alive_true = A._pid_alive(123)
        A.run_windows_text = lambda argv, timeout=None: _R("")
        _alive_empty = A._pid_alive(123)
        A.run_windows_text = lambda argv, timeout=None: None
        _alive_none = A._pid_alive(123)
    finally:
        A.run_windows_text = _real_rc
    case("B9.8", "_pid_alive 三态：有 CSV 行→True / 空输出→False / 起不来→False"
         "（**不再有\"什么都吞\"的 except**：解码失败曾被降级成\"进程已死\"）",
         _alive_true is True and _alive_empty is False and _alive_none is False,
         "有行=%s 空输出=%s None=%s" % (_alive_true, _alive_empty, _alive_none))

    _calls = []

    def _two_stage(argv, timeout=None):
        _calls.append(argv[0])
        if argv[0] == "powershell":
            return None                     # PowerShell 挂 ⇒ 必须继续试 wmic
        return _R("CommandLine=C:\\py\\autologin.py --watch\r\n")

    _real_rc = A.run_windows_text
    try:
        A.run_windows_text = _two_stage
        _cl = A._process_cmdline(4242)
    finally:
        A.run_windows_text = _real_rc
    case("B9.9", "_process_cmdline：PowerShell 失败时**继续试 wmic**（两段式兜底未被简化掉）",
         _calls == ["powershell", "wmic"] and "autologin.py --watch" in (_cl or ""),
         "依次调用=%s 取到=%r" % (_calls, _cl))

    # ---- B9.11：调用点真的把**正数** timeout 传下去了 ----
    # B9.10 是静态门禁，只查"关键字在不在"；值它看不见。这条用替身捕获实参，
    # 把"传了 timeout"升级成"传了一个 > 0 的 timeout"。
    import service.servicectl as _sc
    _seen_to = []
    _real_rc2 = A.run_windows_text
    try:
        A.run_windows_text = lambda argv, timeout=None: (
            _seen_to.append(timeout) or _R("", 0))
        _sc._try_remove_task(print_fn=lambda *a, **k: None)
    finally:
        A.run_windows_text = _real_rc2
    case("B9.11", "注销计划任务：schtasks 调用**真的传了正数 timeout**"
         "（日志文案承诺了「起不来 / 超时」，而此前那个「超时」永远不会发生）",
         len(_seen_to) == 1 and isinstance(_seen_to[0], int) and _seen_to[0] > 0,
         "捕获到的 timeout 实参=%r" % (_seen_to,))


# ==================================================================== B8
def b8_mask(A):
    """账号脱敏（P0-2）：唯一实现 `core/mask.py` + 日志单点兜底。

    正例：手机号 → `138****8000`（前 3 后 4，中间固定 4 个 `*`）；
    负例：出口 IP / 门户 URL 参数 / 时间戳**一个字符都不许动** —— 那些是排查证据，
    被"顺手脱敏"等于把现场改坏。
    """
    case("B8.1", "mask_account：手机号保留前 3 后 4；空 / None / 短串安全返回",
         (A.mask_account("13800138000") == "138****8000"
          and A.mask_account("") == ""
          and A.mask_account(None) == ""
          and A.mask_account("abc") == "****"
          and A.mask_account("sandbox-user") == "san****user"),
         "手机号=%r 空=%r None=%r 短串=%r 非手机长串=%r"
         % (A.mask_account("13800138000"), A.mask_account(""), A.mask_account(None),
            A.mask_account("abc"), A.mask_account("sandbox-user")))

    # 负例：这些串里都没有"11 位手机号"，mask_text 必须**原样**返回
    keep = [
        "出口 IP 10.184.1.9",
        "http://218.26.145.168:8090/index.wlan?wlanuserip=198.18.0.1&ssid=CUCC-SXXY",
        "2026-10-01 19:55:12",
        "账号 8512345678",        # 10 位：不是手机号
        "编号 138001380001",      # 12 位：超出手机号位数，不能从中截 11 位
    ]
    changed = [s for s in keep if A.mask_text(s) != s]
    case("B8.2", "mask_text 负例：IP / 门户 URL / 时间戳 / 非 11 位数字串一律不动",
         not changed, "被误改：%s" % (changed or "无"))

    # 端到端：走真正的 log() / svc_log()（都经 `_format_line`）——文件里不许留完整号码
    open(A.LOG_PATH, "w", encoding="utf-8").close()
    if os.path.exists(A.SERVICE_LOG_PATH):
        os.remove(A.SERVICE_LOG_PATH)
    A.log("检测到未认证，开始登录（账号 13800138000，门户 http://p.test）", echo=False)
    A.svc_log("服务侧账号 13800138000 同样要脱敏", echo=False)
    main_log = open(A.LOG_PATH, encoding="utf-8").read()
    svc_text = open(A.SERVICE_LOG_PATH, encoding="utf-8").read()
    case("B8.3", "日志端到端：两条日志通道都只剩掩码，完整手机号不落盘",
         "13800138000" not in main_log and "138****8000" in main_log
         and "13800138000" not in svc_text and "138****8000" in svc_text,
         "autologin.log 含原号=%s 含掩码=%s；service.log 含原号=%s 含掩码=%s"
         % ("13800138000" in main_log, "138****8000" in main_log,
            "13800138000" in svc_text, "138****8000" in svc_text))

    # 流水（同时落 state.json 与 campus.db 的 events 表）里的账号字段也要脱敏
    st = {}
    A.record_event(st, "failed", account="13800138000", reason="x")
    ev = (st.get("history") or [{}])[-1]
    case("B8.4", "record_event 的 extra 账号字段入流水前已脱敏（两处落点同源）",
         ev.get("account") == "138****8000" and ev.get("reason") == "x",
         "extra=%s" % {k: v for k, v in ev.items() if k not in ("t", "r")})


def main():
    before = SB.prod_guard()
    # ⚠ 2026-10-01 观测到的 sandbox_util 缺陷（该文件不在本轨道写入范围，故在此兜底，
    #   等价于给它补一行 module-level `import json`）：
    #   `watcher_info()` 里用了 `json.load(...)` 读生产 state.json 的 watch.last_tick，
    #   但 sandbox_util.py 只在 prepare()/read_state() **函数内** import json →
    #   模块未定义 `json` → NameError 被 `except Exception: pass` 吞掉 →
    #   `last_tick` 永远是 None（分类器仍能用，但"可审计"的 last_tick 丢了，
    #   而且异常被静默）。注意 PROD 里 watch.last_tick 确实存在。
    #   这里注入模块属性补齐；若对方以后补了 import，本行自动失效。
    if not hasattr(SB, "json"):
        SB.json = json
    SB.prepare()
    A = SB.load()
    # ---- 2026-10-05 凭据硬化：让验收与"本机有没有 CampusLink/login 条目"无关 ----
    # `get_credentials` 现在**凭据管理器优先**。默认打成"条目不存在"⇒ 走的就是
    # **改造前那条 DPAPI 路径**（逐字相同），本文件其余用例的期望一个都不用改。
    # 取的是沙箱那份模块（`database.config.wincred`），不依赖 sys.path 顺序。
    _wc = sys.modules["database.config"].wincred
    _real_wincred_read = _wc.read_generic
    _wc.read_generic = lambda target: None
    Stubs = SB.Stubs

    b1_rsa(A)
    b2_dpapi(A)
    b3_config(A)
    b4_parse(A)
    b5_state(A)
    b6_main(A, Stubs)
    b8_mask(A)
    b9_console_decode(A)

    after, diffs = SB.assert_prod_untouched(before)
    # 2026-10-01：指纹是**整文件 sha256，分不清谁写的** —— 本机可能正跑着生产守望
    # （state.json 的 watch.last_tick 每 15 s 一跳、autologin.log 追加 [守望] 行），
    # 于是同一条用例"3 次连跑 2 绿 1 红"。按 sandbox_util 的分类器拆分：
    #   守望自有（WATCHER_OWNED 且确认守望在跑）→ explained；
    #   config.json / config.json.bak、或"守望没跑却在变" → 一律 unexplained，必须红。
    # **不是**"有守望就放行一切"：断言只认 unexplained 为空。
    explained, unexplained = SB.classify_prod_diffs(diffs)
    winfo = SB.watcher_info()
    case("B7.1", "生产目录无「未解释」改动（守望自有写入单独归类；config.* 必须一动不动）",
         not unexplained,
         "未解释差异=%s；守望自有差异=%s；守望=%s"
         % (unexplained or "无", explained or "无",
            ("PID %s last_tick=%s" % (winfo.get("pid"), winfo.get("last_tick")))
            if winfo else "未在跑"),
         {"before": before, "after": after, "explained": explained,
          "unexplained": unexplained, "watcher": winfo})

    # B7.1b 分类器负向对照（防止"有守望就放行一切"）。
    # 判别点：只要有人把类别放宽成"守望在跑 → 什么都算解释得了"，
    # 或者把 config.json 误加进 WATCHER_OWNED，这条立刻红。
    neg_names = ["config.json", "config.json.bak", "state.json", "watch.pid",
                 "autologin.log"]
    neg_explained, neg_unexplained = SB.classify_prod_diffs(neg_names)
    # 铁律一：config.* 永远不能算"守望自有"（不然配置被写坏也没人发现）
    neg_ok = "config.json" not in neg_explained and "config.json.bak" not in neg_explained
    if winfo:
        # 铁律二（守望在跑）：只有 WATCHER_OWNED 里的能进 explained
        neg_ok = neg_ok and "state.json" in neg_explained \
            and "state.json" not in neg_unexplained
    else:
        # 铁律二（守望没跑）：这批差异必须全部红色，一个都不许放过
        neg_ok = neg_ok and sorted(neg_unexplained) == sorted(neg_names)
    # 铁律三（观测能力）：守望在跑时 watcher_info() 必须真能报出 last_tick ——
    # 这正是 sandbox_util 少一行 `import json` 时会红的地方（现在是 main() 顶部注入兜住）。
    tick_ok = (winfo is None) or (winfo.get("last_tick") is not None)
    neg_ok = neg_ok and tick_ok
    case("B7.1b", "分类器负向对照：config.json / config.json.bak 永不被当「守望自有」放过",
         neg_ok,
         "构造差异=config.json/config.json.bak/state.json/watch.pid/autologin.log → "
         "explained=%s unexplained=%s（守望%s；last_tick 可读=%s）"
         % (neg_explained or "无", neg_unexplained or "无",
            ("PID %s 在跑，state.json/watch.pid 才能被归为自有" % winfo.get("pid"))
            if winfo else "未在跑，全部必须红色",
            tick_ok),
         {"explained": neg_explained, "unexplained": neg_unexplained,
          "watcher": winfo, "last_tick_readable": tick_ok})

    # B7.1c 分类器**名字口径**回归（2026-10-01 修既有缺陷时补）。
    # `prod_guard()` 给的键是带前缀的（"data/state.json"），而 WATCHER_OWNED 写的是
    # 裸名 —— 以前直接比对永远匹配不上，守望一写盘就把 state.json/campus.db 报成
    # "未解释差异"（B7.1 时红时绿；B7.1b 传裸名恰好绕过，所以没暴露）。
    # 这条用**前缀名**复现真实调用形态，口径再被改回去立刻红。
    pref_names = ["data/state.json", "data/autologin.log", "data/watch.pid",
                  "data/campus.db", "data/config.json"]
    p_explained, p_unexplained = SB.classify_prod_diffs(pref_names)
    p_ok = True
    if winfo:
        p_ok = ("data/state.json" in p_explained
                and "data/campus.db" in p_explained
                and "data/config.json" in p_unexplained)
    else:
        p_ok = sorted(p_unexplained) == sorted(pref_names)
    case("B7.1c", "分类器口径归一：带前缀的生产差异也要能认出「守望自有」",
         p_ok,
         "构造差异=%s → explained=%s unexplained=%s（守望%s）"
         % (pref_names, p_explained or "无", p_unexplained or "无",
            ("PID %s 在跑" % winfo.get("pid")) if winfo else "未在跑"),
         {"explained": p_explained, "unexplained": p_unexplained})

    # ======= B10 日志硬化（Phase 4.1）：日志失败必须**可观察**，且绝不影响业务 =======
    # 背景（Release Audit / RISK-3）：`logio._write_log_line` 的追加失败曾是
    # `except Exception: pass` —— 磁盘满 / 权限不足 / 文件被占时，**日志行彻底丢失
    # 且没有任何提示**，排障信息随之消失。违反项目硬约束「日志系统不得静默失败」，
    # 且与该函数 docstring 的承诺不符。
    # 本组钉住三件事：① 失败留痕（stderr 兜底）；② 失败不影响业务、恢复后仍能写；
    # ③ 正常路径**一字不变**（同路径 / 同格式 / 同轮转，且不误报）。
    import contextlib as _cx
    import io as _io
    _L = sys.modules["core.logio"]
    # 让日志从"干净的小文件"开始：否则前面用例写大的日志会触发**真实轮转**，
    # 使 B10.1 的"文件未变"断言假红（轮转会把文件搬走）。
    open(A.LOG_PATH, "w", encoding="utf-8").close()
    for _p in (A.LOG_PATH + ".old", A.LOG_PATH + ".old.1"):
        if os.path.isfile(_p):
            os.remove(_p)
    _had_open = "open" in vars(_L)
    _saved_open = vars(_L).get("open")

    def _stub_fail_open(*_a, **_k):
        raise PermissionError(13, "Permission denied（测试桩：模拟日志文件不可写）")

    def _set_fail_open(_on):
        """把 logio 的 `open` 换成失败桩 / 还原（模块级名字优先于 builtins）。"""
        if _on:
            _L.open = _stub_fail_open
        elif _had_open:
            _L.open = _saved_open
        else:
            try:
                del _L.open
            except AttributeError:
                pass

    # ---- B10.1 追加失败 → stderr 兜底留痕（不再静默）----
    _before = open(A.LOG_PATH, encoding="utf-8").read()
    _err = _io.StringIO()
    _set_fail_open(True)
    try:
        with _cx.redirect_stderr(_err):
            A.log("B10.1 这条日志注定写不进去", echo=False)
    finally:
        _set_fail_open(False)
    _after = open(A.LOG_PATH, encoding="utf-8").read()
    _etext = _err.getvalue()
    case("B10.1", "日志追加失败不再静默：走 stderr 兜底留痕（且该行确实没落盘）",
         "日志写入失败" in _etext and "PermissionError" in _etext
         and "B10.1 这条日志注定写不进去" not in _etext      # 兜底只报原因，不复述内容
         and _after == _before,
         "stderr=%r 文件未变=%s" % (_etext.strip()[:150], _after == _before))

    # ---- B10.2 日志失败 != 程序失败：不抛异常，且恢复后仍能正常写 ----
    _raised = None
    _err2 = _io.StringIO()
    _set_fail_open(True)
    try:
        with _cx.redirect_stderr(_err2):
            try:
                A.log("B10.2-a", echo=False)        # 主日志通道
                A.svc_log("B10.2-b", echo=False)    # 服务日志通道（同一实现）
            except Exception as _e:                 # noqa: BLE001
                _raised = _e
    finally:
        _set_fail_open(False)
    A.log("B10.2 恢复后仍能写", echo=False)
    _resumed = "B10.2 恢复后仍能写" in open(A.LOG_PATH, encoding="utf-8").read()
    case("B10.2", "日志失败不影响业务：两条通道都不抛异常，恢复后**仍能正常写入**",
         _raised is None and _resumed,
         "异常=%r 恢复后可写=%s" % (_raised, _resumed))

    # ---- B10.3 正常路径一字不变：路径 / 格式 / 轮转都不变，且**不误报** ----
    _err3 = _io.StringIO()
    with _cx.redirect_stderr(_err3):
        A.log("B10.3 正常一行", echo=False)
    _txt = open(A.LOG_PATH, encoding="utf-8").read()
    _lines = [l for l in _txt.splitlines() if l]
    _last = _lines[-1] if _lines else ""
    _line_ok = (_last.endswith("B10.3 正常一行") and _last.startswith("[")
                and _last[1:5].isdigit() and _last[5] == "-" and _last[6:8].isdigit())
    # 轮转仍按 limit 工作（小阈值直接调 rotate_log，不碰生产阈值）
    _tmp_rot = os.path.join(SB.APP, "b10_rotate.log")
    with open(_tmp_rot, "w", encoding="utf-8") as _fh:
        _fh.write("x" * 100)
    _rot_ok = (_L.rotate_log(limit=10, path=_tmp_rot) is True
               and os.path.isfile(_tmp_rot + ".old"))
    for _p in (_tmp_rot, _tmp_rot + ".old", _tmp_rot + ".old.1"):
        if os.path.isfile(_p):
            os.remove(_p)
    case("B10.3", "正常路径一字不变：路径 / 格式 / 轮转都不变，且**不产生任何 stderr 误报**",
         _line_ok and _rot_ok and _err3.getvalue() == "",
         "格式命中=%s 轮转=%s stderr=%r" % (_line_ok, _rot_ok, _err3.getvalue()[:80]))

    # 2026-10-03 验收：**用例编号必须唯一**。
    # 为什么加这条：补B6.39/B6.40 时我先把它们写成 B6.28/B6.29，
    # 而这两个号**已被既有用例占用**（D4成本为0 / D20 候选解析）——
    # 结果两条用例同名并存，`evidence/unit-results.md` 里出现重复行，
    # 而且**按编号检索会拿到错的那条**。这类错不报红、不影响退出码，纯靠人记。
    _ids = [r["id"] for r in RESULTS]
    _dup = sorted({i for i in _ids if _ids.count(i) > 1})
    case("B7.3", "用例编号全局唯一（补用例时抢号会让证据表出现两行同名，检索也拿错）",
         not _dup,
         "重复编号：%s（共 %d 条用例）" % ("、".join(_dup) if _dup else "无", len(_ids)),
         {"duplicates": _dup})

    ok_n = sum(1 for r in RESULTS if r["ok"])
    skip_n = sum(1 for r in RESULTS if r.get("skipped"))
    total = len(RESULTS)
    fail_n = total - ok_n - skip_n
    summary = {"total": total, "passed": ok_n, "failed": fail_n, "skipped": skip_n,
               "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
               "sandbox": SB.SANDBOX_ROOT, "cases": RESULTS,
               "prod_guard_diffs": diffs,
               # 2026-10-01：把"谁写的"一并落盘，便于事后审计（不靠人解释）
               "prod_guard_explained": explained,
               "prod_guard_unexplained": unexplained,
               "prod_guard_watcher": winfo}

    os.makedirs(EVID, exist_ok=True)
    with open(os.path.join(EVID, "unit-results.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=2)

    md = ["# 离线单测结果（B1-B7）", "",
          "生成时间：%s" % summary["generated_at"],
          "沙箱：`%s`" % SB.SANDBOX_ROOT,
          "总计 **%d** 项：通过 **%d**，失败 **%d**，跳过 **%d**"
          % (total, ok_n, fail_n, skip_n), "",
          "| 编号 | 用例 | 结论 | 证据摘要 |", "|---|---|---|---|"]
    for r in RESULTS:
        md.append("| %s | %s | %s | %s |" % (
            r["id"], r["name"],
            "通过" if r["ok"] else ("跳过" if r.get("skipped") else "**失败**"),
            (r["detail"] or "").replace("|", "\\|")[:160]))
    with open(os.path.join(EVID, "unit-results.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")

    print("\n合计 %d 项，通过 %d，失败 %d，跳过 %d；未解释的生产差异：%s；"
          "守望自有差异：%s；守望：%s"
          % (total, ok_n, fail_n, skip_n, unexplained or "无", explained or "无",
             ("PID %s last_tick=%s" % (winfo.get("pid"), winfo.get("last_tick")))
             if winfo else "未在跑"))
    SB.cleanup()
    return 0 if fail_n == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
