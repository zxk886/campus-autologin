# -*- coding: utf-8 -*-
"""守望模式（--watch）离线单测：判定逻辑 + 单实例 + 一轮假巡检。

全部离线：SSID/IP/main 都用桩，不联网、不弹窗、不写生产文件
（state.json 只读用来取 last_ok）。

用法：.venv\\Scripts\\python.exe -B 验收证据\\harness\\watch_unit.py
"""
import contextlib
import io
import json
import os
import sys
import threading
import time

HARNESS = os.path.dirname(os.path.abspath(__file__))
PROD = os.path.dirname(os.path.dirname(HARNESS))
sys.path.insert(0, os.path.join(PROD, "src"))
# 2026-10-03 F12：本文件原先**完全没做沙箱隔离** —— `import autologin` 直连生产目录，
# 任何调 `finish()` / `save_state()` 的用例都会**写生产 state.json / campus.db**
# （`db_unit`、`unit_core` 都走 `SB.prepare()` + `SB.load()`，只有这里漏了）。
# 顺带说明：生产库里那两条 `ssidA/ssidB` 的测试垃圾一度被我误判成这里造成的，
# 实际是我自己用 `python -c` 打真实 `src/` 留下的（见当日记忆）。
import sandbox_util as SB  # noqa: E402

CASES = []


def case(cid, title, ok, detail="", extra=None):
    CASES.append({"id": cid, "title": title, "ok": bool(ok), "detail": detail,
                  "extra": extra or {}})
    print("[%s] %-6s %s\n        -> %s" % ("PASS" if ok else "FAIL", cid, title, detail))


def _prod_hashes():
    """生产 `data/campus.db` + `state.json` 的 sha256（不存在记 '-'）。

    W16.2 用它证明"本套件不写生产" —— F12 之前本文件**完全没有沙箱隔离**，
    任何调 `finish()` / `save_state()` 的用例都会直接改生产文件。
    """
    import hashlib
    out = {}
    for name in ("campus.db", "state.json"):
        p = os.path.join(PROD, "data", name)
        try:
            with open(p, "rb") as fh:
                out[name] = hashlib.sha256(fh.read()).hexdigest()[:12]
        except OSError:
            out[name] = "-"                 # 生产还没有这个文件 ⇒ 跑完也不该出现
    return out


def main():
    # ⚠ 2026-10-03 F12：纳入沙箱（与 db_unit / unit_core 对齐）。
    #   `prepare()` 把生产文件复制进沙箱并重定向数据目录；`load()` 从**沙箱副本**
    #   import 并钉住 BASE_DIR/STATE_PATH/LOG_PATH —— 二者缺一，仍会写生产。
    _prod_before = _prod_hashes()      # W16.2：跑完整个套件后生产文件指纹必须不变
    SB.prepare()
    A = SB.load()
    # ⚠ 把 `time` 换回**真模块**：`SB.load()` 会用 `_TimeShim` 把 `sleep` 打成记空操作的桩
    #   （给离线用例提速）。但 W18 断言的是"**卡住的 0.6 秒里主循环仍在巡检**" ——
    #   没有真实经过的时间，那 0.6 秒里的轮数必然是 0，用例就废了。
    #   本文件沙箱化之前用的就是真 `time`，这里显式还原以保持原有计时语义。
    A.time = time

    # ⚠ 别碰生产的 watch.pid（本文件的说明是"不写生产文件"）：
    #   `do_watch` 启动时写它、退出时**删它**。2026-10-01 实测：跑一次守望单测，
    #   就把用户正在运行的守望的 watch.pid 删掉了 —— 之后 `--watch-stop` 会以为
    #   "守望没在跑"。所以这里把 pid 文件指到 %TEMP%（结束时还原并清掉）。
    _real_pid_path = A.watch_pid_path
    _tmp_pid_path = os.path.join(os.environ.get("TEMP", "."), "watch_unit.pid")
    A.watch_pid_path = lambda: _tmp_pid_path

    # 认证 worker（方案 §30）在本文件里换成**同步执行**：worker 线程与主循环谁先跑
    # 是随机的，不换的话 W4/W6/W11 的"观测采样顺序"会变成抽奖（同一份代码时绿时红）。
    # 异步行为由 W18 专门验证（那一条会把真线程换回来）。
    _real_worker_thread = A._login_worker_thread
    A._login_worker_thread = lambda target: (target(), None)[1]

    # 网络健康诊断默认给"公网可达"的桩（2026-10-01）：`iterations >= 12` 的用例
    # （W7 / W9 / W18 …）会走到那一轮 —— 不打桩就是**真 diagnose()**：起真 netsh、
    # 发真 DNS/HTTPS 请求，于是 W16「整轮零 spawn」直接红。需要"触发"语义的用例
    # （W6）自己覆盖这个桩。
    _real_diagnose = A.diagnose
    _health_ok = A.NetworkHealth(A.WIFI_CONNECTED, "太谷农大-cucc-19343-5G",
                                 "10.184.1.7", True, True, A.HEALTH_ONLINE, "公网可达")
    A.diagnose = lambda **kw: _health_ok

    # 全程记录**任何**子进程创建（W16 断言为 0）：本文件必须"零 spawn"——
    # 不起真 `--watch`、不起 netsh/tasklist、不弹窗。2026-10-01 排查集成期的
    # "两个 pythonw --watch" 时用得上：先证明单测不是泄漏源，再找真凶。
    import subprocess as _sp
    _spawns = []
    _sp_real = {"Popen": _sp.Popen, "run": _sp.run}

    def _count_spawn(name, fn):
        def _w(*a, **kw):
            _spawns.append("%s: %s" % (name, (a[0] if a else kw.get("args"))))
            return fn(*a, **kw)
        return _w

    _sp.Popen = _count_spawn("Popen", _sp_real["Popen"])
    _sp.run = _count_spawn("subprocess.run", _sp_real["run"])

    now = time.time()
    old = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now - 600))
    fresh = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now - 5))

    # ---------------- W1 判定矩阵 ----------------
    rows = [
        ("校园 SSID + IP 变了 + 上次成功很久以前", "太谷农大-cucc-19343-5G",
         "10.184.1.9", "10.184.1.7", old, True),
        ("校园 SSID（2.4G AP）+ IP 变了", "太谷农大-cucc-19343-2.4G",
         "10.184.220.5", "10.184.96.232", old, True),
        ("校园 SSID 大小写不同也要认", "太谷农大-cucc-19343-2.4G",
         "10.184.220.6", "10.184.220.5", old, True),
        ("IP 没变 → 不触发", "太谷农大-cucc-19343-5G",
         "10.184.1.9", "10.184.1.9", old, False),
        ("非校园 SSID（手机热点）→ 不触发", "iPhone-Demo",
         "172.20.10.3", "10.184.1.7", old, False),
        ("刚成功过（5 秒前）→ 先不触发", "太谷农大-cucc-19343-5G",
         "10.184.1.9", "10.184.1.7", fresh, False),
        ("首次观测（还没有上一个 IP）→ 只记基准", "太谷农大-cucc-19343-5G",
         "10.184.1.9", None, old, False),
        ("拿不到 IP → 不触发", "太谷农大-cucc-19343-5G", None, "10.184.1.7", old, False),
        ("拿不到 SSID → 不触发", None, "10.184.1.9", "10.184.1.7", old, False),
    ]
    bad = []
    detail = []
    for name, ssid, ip, last_ip, last_ok, want in rows:
        got, why = A.watch_should_login(ssid, ip, last_ip, last_ok, now=now)
        detail.append("%s: %s（%s）" % (name, got, why))
        if got != want:
            bad.append("%s 期望 %s 实际 %s" % (name, want, got))
    case("W1", "watch_should_login 判定矩阵（9 种情形）", not bad,
         "；".join(detail) if not bad else "；".join(bad), {"rows": detail})

    # ---------------- W2 时间解析 ----------------
    case("W2.1", "parse_ts 正常解析", A.parse_ts("2026-09-28 22:37:55") is not None)
    case("W2.2", "parse_ts 坏输入返回 None（不抛）",
         A.parse_ts("半截时间") is None and A.parse_ts(None) is None)

    # ---------------- W3 单实例互斥体 ----------------
    ok1, _h1 = A._single_instance("CampusNetAutoLogin-UnitTest")
    ok2, _h2 = A._single_instance("CampusNetAutoLogin-UnitTest")
    case("W3", "命名互斥体单实例：第二次拿到 False（不会两个守望一起提交）",
         ok1 is True and ok2 is False, "第一次=%s 第二次=%s" % (ok1, ok2))

    # ---------------- W4 真跑 do_watch：用打桩的观测序列喂它 ----------------
    # 采样节奏：`current_ssid()` 读当前观测，`local_ip()` 顺手推进到下一次观测
    #（do_watch 每轮就是"看 SSID + 看 IP"各一次）。
    # 观测序列（A=A 点、B=A 点换 IP、C=手机热点、D=另一个 AP）：
    A_ = ("太谷农大-cucc-19343-5G", "10.184.1.7")
    B_ = ("太谷农大-cucc-19343-5G", "10.184.1.9")
    C_ = ("iPhone-Demo", "172.20.10.9")
    D_ = ("太谷农大-cucc-19343-2.4G", "10.184.220.5")
    seq = [A_, A_, B_, A_, C_, D_, D_]
    # 预期：启动时 main 一次（常规认证）；B 那次触发一次；D 那次触发一次 = 共 3 次。
    step = [0]
    cur = {"ssid": None, "ip": None}

    def advance():
        i = min(step[0], len(seq) - 1)
        step[0] += 1
        cur["ssid"], cur["ip"] = seq[i]
        return cur["ip"]

    calls = []
    logs = []
    real = {"current_ssid": A.current_ssid, "local_ip": A.local_ip,
            "ensure_login": A.ensure_login,
            "load_state": A.load_state, "save_state": A.save_state,
            "log": A.log, "single": A._single_instance}
    try:
        A.current_ssid = lambda: cur["ssid"]
        A.local_ip = advance
        # Phase 1（2026-10-02）：worker 直呼 login_manager.ensure_login()，
        # 不再穿 cli.main.main —— 观测缝随之换成 A.ensure_login；
        # 断言语义不变：启动 1 次 + IP 变化触发 2 次，共 3 次，且不带参数。
        A.ensure_login = lambda *a, **k: (calls.append(a), 0)[1]
        A.load_state = lambda: {"last_ok": old}       # 假装上次成功在 10 分钟前
        A.save_state = lambda st: None                # 绝不写生产 state.json
        A.log = lambda msg: logs.append(str(msg))
        A._single_instance = lambda *a, **k: (True, None)   # 互斥体见 W3
        A.do_watch(interval=0.01, iterations=len(seq))
    finally:
        for k, v in real.items():
            setattr(A, k, v)
    watch_logs = [x for x in logs if "[守望]" in x]
    fired = [x for x in watch_logs if "开始自动认证" in x]
    case("W4", "真跑 do_watch（桩观测）：共 3 次认证（1 次启动 + 2 次 IP 变化触发）",
         len(calls) == 3 and len(fired) == 2 and all(len(c) == 0 for c in calls),
         "认证调用 %d 次（期望 3）；因 IP 变化触发的 %d 次（期望 2）；"
         "触发原因=%s" % (len(calls), len(fired),
                          [x.split("] ", 1)[-1] for x in fired]),
         {"login_calls": len(calls), "fires": len(fired),
          "fire_reasons": [x.split("] ", 1)[-1] for x in fired]})

    # ---------------- W6 网络健康诊断触发：IP 不变但公网不可达 ----------------
    # 2026-09-29 新增、2026-10-01 升级：BRAS 会话过期时 IP 常常不变，只看"IP 变没变"
    # 会漏掉，所以守望每隔一段真探一次外网。原来探的是 check_online（只答在线/离线），
    # 现在换成**五项体检** `diagnose`（WiFi 状态 / SSID / IP / DNS / HTTPS）——
    # 请求频率不变（同一时间窗口探一次），但信号更全。
    # 这里把轮次门槛压到 3 轮、墙钟下限压到 0，验证"SSID/IP 全程不变 + 公网一直不可达"
    # 也能触发认证。
    cur2 = {"ssid": None, "ip": None}

    def advance2():
        cur2["ssid"], cur2["ip"] = A_        # 观测恒定 → watch_should_login 永不触发
        return cur2["ip"]

    calls2, logs2 = [], []
    real2 = {"current_ssid": A.current_ssid, "local_ip": A.local_ip,
             "ensure_login": A.ensure_login,
             "load_state": A.load_state, "save_state": A.save_state, "log": A.log,
             "single": A._single_instance, "diagnose": A.diagnose,
             "every": A.WATCH_OFFLINE_EVERY, "hint": A.WATCH_HEALTH_INTERVAL}
    try:
        A.current_ssid = lambda: cur2["ssid"]
        A.local_ip = advance2
        A.ensure_login = lambda *a, **k: (calls2.append(a), 0)[1]
        A.load_state = lambda: {"last_ok": old}
        A.save_state = lambda st: None
        A.log = lambda msg: logs2.append(str(msg))
        A._single_instance = lambda *a, **k: (True, None)
        # 五项体检桩：WiFi 正常 + IP 存在 + 公网不可达 → 疑似认证失效
        A.diagnose = lambda **kw: A.NetworkHealth(
            A.WIFI_CONNECTED, cur2["ssid"], cur2["ip"], True, False,
            A.HEALTH_AUTH_LOST, "HTTPS 不可达")
        A.WATCH_OFFLINE_EVERY = 3
        A.WATCH_HEALTH_INTERVAL = 0
        A.do_watch(interval=0.01, iterations=7)
    finally:
        A.current_ssid = real2["current_ssid"]
        A.local_ip = real2["local_ip"]
        A.ensure_login = real2["ensure_login"]
        A.load_state = real2["load_state"]
        A.save_state = real2["save_state"]
        A.log = real2["log"]
        A._single_instance = real2["single"]
        A.diagnose = real2["diagnose"]
        A.WATCH_OFFLINE_EVERY = real2["every"]
        A.WATCH_HEALTH_INTERVAL = real2["hint"]
    fires2 = [x for x in logs2 if "开始自动认证" in x]
    reasons2 = [x.split("] ", 1)[-1] for x in fires2]
    case("W6", "网络健康诊断触发：WiFi+IP 正常但公网不可达，IP 不变也照样认证",
         len(fires2) == 2 and len(calls2) == 3
         and all("疑似认证失效" in x for x in fires2),
         "认证调用 %d 次（期望 3 = 启动 1 + 体检触发 2）；触发原因=%s"
         % (len(calls2), reasons2),
         {"login_calls": len(calls2), "fires": len(fires2), "fire_reasons": reasons2})

    # ---------------- W7 SSID 节流：IP 没变时不每轮都起 netsh ----------------
    ssid_calls = [0]
    ips = [("10.184.1.7",)] * 12              # IP 一直不变

    def fake_ssid():
        ssid_calls[0] += 1
        return "太谷农大-cucc-19343-5G"

    seq_ip = iter(ips)
    real2 = {"ssid": A.current_ssid, "ip": A.local_ip,
             "ensure_login": A.ensure_login,
             "load_state": A.load_state, "save_state": A.save_state,
             "log": A.log, "single": A._single_instance}
    try:
        A.current_ssid = fake_ssid
        A.local_ip = lambda: next(seq_ip)[0]
        A.ensure_login = lambda *a, **k: 0
        A.load_state = lambda: {"last_ok": old}
        A.save_state = lambda st: None
        A.log = lambda msg: None
        A._single_instance = lambda *a, **k: (True, None)
        A.do_watch(interval=0.001, iterations=12)
    finally:
        for k, v in real2.items():
            setattr(A, {"ssid": "current_ssid", "ip": "local_ip",
                        "ensure_login": "ensure_login",
                        "load_state": "load_state", "save_state": "save_state",
                        "log": "log", "single": "_single_instance"}[k], v)
    # 12 轮不变 IP：启动基准 1 次 + 每 WATCH_SSID_REFRESH(6) 轮 1 次 ≈ 3 次，
    # 旧实现是每轮 1 次（=12 次）
    expect = 1 + 2 + 1
    case("W7", "守望 SSID 节流：IP 不变时 netsh 查询从 12 次降到 ~3 次",
         2 <= ssid_calls[0] <= expect,
         "12 轮共查 SSID %d 次（旧实现 12 次；WATCH_SSID_REFRESH=%d）"
         % (ssid_calls[0], A.WATCH_SSID_REFRESH),
         {"ssid_calls": ssid_calls[0], "ticks": 12})

    # ---------------- W8 http() 复用 opener（探测路径） ----------------
    op1 = A._opener(None, None)
    op2 = A._opener(None, None)
    op3 = A._opener("10.184.1.7", None)
    op4 = A._opener(None, [])                 # 带 jar（登录会话）→ 必须不同实例
    case("W8", "http() 探测路径复用同一个 opener；带 cookie jar 时另建（不串会话）",
         op1 is op2 and op3 is not op1 and op4 is not op1,
         "同一 key 两次为同一对象=%s；不同 source_ip 不同=%s；带 jar 不同=%s"
         % (op1 is op2, op3 is not op1, op4 is not op1))

    # ---------------- W5 CLI 参数接线 ----------------
    # 2026-10-01 分层重构：main() 已从 src/autologin.py 移到 src/cli/main.py
    # （autologin.py 变成只做再导出的兼容门面）。断言的目标没变 —— 仍是
    # "参数分支接在 main() 里"，只是实现换了文件。
    src = open(os.path.join(PROD, "src", "cli", "main.py"), encoding="utf-8").read()
    case("W5.1", "--watch / --watch-stop 已接进 main() 的参数分支",
         'if "--watch-stop" in argv' in src and 'if "--watch" in argv' in src)
    case("W5.2", "安装.bat 注册的计划任务带 --watch",
         "--watch" in open(os.path.join(PROD, "scripts", "安装.bat"), encoding="utf-8",
                           errors="replace").read())
    case("W5.3", "启动/停止守望.bat 都在",
         os.path.isfile(os.path.join(PROD, "scripts", "启动守望.bat"))
         and os.path.isfile(os.path.join(PROD, "scripts", "停止守望.bat")))

    # ---------------- W9 失败退避：退避期内不再自动提交（方案 §4） ----------------
    # 场景：上一次认证失败，state 里写了 next_attempt_at = 1 小时后；
    #       期间 IP 一直在变（旧实现每轮都会触发 → 每 60 秒重发一次认证）。
    case("W9.1", "退避档位逐级递增（5/15/60/300/1800，上限 30 分钟）",
         [A.next_backoff(i) for i in range(0, 7)] == [0, 5, 15, 60, 300, 1800, 1800],
         "next_backoff(0..6) = %s" % [A.next_backoff(i) for i in range(0, 7)],
         {"steps": [A.next_backoff(i) for i in range(0, 7)]})

    # ---- W9.2 接管退避按网络身份重置（2026-10-03 F6）----
    # 与 W9.1 并列：那张表钉"失败退避"，这张钉"接管退避"。
    _tk = A.takeover_backoff_seconds
    _t = [("同身份（SSID+IP 都没变）", ("ssidA", "10.0.0.1"), ("ssidA", "10.0.0.1"), 1800),
          ("换了 SSID（换 AP）", ("ssidA", "10.0.0.1"), ("ssidB", "10.0.0.1"), 0),
          ("同 SSID 换了出口 IP", ("ssidA", "10.0.0.1"), ("ssidA", "10.0.0.2"), 0),
          ("两侧都读不到（首次运行）", None, None, 1800),
          ("从「没记录」变成有记录", None, ("ssidA", "10.0.0.1"), 0),
          ("从有记录变成「读不到」", ("ssidA", "10.0.0.1"), None, 0),
          ("两侧 SSID 都读不到、IP 相同", ("", "10.0.0.1"), ("", "10.0.0.1"), 1800),
          ("两侧 SSID 都读不到、IP 不同", ("", "10.0.0.1"), ("", "10.0.0.2"), 0)]
    _bad_tk = [(n, g, w) for (n, p_, c_, w) in _t
               for g in [_tk(p_, c_)] if g != w]
    case("W9.2", "接管退避：同一身份 1800（保守）/ 换了身份 0（可立即重试）；"
         "**两侧都读不到时保持 1800**（首次运行不能变成 0，否则门户反复弹确认）",
         not _bad_tk,
         "不符合预期：%s（实际值 %s）"
         % (_bad_tk or "无", [(n, _tk(p_, c_)) for (n, p_, c_, _w) in _t]),
         {"table": [(n, _tk(p_, c_)) for (n, p_, c_, _w) in _t]})

    # 观察序列要比轮数长：第 12 轮必须还是"新 IP"，否则退避闸门根本没被问到
    seq9 = [("太谷农大-cucc-19343-5G", "10.184.%d.7" % i) for i in range(1, 16)]
    step9 = [0]
    cur9 = {"ssid": None, "ip": None}

    def advance9():
        i = min(step9[0], len(seq9) - 1)
        step9[0] += 1
        cur9["ssid"], cur9["ip"] = seq9[i]
        return cur9["ip"]

    calls9, logs9 = [], []
    far9 = int(time.time()) + 3600
    real9 = {"ssid": A.current_ssid, "ip": A.local_ip, "login": A.ensure_login,
             "load_state": A.load_state, "save_state": A.save_state,
             "log": A.log, "single": A._single_instance,
             "diagnose": A.diagnose}
    try:
        A.current_ssid = lambda: cur9["ssid"]
        A.local_ip = advance9
        A.ensure_login = lambda *a, **k: (calls9.append(a), 0)[1]
        A.load_state = lambda: {"last_ok": old, "fail_streak": 3,
                                "next_attempt_at": far9}
        A.save_state = lambda st: None
        A.log = lambda msg: logs9.append(str(msg))
        A._single_instance = lambda *a, **k: (True, None)
        # 网络体检也要打桩：WATCH_OFFLINE_EVERY 那轮会走到它，别真去联网。
        # 这里给"公网可达"，于是不会触发；W9 要验的是**退避**，不是触发。
        A.diagnose = lambda **kw: A.NetworkHealth(A.WIFI_CONNECTED, "太谷农大-cucc-19343-5G", "10.184.1.7", True, True, A.HEALTH_ONLINE, "公网可达")
        A.do_watch(interval=0.001, iterations=12)
    finally:
        for k, v in real9.items():
            setattr(A, {"ssid": "current_ssid", "ip": "local_ip",
                        "login": "ensure_login",
                        "load_state": "load_state", "save_state": "save_state",
                        "log": "log", "single": "_single_instance",
                        "diagnose": "diagnose"}[k], v)
    fires9 = [x for x in logs9 if "开始自动认证" in x]
    back9 = [x for x in logs9 if "退避" in x]
    case("W9", "失败退避：退避期内 IP 一直变也不提交（只记原因）",
         len(calls9) == 1 and not fires9 and len(back9) >= 1,
         "12 轮里认证调用 %d 次（期望 1 = 启动那次）；退避提示 %d 条；首条=%s"
         % (len(calls9), len(back9), (back9[0] if back9 else "（无）")[:70]),
         {"login_calls": len(calls9), "backoff_logs": len(back9)})

    # ---------------- W10 watch-stop：PID + 命令行双校验（方案 §8） ----------------
    rows10 = [
        ("正常守望命令行",
         '"E:/x/.venv/Scripts/pythonw.exe" -E "E:/x/autologin.py" --watch', True),
        ("带 --interval",
         '"pythonw.exe" "E:/x/autologin.py" --watch --interval=3', True),
        ("别人的 python（API 复用 PID 情形）",
         '"C:/Python313/python.exe" -c "import time;time.sleep(9)"', False),
        ("同目录 pythonw 起的别的脚本（非守望）",
         '"E:/x/.venv/Scripts/pythonw.exe" "E:/x/selftest.py"', False),
        ("watch-stop 自己",
         '"python.exe" "E:/x/autologin.py" --watch-stop', False),
        ("读不到命令行", None, False),
    ]
    bad10 = ["%s 期望 %s 实际 %s" % (n, want, A._pid_is_watcher(c))
             for n, c, want in rows10 if A._pid_is_watcher(c) != want]
    case("W10", "watch-stop 安全校验：只有命令行确实是 autologin.py --watch 才允许结束进程",
         not bad10, "6 种命令行全对" if not bad10 else "；".join(bad10),
         {"rows": [[n, c, w] for n, c, w in rows10]})

    # ---------------- W11 认证期间换网：基准不被吸收（方案 §31） ----------------
    # 旧实现认证结束后无条件 `last_ip = local_ip()`：认证期间换的网会被"吃掉"，
    # 下一轮看不到 IP 变化 → 该重新判断的时候不判断。
    seq11 = [("太谷农大-cucc-19343-5G", "10.184.1.7"),   # 启动基准
             ("太谷农大-cucc-19343-5G", "10.184.9.9"),   # 触发认证
             ("太谷农大-cucc-19343-5G", "10.184.7.7"),   # 认证期间换了网
             ("太谷农大-cucc-19343-5G", "10.184.7.7"),   # 下一轮：应再次触发
             ("太谷农大-cucc-19343-5G", "10.184.7.7"),   # 本轮结束：这次一样 → 吸收
             ("太谷农大-cucc-19343-5G", "10.184.7.7")]
    step11 = [0]
    cur11 = {"ssid": None, "ip": None}

    def advance11():
        i = min(step11[0], len(seq11) - 1)
        step11[0] += 1
        cur11["ssid"], cur11["ip"] = seq11[i]
        return cur11["ip"]

    calls11, logs11 = [], []
    real11 = {"ssid": A.current_ssid, "ip": A.local_ip, "login": A.ensure_login,
              "load_state": A.load_state, "save_state": A.save_state,
              "log": A.log, "single": A._single_instance}
    try:
        A.current_ssid = lambda: cur11["ssid"]
        A.local_ip = advance11
        A.ensure_login = lambda *a, **k: (calls11.append(a), 0)[1]
        A.load_state = lambda: {"last_ok": old}
        A.save_state = lambda st: None
        A.log = lambda msg: logs11.append(str(msg))
        A._single_instance = lambda *a, **k: (True, None)
        A.do_watch(interval=0.001, iterations=6)
    finally:
        for k, v in real11.items():
            setattr(A, {"ssid": "current_ssid", "ip": "local_ip",
                        "login": "ensure_login",
                        "load_state": "load_state", "save_state": "save_state",
                        "log": "log", "single": "_single_instance"}[k], v)
    fires11 = [x for x in logs11 if "开始自动认证" in x]
    changed11 = [x for x in logs11 if "认证期间 IP 变了" in x]
    case("W11", "认证期间换网：基准不被吸收，下一轮立刻重新判断",
         len(calls11) == 3 and len(fires11) == 2 and len(changed11) >= 1,
         "认证调用 %d 次（期望 3 = 启动 + 触发 + 换网后重触发）；"
         "因 IP 变化触发 %d 次；检测到「认证期间换网」%d 次"
         % (len(calls11), len(fires11), len(changed11)),
         {"login_calls": len(calls11), "fires": len(fires11),
          "changed_during_auth": len(changed11)})

    # ---------------- W12 cmd_watch_stop 的退出码语义（批次 D / D6）----------------
    # 判别新旧：旧版"没有 watch.pid"和"pid 文件内容坏了"都返回**裸 1（=失败）**，
    # 但这两件事都不是失败（没人可停 / 残留清掉了）。现在：没事可做=RC_SKIPPED(4)、
    # 清掉残留=RC_OK(0)、命令行不符/杀不掉=RC_FAILED(3)。
    # 停止守望.bat / 卸载.bat 都不看返回码，所以改语义不会误判；界面与人工排查能看出来。
    # 只测前三个分支：真的 taskkill 会杀进程，不能在这里做。
    prev_pid_path, prev_alive = A.watch_pid_path, A._pid_alive
    rows12 = []
    try:
        A.watch_pid_path = lambda: _tmp_pid_path
        A._pid_alive = lambda pid: False          # 不真起 tasklist，离线且确定
        try:
            os.remove(_tmp_pid_path)
        except OSError:
            pass
        with contextlib.redirect_stdout(io.StringIO()):
            rows12.append(("没有 watch.pid（没人可停）", A.cmd_watch_stop(),
                           A.RC_SKIPPED))
        with open(_tmp_pid_path, "w", encoding="utf-8") as fh:
            fh.write("not-a-pid")
        with contextlib.redirect_stdout(io.StringIO()):
            rows12.append(("pid 文件内容坏了（清残留）", A.cmd_watch_stop(),
                           A.RC_SKIPPED))
        with open(_tmp_pid_path, "w", encoding="utf-8") as fh:
            fh.write("999999")
        with contextlib.redirect_stdout(io.StringIO()):
            rows12.append(("PID 已不在运行（清残留）", A.cmd_watch_stop(), A.RC_OK))
    finally:
        A.watch_pid_path, A._pid_alive = prev_pid_path, prev_alive
        try:
            os.remove(_tmp_pid_path)
        except OSError:
            pass
    bad12 = ["%s 期望 %s 实际 %s" % (n, w, g) for n, g, w in rows12 if g != w]
    case("W12", "cmd_watch_stop 退出码走常量：没事可做=RC_SKIPPED(4)、清掉残留=RC_OK(0)（D6）",
         not bad12 and len(rows12) == 3,
         "；".join("%s→rc=%s" % (n, g) for n, g, w in rows12) if not bad12
         else "；".join(bad12),
         {"rows": [[n, g, w] for n, g, w in rows12]})

    # ---------------- W13 do_watch 单实例已存在 → RC_SKIPPED（批次 D / D7）----------------
    # 判别新旧：旧版返回裸 0，看不出"这次什么都没干"；现在 4（任务计划程序里会显示
    # 0x4 —— 非 0 不代表守望出错，README 需要有这一行说明）。
    # 已有守望在跑时必须**提前返回**：不能写 watch.pid、不能先跑一轮 main([])。
    prev_single, prev_login13 = A._single_instance, A.ensure_login
    prev_log13 = A.log
    calls13, logs13 = [], []
    try:
        A._single_instance = lambda *a, **k: (False, None)
        A.ensure_login = lambda *a, **k: (calls13.append(a), 0)[1]
        # ⚠ 必须把 log 也打桩：这条路径真的会写日志，不打桩就落到生产
        #   autologin.log 上（本文件的约定是"不写生产文件"）。
        A.log = lambda msg: logs13.append(str(msg))
        rc13 = A.do_watch(interval=0.001, iterations=1)
    finally:
        A._single_instance, A.ensure_login = prev_single, prev_login13
        A.log = prev_log13
    case("W13", "D7：已有守望在跑时 do_watch 返回 RC_SKIPPED(4)、且不新跑一轮认证",
         rc13 == A.RC_SKIPPED and not calls13 and len(logs13) == 1,
         "rc=%s（旧版字面量 0）；认证调用 %d 次（期望 0）；留痕 %d 条（期望 1）"
         % (rc13, len(calls13), len(logs13)),
         {"rc": rc13, "log": logs13[:1]})

    # ---------------- W14 守望启动的第二道护栏（watch.pid + 命令行，防互斥体退化双开）----------------
    # 判别新旧：旧版只靠命名互斥体，而 `_single_instance()` 拿不到互斥体时**不拦着**
    # （"宁可真跑"）→ 互斥体一退化就有两个守望各盯各的 5 秒、都写 state.json，
    # 而 --watch-stop 按 watch.pid 只能停一个。新版启动即查 watch.pid + 命令行。
    # 这里把互斥体桩成"退化但放行"（True, None），只有第二道护栏能拦住它。
    guard_pid = os.path.join(os.environ.get("TEMP", "."), "watch_unit_guard.pid")
    WATCH_CMD = '"E:/x/.venv/Scripts/pythonw.exe" -E "E:/x/autologin.py" --watch'
    g14 = {"path": A.watch_pid_path, "alive": A._pid_alive,
           "cmdline": A._process_cmdline, "single": A._single_instance,
           "login": A.ensure_login, "ssid": A.current_ssid, "ip": A.local_ip,
           "load_state": A.load_state, "save_state": A.save_state, "log": A.log,
           # 2026-10-01：以前这里 stub 的是 check_online，但**从不还原** ——
           # 于是那个桩一路泄漏到后面的用例（靠后面各自再 stub 才没出事）。
           # 守望现在探的是 diagnose，这里一并换掉并**正确还原**。
           "diagnose": A.diagnose}
    calls14, logs14, probes14 = [], [], []

    def _ssid14():
        probes14.append("current_ssid")
        return "太谷农大-cucc-19343-5G"

    def _ip14():
        probes14.append("local_ip")
        return "10.184.1.7"

    try:
        with open(guard_pid, "w", encoding="utf-8") as fh:
            fh.write("424242")                    # 老守望的 PID（桩）
        A.watch_pid_path = lambda: guard_pid
        A._pid_alive = lambda pid: True
        A._process_cmdline = lambda pid: WATCH_CMD
        A._single_instance = lambda *a, **k: (True, None)      # 互斥体"退化"：不拦
        A.ensure_login = lambda *a, **k: (calls14.append(a), 0)[1]
        A.current_ssid = _ssid14
        A.local_ip = _ip14
        A.diagnose = lambda **kw: (probes14.append("diagnose"), A.NetworkHealth(A.WIFI_CONNECTED, "太谷农大-cucc-19343-5G", "10.184.1.7", True, True, A.HEALTH_ONLINE, "公网可达"))[1]
        A.load_state = lambda: {"last_ok": old}
        A.save_state = lambda st: None
        A.log = lambda msg: logs14.append(str(msg))
        rc14 = A.do_watch(interval=0.001, iterations=2)
        left14 = None
        try:
            with open(guard_pid, encoding="utf-8") as fh:
                left14 = fh.read().strip()
        except OSError:
            left14 = None
    finally:
        A.watch_pid_path, A._pid_alive = g14["path"], g14["alive"]
        A._process_cmdline, A._single_instance = g14["cmdline"], g14["single"]
        A.ensure_login, A.current_ssid, A.local_ip = g14["login"], g14["ssid"], g14["ip"]
        A.load_state, A.save_state, A.log = g14["load_state"], g14["save_state"], g14["log"]
        A.diagnose = g14["diagnose"]
        try:
            os.remove(guard_pid)
        except OSError:
            pass
    case("W14", "第二道护栏：watch.pid 指向存活且命令行相符的守望 → RC_SKIPPED、0 探测、不覆盖 pid 文件",
         rc14 == A.RC_SKIPPED and not calls14 and not probes14
         and any("424242" in x for x in logs14) and left14 == "424242",
         "rc=%s（期望 4）；main 调用 %d 次、探测 %d 次（都期望 0）；日志含对方 PID=%s；"
         "pid 文件未被覆盖=%s"
         % (rc14, len(calls14), len(probes14),
            any("424242" in x for x in logs14), left14 == "424242"),
         {"rc": rc14, "log": logs14[:1], "pid_file_left": left14})

    # ---------------- W15 过期 watch.pid / PID 复用 → 正常启动并接管 pid 文件 ----------------
    rows15 = []
    g15 = {"alive": A._pid_alive, "cmdline": A._process_cmdline,
           "single": A._single_instance, "login": A.ensure_login, "ssid": A.current_ssid,
           "ip": A.local_ip, "load_state": A.load_state, "save_state": A.save_state,
           "log": A.log, "co": A.check_online}
    try:
        A.watch_pid_path = lambda: guard_pid
        A._single_instance = lambda *a, **k: (True, None)
        A.current_ssid = lambda: "太谷农大-cucc-19343-5G"
        A.local_ip = lambda: "10.184.1.7"
        A.check_online = lambda *a, **k: (True, None)
        A.load_state = lambda: {"last_ok": old}
        A.save_state = lambda st: None
        A.log = lambda msg: None
        for label, alive15, cmd15 in (
                ("PID 已死（残留）", False, WATCH_CMD),
                ("PID 复用（命令行不是守望）", True, '"python.exe" "E:/x/selftest.py' + '"')):
            with open(guard_pid, "w", encoding="utf-8") as fh:
                fh.write("424242")
            A._pid_alive = (lambda pid, _a=alive15: _a)   # 注意：要吃掉 pid 形参
            A._process_cmdline = (lambda _p, _c=cmd15: _c)
            snap15 = []
            A.ensure_login = (lambda *a, _s=snap15: (
                _s.append(open(guard_pid, encoding="utf-8").read().strip()), 0)[1])
            rc15 = A.do_watch(interval=0.001, iterations=2)
            rows15.append((label, rc15, snap15, os.path.exists(guard_pid)))
    finally:
        A._pid_alive, A._process_cmdline = g15["alive"], g15["cmdline"]
        A._single_instance, A.ensure_login = g15["single"], g15["login"]
        A.current_ssid, A.local_ip = g15["ssid"], g15["ip"]
        A.load_state, A.save_state, A.log = g15["load_state"], g15["save_state"], g15["log"]
        A.check_online = g15["co"]
        try:
            os.remove(guard_pid)
        except OSError:
            pass
    bad15 = ["%s 期望 rc=RC_OK(0) 且 pid=自己，实际 rc=%s pid=%s" % (n, rc, s)
             for n, rc, s, _e in rows15 if rc != A.RC_OK or s != [str(os.getpid())]]
    case("W15", "过期 watch.pid / PID 复用 → 照常启动，并把 watch.pid 接管成自己的 PID",
         not bad15 and len(rows15) == 2 and not any(e for _n, _r, _s, e in rows15),
         "；".join("%s：rc=%s 写入 pid=%s" % (n, rc, (s or ["-"])[0])
                   for n, rc, s, _e in rows15) if not bad15 else "；".join(bad15),
         {"rows": [[n, rc, s] for n, rc, s, _e in rows15]})

    # ---------------- W17 watch.pid 内容读不出 PID：按文件年龄区分"正在抢"与"残留" ----------------
    # W15 的反面。内容**读不出正数 PID**（空文件 / 不是数字）时不能立刻接管 ——
    # 那可能是另一个守望刚 `O_CREAT|O_EXCL` 建了文件、还没来得及写内容（这就是
    # `WATCH_PID_STALE_GRACE` 存在的唯一理由）。只有文件已放旧才当残留接管。
    rows17 = []
    g17 = {"path": A.watch_pid_path, "alive": A._pid_alive,
           "cmdline": A._process_cmdline, "single": A._single_instance,
           "login": A.ensure_login, "ssid": A.current_ssid, "ip": A.local_ip,
           "load_state": A.load_state, "save_state": A.save_state, "log": A.log,
           "co": A.check_online}
    try:
        A.watch_pid_path = lambda: guard_pid
        A._single_instance = lambda *a, **k: (True, None)   # 互斥体退化，只剩第二道闸门
        A._pid_alive = lambda pid: False
        A._process_cmdline = lambda pid: WATCH_CMD
        A.current_ssid = lambda: "太谷农大-cucc-19343-5G"
        A.local_ip = lambda: "10.184.1.7"
        A.check_online = lambda *a, **k: (True, None)
        A.load_state = lambda: {"last_ok": old}
        A.save_state = lambda st: None
        A.log = lambda msg: None
        for label, content, age, want_rc in (
                ("空文件 + 很新（别人刚创建）", "", 0, A.RC_SKIPPED),
                ("内容不是数字 + 很新", "abc", 0, A.RC_SKIPPED),
                ("空文件 + 已放旧（崩溃残留）", "", A.WATCH_PID_STALE_GRACE + 30, A.RC_OK)):
            with open(guard_pid, "w", encoding="utf-8") as fh:
                fh.write(content)
            ts = time.time() - age
            os.utime(guard_pid, (ts, ts))         # 用 mtime 摆出"新 / 旧"两种现场
            snap17 = []
            A.ensure_login = (lambda *a, _s=snap17: (
                _s.append(open(guard_pid, encoding="utf-8").read().strip()), 0)[1])
            rc17 = A.do_watch(interval=0.001, iterations=2)
            try:
                left17 = open(guard_pid, encoding="utf-8").read().strip()
            except OSError:
                left17 = None                     # 接管并正常退出 → 自己清掉了
            rows17.append((label, rc17, snap17, left17, want_rc))
    finally:
        A.watch_pid_path = g17["path"]
        A._pid_alive, A._process_cmdline = g17["alive"], g17["cmdline"]
        A._single_instance, A.ensure_login = g17["single"], g17["login"]
        A.current_ssid, A.local_ip = g17["ssid"], g17["ip"]
        A.load_state, A.save_state, A.log = (g17["load_state"], g17["save_state"],
                                            g17["log"])
        A.check_online = g17["co"]
        try:
            os.remove(guard_pid)
        except OSError:
            pass
    bad17 = []
    for label, rc, snap, left, want_rc in rows17:
        if rc != want_rc:
            bad17.append("%s 期望 rc=%s 实际 rc=%s" % (label, want_rc, rc))
        elif want_rc == A.RC_SKIPPED and (snap or left is None):
            bad17.append("%s 让路时不该调 main、也不该动 pid 文件（留=%r）" % (label, left))
        elif want_rc == A.RC_OK and snap != [str(os.getpid())]:
            bad17.append("%s 接管失败：写入 pid=%s" % (label, snap or ["-"]))
    case("W17", "watch.pid 内容读不出 PID：新文件让路、放旧的残留才接管（防双开）",
         not bad17 and len(rows17) == 3,
         "；".join("%s：rc=%s 接管=%s 残留=%r" % (n, rc, bool(s), l)
                   for n, rc, s, l, _w in rows17) if not bad17 else "；".join(bad17),
         {"rows": [[n, rc, s, l] for n, rc, s, l, _w in rows17]})

    # ---------------- W18 认证期间守望继续巡检（方案 §30，非阻塞）----------------
    # 判别新旧：旧版 `rc = main([])` **同步**跑 —— 一次认证最坏几十秒，这段里守望
    # 完全不巡检，而"换 AP / 漫游"恰恰爱发生在这时候（方案 §1 第 9 条）。
    # 这里把第二次 main（触发那次）卡住，验证：
    #   ① 卡住期间主循环**轮数照涨**（没停摆）；
    #   ② 卡住期间换网，认证结束后仍按 §31 判出「认证期间 IP 变了」。
    release18 = threading.Event()
    entered18 = threading.Event()
    logs18, main_calls18 = [], []
    polls18 = [0]
    cur18 = {"ssid": "太谷农大-cucc-19343-5G", "ip": "10.184.1.7"}
    lock18 = threading.Lock()
    driver18 = []

    def slow_main18(*a):
        main_calls18.append(a)
        if len(main_calls18) >= 2:        # 第 1 次（启动常规）秒回；卡住第 2 次（触发）
            entered18.set()
            release18.wait(5.0)
        return 0

    def ip18():
        with lock18:
            if driver18 and threading.current_thread() is driver18[0]:
                polls18[0] += 1           # 只数**主循环**的巡检，不数 worker 收尾那一次
        return cur18["ip"]

    g18 = {"single": A._single_instance, "login": A.ensure_login, "ssid": A.current_ssid,
           "ip": A.local_ip, "load_state": A.load_state, "save_state": A.save_state,
           "log": A.log, "co": A.check_online, "wt": A._login_worker_thread,
           "alive": A._pid_alive, "cmd": A._process_cmdline}
    started18, polls_during18, changed18, alive18 = False, 0, [], True
    try:
        A._login_worker_thread = _real_worker_thread   # 换回**真线程**（不是 g18 里那份同步桩）
        A._single_instance = lambda *a, **k: (True, None)
        A._pid_alive = lambda pid: False
        A._process_cmdline = lambda pid: "n/a"
        A.ensure_login = slow_main18
        A.current_ssid = lambda: cur18["ssid"]
        A.local_ip = ip18
        A.load_state = lambda: {"last_ok": old}
        A.save_state = lambda st: None
        A.log = lambda msg: logs18.append(str(msg))
        A.check_online = lambda *a, **k: (True, None)

        def drive18():
            driver18.append(threading.current_thread())
            A.do_watch(interval=0.05, iterations=60)

        th18 = threading.Thread(target=drive18, name="watch-driver")
        th18.start()
        time.sleep(0.3)                  # 先让基准建立起来（10.184.1.7）
        cur18["ip"] = "10.184.9.9"       # 换 IP → 触发认证
        started18 = entered18.wait(8.0)  # 等认证真的进去、并被卡住
        p0 = polls18[0]
        cur18["ip"] = "10.184.7.7"       # 认证期间换网
        time.sleep(0.6)
        polls_during18 = polls18[0] - p0
        release18.set()
        th18.join(15)
        alive18 = th18.is_alive()
        changed18 = [x for x in logs18 if "认证期间 IP 变了" in x]
    finally:
        release18.set()
        A._single_instance, A.ensure_login = g18["single"], g18["login"]
        A.current_ssid, A.local_ip = g18["ssid"], g18["ip"]
        A.load_state, A.save_state = g18["load_state"], g18["save_state"]
        A.log, A.check_online = g18["log"], g18["co"]
        A._pid_alive, A._process_cmdline = g18["alive"], g18["cmd"]
        A._login_worker_thread = g18["wt"]             # 交还给本文件统一的"同步"缝
    case("W18", "认证期间守望继续巡检（方案 §30）：认证卡住时轮数照涨，且仍判出「认证期间换网」",
         bool(started18) and (not alive18) and polls_during18 >= 3
         and len(changed18) >= 1 and len(main_calls18) >= 2,
         "认证已进入=%s；卡住 0.6 s 内主循环巡检 %d 次（应 ≥3）；"
         "「认证期间 IP 变了」%d 次（应 ≥1）；main 调用 %d 次；驱动线程已退出=%s"
         % (started18, polls_during18, len(changed18), len(main_calls18), not alive18),
         {"polls_while_blocked": polls_during18, "changed_during_auth": len(changed18),
          "main_calls": len(main_calls18)})

    # ---------------- W19 残留 pid 文件的可观测性与清理（Phase 0 的 0.4）----------------
    # 背景（实测 2026-10-02）：PID 会被系统回收给别的程序。实测本机 watch.pid 记 3896，
    # 那个 PID 活着**但已经不是守望**，于是状态页长期显示一个不属于本项目的进程号，
    # 而那个文件**永远没人清**（`--watch-stop` 原先只打印"不结束"就返回 RC_FAILED）。
    # 这组钉死三件事：
    #   ① stale_file 只做**标记**、绝不在读操作里删文件；
    #   ② 浅探测（不核对命令行）也**不谎报"运行中"**；
    #   ③ --watch-stop 遇残留时**清文件并返回 RC_OK**（但绝不结束那个进程）。
    # ⚠ W14/W15/W17 把 watch_pid_path 改到了各自的临时文件上，本组要指回来 ——
    #   否则 watch_status 会去读别人的（不存在的）路径，桩全都不生效。
    _saved19 = {"watch_status": A.watch_status, "_pid_alive": A._pid_alive,
                "_process_cmdline": A._process_cmdline,
                "_pid_is_watcher": A._pid_is_watcher,
                "watch_pid_path": A.watch_pid_path}
    A.watch_pid_path = lambda: _tmp_pid_path
    try:
        def _mk19(content):
            with open(_tmp_pid_path, "w", encoding="utf-8") as fh:
                fh.write(str(content))

        _mk19(4242)
        A._pid_alive = lambda pid: pid == 4242
        A._process_cmdline = lambda pid: r"C://Python//python.exe other_project.py"
        A._pid_is_watcher = lambda cmd: False
        _d = A.watch_status(verify_cmdline=True)
        case("W19.1", "深探测：PID 活着但不是守望 → running=False 且 stale_file=True",
             _d["running"] is False and _d["stale_file"] is True,
             "running=%s stale_file=%s text=%s"
             % (_d["running"], _d["stale_file"], _d["text"]))
        _s = A.watch_status(verify_cmdline=False)
        case("W19.2", "浅探测：不谎报「运行中」——如实说无法确认 + stale_file=True",
             "运行中" not in _s["text"] and _s["stale_file"] is True,
             "text=%s stale_file=%s" % (_s["text"], _s["stale_file"]))
        case("W19.3", "watch_status **不删** watch.pid（读操作不许变成写操作）",
             os.path.isfile(_tmp_pid_path),
             "文件仍在=%s（清理只发生在 do_watch 抢占与 --watch-stop 两个写路径）"
             % os.path.isfile(_tmp_pid_path))

        A._pid_alive = lambda pid: False
        _d2 = A.watch_status(verify_cmdline=True)
        case("W19.4", "PID 已死 → stale_file=True（两种残留形态都覆盖）",
             _d2["running"] is False and _d2["stale_file"] is True,
             "running=%s stale_file=%s" % (_d2["running"], _d2["stale_file"]))

        _mk19(4242)
        A._pid_alive = lambda pid: pid == 4242
        A._process_cmdline = lambda pid: r"...\pythonw.exe ...\src\autologin.py --watch"
        A._pid_is_watcher = lambda cmd: True
        _d3 = A.watch_status(verify_cmdline=True)
        case("W19.5", "真在跑 → stale_file=False（不能误报残留）",
             _d3["running"] is True and _d3["stale_file"] is False,
             "running=%s stale_file=%s" % (_d3["running"], _d3["stale_file"]))

        A._pid_alive = lambda pid: pid == 4242
        A._process_cmdline = lambda pid: r"C://Python//python.exe other_project.py"
        A._pid_is_watcher = lambda cmd: False
        _killed19 = []
        import subprocess as _sp19
        _sp_run19 = _sp19.run
        _sp19.run = (lambda *a, **k: _killed19.append(a)
                     or type("R", (), {"returncode": 0, "stdout": "",
                                       "stderr": ""})())
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                _rc19 = A.main(["--watch-stop"])
        finally:
            _sp19.run = _sp_run19
        case("W19.6", "--watch-stop 遇残留：删除 watch.pid 并返回 RC_OK",
             _rc19 == 0 and not os.path.isfile(_tmp_pid_path),
             "rc=%s（改前是 3=RC_FAILED）文件仍在=%s"
             % (_rc19, os.path.isfile(_tmp_pid_path)))
        case("W19.7", "--watch-stop 遇残留：**不结束**那个进程（防误杀）",
             not _killed19, "taskkill 调用次数=%d" % len(_killed19))

        # W19.8/W19.9：命令行**是**本项目的守望 → 走"真去停它"的分支。
        # ⚠ 这条分支以前是**零覆盖**的：W19.6/W19.7 只覆盖"不杀"那半边（测试里不敢
        #   真杀进程）。后果是 `cli/main.py` 里 `_CREATE_NO_WINDOW` **只用了没 import**
        #   这个 bug 一直活着 —— 表现是 `--watch-stop` / `停止守望.bat` 必然打印
        #   "停止失败：name '_CREATE_NO_WINDOW' is not defined"、**守望根本停不掉**
        #   （2026-10-03 实测踩到）。这两条把它钉住。
        _mk19(4242)
        _alive19 = {"v": True}
        A._pid_alive = lambda pid: _alive19["v"]
        A._process_cmdline = lambda pid: r"...\pythonw.exe ...\src\autologin.py --watch"
        A._pid_is_watcher = lambda cmd: True
        _kill19 = []

        def _fake_run19(*a, **k):
            _kill19.append((a, k))
            _alive19["v"] = False        # 让后面的"确认真的退了"循环立刻结束
            return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()

        _sp_run19b = _sp19.run
        _sp19.run = _fake_run19
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                _rc19b = A.main(["--watch-stop"])
        finally:
            _sp19.run = _sp_run19b
        case("W19.8", "--watch-stop 遇到真守望：确实调 taskkill 去停（且 rc=0）",
             _rc19b == 0 and bool(_kill19) and "taskkill" in str(_kill19[0][0]),
             "rc=%s（若是 3=RC_FAILED，多半是构造命令时抛了异常）· taskkill 调用 %d 次 %s"
             % (_rc19b, len(_kill19), (_kill19[0][0] if _kill19 else "")))
        case("W19.9", "taskkill 带 creationflags（否则会闪一下黑窗）",
             bool(_kill19) and _kill19[0][1].get("creationflags"),
             "creationflags=%s"
             % (_kill19[0][1].get("creationflags") if _kill19 else None))
    finally:
        for _k, _v in _saved19.items():
            setattr(A, _k, _v)

    # ---------------- W20 心跳余量（2026-10-03 修的真实 bug）----------------
    # 背景（实测）：心跳原来是**按轮数**写的（`n % WATCH_HEALTH_EVERY(6) == 0`），
    # 而每轮实际耗时 = sleep(5) + 巡检（netsh ~0.13~0.28 s）≈ 5.2 秒 ⇒ 心跳间隔
    # **31 秒**；而卡死阈值是 `max(3×interval, 30)` = **30 秒**
    # ⇒ 余量为负：每 31 秒里有约 1 秒窗口会**误报"守望卡死"**（进程其实活着），
    # 平时状态页上的心跳时间戳也总显得"二十多秒前"（实测峰值 29.6 s、中位 12.1 s）。
    #
    # ⚠ 阈值这里**从生产行为实测**（二分探测 `watch_status` 的 stale 边界），
    #   不在测试里重算 `max(6×interval, 60)` —— 重算等于复刻被测逻辑，
    #   生产改了公式它照样绿（我第一版就是那么写的，自查时改掉的）。
    import service.watch as _W
    _real_load_state_W = _W.load_state

    def _stale_at(age):
        """把心跳假装成 `age` 秒前，问生产代码它算不算 stale。"""
        _W.load_state = lambda: {"watch": {"last_tick": int(time.time()) - age,
                                           "interval": 5, "phase": "ONLINE"}}
        # verify_cmdline=False：否则会查进程命令行而 **spawn tasklist**，
        # 把下面 W16 的"整轮零 spawn"弄红。
        return bool(_W.watch_status(verify_cmdline=False)["stale"])

    try:
        _lo, _hi = 0, 600                 # 二分出"最小的会报 stale 的心跳年龄"
        while _lo < _hi:
            _mid = (_lo + _hi) // 2
            if _stale_at(_mid):
                _hi = _mid
            else:
                _lo = _mid + 1
        _boundary = _lo

        _hb_worst = A.WATCH_HEARTBEAT_INTERVAL + A.WATCH_INTERVAL   # 墙钟口径：最多多等一轮
        case("W20.1", "实测卡死阈值 ≥ 心跳最坏间隔的 2 倍"
             "（否则\"心跳还没跳下一拍、就先被判卡死\"）",
             _boundary >= 2 * _hb_worst,
             "实测阈值边界 %d s · 心跳最坏 %d s（= 间隔 %d + 一轮 %d）· 余量 %d s"
             % (_boundary, _hb_worst, A.WATCH_HEARTBEAT_INTERVAL, A.WATCH_INTERVAL,
                _boundary - _hb_worst),
             {"boundary_s": _boundary, "hb_worst_s": _hb_worst})

        # 边界两侧各钉一颗：45 秒不算卡死（旧阈值 30 s 会误报）、70 秒才算
        for _age, _want, _cid in ((45, False, "W20.2"), (70, True, "W20.3")):
            _got = _stale_at(_age)
            case(_cid, "心跳停在 %d 秒前 → stale 应为 %s（旧口径 30 s 会在 45 s 误报）"
                 % (_age, _want), _got is _want,
                 "stale=%s（实测阈值边界 %d s）" % (_got, _boundary),
                 {"age_s": _age, "stale": _got, "boundary_s": _boundary})
    finally:
        _W.load_state = _real_load_state_W

    # ---------------- W21 审计 F1：worker 在轮内结束 → 结果不能被 start() 抹掉 ----
    # 精确复现 `docs/history/optimization-audit-2026-10-03.md` §8 的 F1 时序：
    #   轮首 `take()` 返回 None（此刻 worker 还在跑）
    #     → 这一轮里它结束了（SSID 刷新 / 五项体检那段可达数秒）
    #   走到触发判定时 `worker.running` 已是 False，而 `done` 还没被取走
    #     → 若直接 `start()`，`_LoginWorker.start()` 会把结果**清空** ⇒ 结果静默丢失
    #
    # ⚠ 翻转点用「本轮 IP 变成哨兵」定位，**不能用 take() 的序号** ——
    #   有修复时每轮多收一次结果，序号会整体错位，两种跑法的序号根本不同。
    _S21 = "10.0.0.9"
    _ipbox21 = {"cur": None, "n": 0}
    _ipseq21 = ["10.0.0.1", "10.0.0.2", "10.0.0.2", _S21, _S21, _S21]

    def _local_ip21():
        _ipbox21["cur"] = _ipseq21[min(_ipbox21["n"], len(_ipseq21) - 1)]
        _ipbox21["n"] += 1
        return _ipbox21["cur"]

    class _MidRoundWorker(object):
        """在"IP 变成哨兵"的那一轮**轮首 drain 之后**把自己置成已结束。"""

        def __init__(self):
            self.takes = self.started = 0
            self.reason = ""
            self.started_at = time.time()
            # F7：真 worker 有这两个单调钟字段，假 worker 必须镜像 ——
            # 缺了会让 _drain_worker 抛 AttributeError，而它被 run_watch_loop
            # 的 except Exception 吞掉 ⇒ 用例只表现成「没找到日志」，极难定位。
            self.started_mono = time.monotonic()
            self.finished_mono = 0.0
            self.running = True
            self.done = False
            self.rc = None
            self.ip_at_trigger = None
            self.ip_after = None

        def take(self):
            """按脚本回答时序。

            ⚠ 语义要跟真 `_LoginWorker` 一致：**谁先来取谁拿到那个结果** ——
            设下"已完成"之后，下一次 `take()`（无论是起新 worker 前的兜底收、
            还是下一轮开头）都必须把结果返回去。
            """
            self.takes += 1
            if self.takes == 1:
                # 启动那次认证：进循环之前就结束了 → 轮首相收，基准建立
                self.running, self.done = False, False
                return (0, None, "10.0.0.1", self.started_at, 0.0)
            if _ipbox21["cur"] == _S21 and not self.done:
                # 轮首 drain 时还在跑（返回 None），**就在这一轮里**结束
                self.running, self.done = False, True
                self.rc = 3
                self.ip_at_trigger, self.ip_after = _S21, _S21
                return None
            if self.done:                  # 挂起的结果：下一次取必须给出去
                self.done = False
                return (self.rc, self.ip_at_trigger, self.ip_after, self.started_at, 0.0)
            return None

        def start(self, reason, ip_at_trigger=None):
            # 与真 `_LoginWorker.start()` 同款：把上一次结果**清空**
            self.started += 1
            self.reason = reason
            self.ip_at_trigger = ip_at_trigger
            self.started_at = time.time()
            self.started_mono = time.monotonic()
            self.finished_mono = 0.0      # F7：与真 worker 同款清零
            self.running, self.done, self.rc, self.ip_after = True, False, None, None

        def join(self, timeout=None):
            pass

    w21, logs21 = _MidRoundWorker(), []
    real21 = {"cls": A._LoginWorker, "current_ssid": A.current_ssid,
              "local_ip": A.local_ip, "load_state": A.load_state,
              "save_state": A.save_state, "log": A.log,
              "single": A._single_instance, "ensure_login": A.ensure_login,
              "diagnose": A.diagnose}
    try:
        A._LoginWorker = lambda: w21
        A.current_ssid = lambda: "太谷农大-cucc-19343-2.4G"
        A.local_ip = _local_ip21
        A.load_state = lambda: {"last_ok": old}   # 假装上次成功在 10 分钟前
        A.save_state = lambda st: None
        A.log = lambda msg: logs21.append(str(msg))
        A._single_instance = lambda *a, **k: (True, None)
        A.ensure_login = lambda *a, **k: 3
        # 体检桩：公网可达 → 不触发、不发任何包（否则会真联网）
        A.diagnose = lambda **kw: A.NetworkHealth(
            A.WIFI_CONNECTED, "太谷农大-cucc-19343-2.4G", "10.0.0.2", True, True,
            A.HEALTH_ONLINE, "公网可达")
        A.do_watch(interval=0.01, iterations=len(_ipseq21))
    finally:
        for k, v in real21.items():
            if k == "cls":
                A._LoginWorker = v
            else:
                setattr(A, k, v)
    _drained21 = [x for x in logs21 if "认证结束" in x and "返回码 3" in x]
    _fires21 = [x for x in logs21 if "开始自动认证" in x]
    case("W21.1", "审计 F1：worker 在轮内结束时结果必须被收走"
         "（不能被 start() 静默清空）",
         len(_drained21) >= 1,
         "轮内那次完成的 rc=3 出现 %d 次（期望 ≥1）；全部『认证结束』=%s"
         % (len(_drained21), [x.split("] ", 1)[-1] for x in logs21
                               if "认证结束" in x]),
         {"drained_midround": len(_drained21)})
    case("W21.2", "审计 F1：收走结果后 IP 基准推进 → **不重复触发**"
         "（基准不推进的话下一轮仍判『IP 变了』）",
         w21.started == 3,
         "worker.start 调用 %d 次（期望 3 = 启动 1 + 真 IP 变化 1 + 竞态轮 1；"
         "**5** 说明结果被抹掉、基准停在旧 IP，后两轮在重复触发）；fire 日志 %d 条"
         % (w21.started, len(_fires21)),
         {"worker_starts": w21.started, "fires": len(_fires21)})

    # ---------------- W22 认证耗时：单调钟测真实耗时（2026-10-03 F7）----------------
    # 改之前那条日志是假的：`_drain_worker` 用 `int(time.time() - started_at)`，
    # 而取结果的时机是**每 5 秒轮询的顶部** ⇒ 数值被量化到 5 秒的倍数
    # （实证：全项目历史 13 条「用时」只有 5 和 20 两个值）。
    _real_login22 = A.ensure_login
    try:
        A.ensure_login = lambda *a, **k: (time.sleep(0.15), 0)[1]
        w22 = A._LoginWorker()
        w22.start("耗时测试")
        time.sleep(0.02)
        r22 = w22.take()
    finally:
        A.ensure_login = _real_login22
    _ok22 = isinstance(r22, tuple) and len(r22) == 5
    case("W22.1", "真跑 worker：take() 是 5 元组、第 5 项是**真实耗时**（~0.15 s），"
         "第 4 项仍是 Unix 墙钟（last_trigger 契约）",
         _ok22 and 0.05 <= r22[4] <= 5.0 and abs(r22[3] - time.time()) < 5,
         "元组长度=%s；spent=%.4f 秒；t0 距今 %.1f 秒"
         % (len(r22) if _ok22 else "非元组/长度错",
            r22[4] if _ok22 else -1.0,
            (time.time() - r22[3]) if _ok22 else -1.0),
         {"len": len(r22) if _ok22 else 0, "spent": r22[4] if _ok22 else None})

    _sp22 = []
    _none_before_done = None
    try:
        A.ensure_login = lambda *a, **k: (time.sleep(0.05), 0)[1]
        w22b = A._LoginWorker()
        for _i in range(2):
            w22b.start("第 %d 次" % (_i + 1))
            _none_before_done = w22b.take()      # 同步 worker 已跑完 ⇒ 这里拿到结果
            w22b.start("第 %d 次（重开）" % (_i + 1))
            _g22 = w22b.take()
            _sp22.append(_g22[4] if _g22 else None)
    finally:
        A.ensure_login = _real_login22
    # ⚠ 这条**不再**断言"清零"那行：同步 worker 每次都在 take() 之前跑完 `_run`
    # 的 finally，所以删掉清零根本观察不到（变异验证时删它不会转红 —— 已知）。
    # 这里测的是**可观测且更重要**的不变量：任何一次 start() 之后拿到的 spent
    # 都必须是**非负有限数**（绝不会把上一轮的终点读成新结果）。
    _all_ok = all(x is not None and 0.0 <= x < 10.0 for x in _sp22)
    case("W22.2", "任何一次 start() 之后拿到的 spent 都是**非负有限数**"
         "（绝不会把上一轮的终点读成本轮结果 ⇒ 负值/None 都算失败）",
         _all_ok and _sp22[0] is not None,
         "两次耗时=%s" % (_sp22,),
         {"spents": _sp22})

    _fmt22 = [(0, "耗时未知"), (-1, "耗时未知"), (None, "耗时未知")]
    _bad22 = [(v, A._fmt_elapsed(v), w) for v, w in _fmt22 if A._fmt_elapsed(v) != w]
    _t22 = A._fmt_elapsed(4.2)
    case("W22.3", "_fmt_elapsed：0/负数/None → 「耗时未知」（不伪装成 0 秒）；"
         "4.2 秒 → 「4.2 秒（4200 毫秒）」",
         not _bad22 and "4.2 秒" in _t22 and "4200 毫秒" in _t22,
         "异常项=%s；4.2 秒 → %r" % (_bad22 or "无", _t22),
         {"unknown": [A._fmt_elapsed(v) for v, _w in _fmt22], "4.2": _t22})

    class _W22Worker(object):
        running = False
        done = True
        reason = "耗时测试"

        def take(self):
            self.done = False
            return (0, "10.0.0.1", "10.0.0.2", time.time(), 4.2)

    _logs22 = []
    _real_log22, _real_upd22 = A.log, A.update_state
    try:
        A.log = lambda m: _logs22.append(str(m))
        A.update_state = lambda f: None
        A._drain_worker(_W22Worker(), "10.0.0.2", {"last_result": "login-ok"},
                        "10.0.0.1", "OFFLINE")
    finally:
        A.log, A.update_state = _real_log22, _real_upd22
    _end22 = [x for x in _logs22 if "认证结束" in x]
    case("W22.4", "_drain_worker 的日志用**真实耗时**（4.2 秒 → 4200 毫秒），"
         "不再是 5 秒轮询量化出来的整数",
         bool(_end22) and "4.2 秒（4200 毫秒）" in _end22[0],
         "日志=%r" % ([x.split("] ", 1)[-1] for x in _end22][:1],),
         {"log": _end22[:1]})

    # ---- W22.5 静态顺序守卫：finished_mono 必须写在 done = True 之前 ----
    import ast as _ast22
    import io as _io22
    import os as _os22
    # 本文件在 tests/harness/ 下 ⇒ 要剥三层才是仓库根
    _root22 = _os22.path.dirname(_os22.path.dirname(
        _os22.path.dirname(_os22.path.abspath(__file__))))
    _wm_path22 = _os22.path.join(_root22, "src", "application", "watch_manager.py")
    with open(_wm_path22, encoding="utf-8") as _fh22:
        _tree22 = _ast22.parse(_fh22.read())
    _run22 = None
    for _n22 in _ast22.walk(_tree22):
        if isinstance(_n22, _ast22.FunctionDef) and _n22.name == "_run":
            _run22 = _n22
    _fin22 = _done22 = None
    if _run22 is not None:
        for _n22 in _ast22.walk(_run22):
            if not isinstance(_n22, _ast22.Assign):
                continue
            for _t22 in _n22.targets:
                if (isinstance(_t22, _ast22.Attribute)
                        and isinstance(_t22.value, _ast22.Name)
                        and _t22.value.id == "self"):
                    if _t22.attr == "finished_mono":
                        _fin22 = _n22.lineno
                    elif _t22.attr == "done":
                        _done22 = _n22.lineno
    case("W22.5", "静态：`_run` 里 `finished_mono` 的赋值在 `done = True` **之前**"
         "（跨线程可见性靠 done 建立的 happens-before；写反了主循环会读到旧值）",
         bool(_fin22) and bool(_done22) and _fin22 < _done22,
         "finished_mono@L%s · done@L%s" % (_fin22, _done22),
         {"finished_mono_line": _fin22, "done_line": _done22})

    case("W16", "整轮守望单测零 spawn（不起真 --watch、不起 netsh/tasklist）——防测试侧泄漏",
         not _spawns,
         "子进程创建次数=%d%s" % (len(_spawns), ("；样本=%s" % _spawns[:3]) if _spawns else ""),
         {"spawns": _spawns})
    _sp.Popen, _sp.run = _sp_real["Popen"], _sp_real["run"]

    # ---------------- W16.2 沙箱隔离（本套件不许写生产）----------------
    # ⚠ 刻意**主动写一次**（finish 会落 state.json + SQLite）：有沙箱 ⇒ 写进沙箱、
    #   生产指纹不变；没有沙箱 ⇒ 直接写生产 ⇒ 指纹变 ⇒ 本用例红。
    #   只做"跑完没变"的被动比对是**恒真**的 —— 本套件今天压根没有写生产的用例。
    # ⚠ 判据用**内容探针**而不是文件指纹：守望每 15 秒会合法地写生产的
    #   state.json / campus.db（心跳）⇒ 指纹比对在守望运行时是**必然 flakiness**。
    #   探针标记只可能由本用例写入，所以它与守望无关。
    # 标记必须**每次运行唯一**：否则一次「变异测试故意去掉沙箱」的运行会把标记
    # 永久留在生产 state.json 里，之后每次跑都红 —— 变成永久性的假失败。
    _MARK = "W16.2-sandbox-probe-%d" % os.getpid()
    _err16 = ""
    try:
        A.finish(A.RESULT_SKIPPED, _MARK, extra={"reason": "sandbox-probe"})
        _in_sb = _MARK in json.dumps(A.load_state(), ensure_ascii=False, default=str)
        _in_prod = False
        try:
            with open(os.path.join(PROD, "data", "state.json"),
                      encoding="utf-8") as _fh:
                _in_prod = _MARK in _fh.read()
        except FileNotFoundError:
            # 生产还没有 state.json（刚 clone / 从没跑过）⇒ 标记当然不在里面。
            # 这不是失败：本用例要证明的是"写入落在沙箱"，不是"生产文件存在"。
            _in_prod = False
    except Exception as e:                                    # noqa: BLE001
        _in_sb = _in_prod = False
        _err16 = repr(e)
    _w16 = SB.watcher_info()
    _watcher_alive = bool(_w16 and _w16.get("alive"))
    _after16 = _prod_hashes()
    _dirty16 = [] if _watcher_alive else sorted(
        k for k in _prod_before if _prod_before[k] != _after16.get(k))
    case("W16.2", "本套件的写入**落在沙箱**：探针标记在沙箱 state 里有、生产里没有"
         "（F12 之前本文件没有沙箱隔离，调 finish()/save_state() 会直接改生产）"
         + ("；守望在跑（PID %s）⇒ 指纹本就会被它合法改动，故不比指纹" % _w16.get("pid")
            if _watcher_alive else "；守望没跑 ⇒ 生产文件指纹也必须不变"),
         _in_sb and not _in_prod and not _dirty16 and not _err16,
         "探针在沙箱=%s 在生产=%s 指纹被改=%s 守望在跑=%s %s"
         % (_in_sb, _in_prod, _dirty16 or "无", _watcher_alive, _err16),
         {"in_sandbox": _in_sb, "in_prod": _in_prod, "dirty": _dirty16})

    # 还原 watch_pid_path 并清掉临时文件（见 main() 开头的说明）
    A.watch_pid_path = _real_pid_path
    A._login_worker_thread = _real_worker_thread
    A.diagnose = _real_diagnose
    try:
        os.remove(_tmp_pid_path)
    except OSError:
        pass

    # ---------------- W23 重试策略冻结：cadence / 退避闸门 / WIFI_DOWN（2026-10-05） ----------------
    # 背景：retry-policy-audit-2026-10-05 实测钉死了「认证最终失败 → 下一次自动
    # do_login ≈ 48.5s（streak1/2）/ 108.5s（streak3）」的分层行为，决策 KEEP_CURRENT。
    # 本组把这些实测行为锁成回归测试（任务书 §A 的 I2/I4/I6），mutation 见各条注释。
    # 全部复用 W6 的压缩设施：interval=0.01 真时钟 + OFFLINE_EVERY/HEALTH_INTERVAL 压缩。

    # ---- W23.1（I2）：health 墙钟下限必须生效 —— 删掉下限逻辑本条必红 ----
    # 对照设计：同轮数下 HEALTH_INTERVAL=0 应该几乎每轮都体检；=0.5 时受下限压制。
    def _w23_health_runs(health_interval):
        cur = {"ssid": None, "ip": None}
        calls, logs = [], []
        real = {"current_ssid": A.current_ssid, "local_ip": A.local_ip,
                "ensure_login": A.ensure_login, "load_state": A.load_state,
                "save_state": A.save_state, "log": A.log,
                "single": A._single_instance, "diagnose": A.diagnose,
                "every": A.WATCH_OFFLINE_EVERY, "hint": A.WATCH_HEALTH_INTERVAL}
        try:
            A.current_ssid = lambda: "太谷农大-cucc-19343-5G"
            A.local_ip = lambda: "10.184.30.229"
            A.ensure_login = lambda *a, **k: (calls.append(a), 0)[1]
            A.load_state = lambda: {"last_ok": old}
            A.save_state = lambda st: None
            A.log = lambda msg: logs.append(str(msg))
            A._single_instance = lambda *a, **k: (True, None)
            A.diagnose = lambda **kw: A.NetworkHealth(
                A.WIFI_CONNECTED, cur["ssid"], cur["ip"], True, False,
                A.HEALTH_AUTH_LOST, "HTTPS 不可达")
            A.WATCH_OFFLINE_EVERY = 1
            A.WATCH_HEALTH_INTERVAL = health_interval
            A.do_watch(interval=0.01, iterations=60)
        finally:
            A.current_ssid = real["current_ssid"]
            A.local_ip = real["local_ip"]
            A.ensure_login = real["ensure_login"]
            A.load_state = real["load_state"]
            A.save_state = real["save_state"]
            A.log = real["log"]
            A._single_instance = real["single"]
            A.diagnose = real["diagnose"]
            A.WATCH_OFFLINE_EVERY = real["every"]
            A.WATCH_HEALTH_INTERVAL = real["hint"]
        diag_n = sum(1 for x in logs if "疑似认证失效" in x)
        return diag_n, len(calls)

    diag_capped, calls_capped = _w23_health_runs(0.5)     # 墙钟下限 0.5s 生效
    diag_free, calls_free = _w23_health_runs(0.0)         # 无下限：几乎每轮都体检
    case("W23.1", "重试策略冻结 I2：health 墙钟下限（WATCH_HEALTH_INTERVAL）真实生效 —— "
         "同轮数下带下限的体检次数必须远少于无下限（删掉 next_health_at 下限逻辑本条必红）",
         diag_capped <= 8 and diag_free >= 40 and calls_free >= 40,
         "下限 0.5s：体检 %d 次 / 认证 %d 次；无下限：体检 %d 次（60 轮，"
         "轮开销使墙钟 ≈3s ⇒ 3s/0.5s≈6 次符合下限预期）"
         % (diag_capped, calls_capped, diag_free),
         {"diag_capped": diag_capped, "diag_free": diag_free})

    # ---- W23.2（I4）：退避闸门是「暂时的」—— 挡住退避期内的提交，过闸后恢复 ----
    # W9 只验了「退避期内不提交」（far9=1 小时，永远过不了闸）；本条补另一半：
    # next_attempt_at 过了之后认证必须**恢复**（闸门不能变成永久禁令）。
    cur23 = {"ssid": None, "ip": None}
    calls23, times23, logs23 = [], [], []
    gate_until = int(time.time()) + 3                     # 压缩域：3 秒退避
    real23 = {"current_ssid": A.current_ssid, "local_ip": A.local_ip,
              "ensure_login": A.ensure_login, "load_state": A.load_state,
              "save_state": A.save_state, "log": A.log,
              "single": A._single_instance, "diagnose": A.diagnose,
              "every": A.WATCH_OFFLINE_EVERY, "hint": A.WATCH_HEALTH_INTERVAL}
    try:
        A.current_ssid = lambda: "太谷农大-cucc-19343-5G"
        A.local_ip = lambda: "10.184.30.229"
        A.ensure_login = lambda *a, **k: (
            calls23.append(a), times23.append(time.time()), 0)[2]
        A.load_state = lambda: {"last_ok": old, "fail_streak": 3,
                                "next_attempt_at": gate_until}
        A.save_state = lambda st: None
        A.log = lambda msg: logs23.append(str(msg))
        A._single_instance = lambda *a, **k: (True, None)
        A.diagnose = lambda **kw: A.NetworkHealth(
            A.WIFI_CONNECTED, "太谷农大-cucc-19343-5G", "10.184.30.229",
            True, False, A.HEALTH_AUTH_LOST, "HTTPS 不可达")
        A.WATCH_OFFLINE_EVERY = 1
        A.WATCH_HEALTH_INTERVAL = 0
        A.do_watch(interval=0.01, iterations=800)         # ≈8 s 真时钟 > 3 s 退避
    finally:
        A.current_ssid = real23["current_ssid"]
        A.local_ip = real23["local_ip"]
        A.ensure_login = real23["ensure_login"]
        A.load_state = real23["load_state"]
        A.save_state = real23["save_state"]
        A.log = real23["log"]
        A._single_instance = real23["single"]
        A.diagnose = real23["diagnose"]
        A.WATCH_OFFLINE_EVERY = real23["every"]
        A.WATCH_HEALTH_INTERVAL = real23["hint"]
    inside_gate = [t for t in times23[1:] if t < gate_until]   # [0] = 启动常规检查（不经闸门，设计如此）
    case("W23.2", "重试策略冻结 I4/I7：退避闸门挡住退避期内的全部提交，过闸后认证恢复 —— "
         "闸门是暂时的，不是永久禁令（删掉 next_attempt_at 判断本条必红：退避期内就会提交）",
         len(calls23) >= 2 and not inside_gate,
         "认证 %d 次（[0]=启动常规检查不经闸门；期望 ≥2 即过闸后已恢复）；"
         "退避期内（<%d）非启动提交 %d 次（期望 0）"
         % (len(calls23), gate_until, len(inside_gate)),
         {"login_calls": len(calls23), "inside_gate": len(inside_gate)})

    # ---- W23.3（I6）：WiFi 断开 ⇒ 不认证（连"疑似失效"都不触发）----
    cur23b = {"ssid": None, "ip": None}
    calls23b, logs23b = [], []
    try:
        A.current_ssid = lambda: "太谷农大-cucc-19343-5G"
        A.local_ip = lambda: "10.184.30.229"
        A.ensure_login = lambda *a, **k: (calls23b.append(a), 0)[1]
        A.load_state = lambda: {"last_ok": old}
        A.save_state = lambda st: None
        A.log = lambda msg: logs23b.append(str(msg))
        A._single_instance = lambda *a, **k: (True, None)
        A.diagnose = lambda **kw: A.NetworkHealth(
            A.WIFI_DISCONNECTED if hasattr(A, "WIFI_DISCONNECTED") else "disconnected",
            None, None, None, None, A.HEALTH_WIFI_DOWN, "网卡未连接")
        A.WATCH_OFFLINE_EVERY = 1
        A.WATCH_HEALTH_INTERVAL = 0
        A.do_watch(interval=0.01, iterations=30)
    finally:
        A.current_ssid = real23["current_ssid"]
        A.local_ip = real23["local_ip"]
        A.ensure_login = real23["ensure_login"]
        A.load_state = real23["load_state"]
        A.save_state = real23["save_state"]
        A.log = real23["log"]
        A._single_instance = real23["single"]
        A.diagnose = real23["diagnose"]
        A.WATCH_OFFLINE_EVERY = real23["every"]
        A.WATCH_HEALTH_INTERVAL = real23["hint"]
    skipped23 = [x for x in logs23b if "体检未通过" in x or "不认证" in x]
    case("W23.3", "重试策略冻结 I6：WiFi 断开 ⇒ 体检不通过，一次认证都不发起"
         "（只有启动那次；让 network unavailable 进入认证本条必红）",
         len(calls23b) == 1 and len(skipped23) >= 1,
         "认证调用 %d 次（期望 1 = 启动）；『体检未通过/不认证』日志 %d 条"
         % (len(calls23b), len(skipped23)),
         {"login_calls": len(calls23b), "skip_logs": len(skipped23)})

    npass = sum(1 for c in CASES if c["ok"])
    print("\n守望模式单测：合计 %d 项，通过 %d，失败 %d"
          % (len(CASES), npass, len(CASES) - npass))
    for c in CASES:
        if not c["ok"]:
            print("  失败：%s %s -> %s" % (c["id"], c["title"], c["detail"]))
    return 0 if npass == len(CASES) else 1


if __name__ == "__main__":
    sys.exit(main())
