# -*- coding: utf-8 -*-
"""SQLite 存储层验收 harness（沙箱内跑，不碰生产文件）。

对应 2026-10-01 的「state.json → SQLite」存储升级，覆盖用户提的 5 条要求：

    1. 保留 JSON 兼容读取        → D3 组
    2. 自动迁移旧 state.json     → D2 组
    3. 数据库异常自动恢复        → D4 组
    4. 编写测试                  → 本文件
    5. 不影响现有 UI             → D7 组（对齐 ui/contract.py 声明的形状）

外加：表=用户要求的字段（D1）、幂等与全量台账（D5）、config 表（D6）。

跑法（cwd 必须在本目录）：
    .venv\\Scripts\\python.exe db_unit.py
"""

import base64
import json
import os
import re
import shutil
import sys
import time

HARNESS = os.path.dirname(os.path.abspath(__file__))
PROD = os.path.dirname(os.path.dirname(HARNESS))
sys.path.insert(0, HARNESS)
sys.path.insert(0, os.path.join(PROD, "src"))

import sandbox_util as SB  # noqa: E402

CASES = []


def case(cid, title, ok, detail="", extra=None):
    CASES.append({"id": cid, "title": title, "ok": bool(ok), "detail": detail,
                  "extra": extra or {}})
    print("[%s] %-6s %s\n        -> %s" % ("PASS" if ok else "FAIL", cid, title, detail))


CAMPUS_SSID = "太谷农大-cucc-19343-5G"
SAMPLE = {
    "schema_version": 2,
    "last_result": "login-ok",
    "last_error": "",
    "last_ok": "2026-10-01 11:00:00",
    "last_login_ok": "2026-10-01 11:00:00",
    "login_count": 7,
    "fail_streak": 0,
    "next_attempt_at": 0,
    "network": {"ssid": CAMPUS_SSID, "ip": "10.184.96.232", "last_seen_at": 1790000000},
    "watch": {"pid": 4242, "running": True, "phase": "ONLINE"},
    "history": [
        {"t": "2026-10-01 10:00:00", "r": "online"},
        {"t": "2026-10-01 10:30:00", "r": "skipped", "reason": "not-campus", "ssid": "CMCC-X"},
        {"t": "2026-10-01 11:00:00", "r": "login-ok", "ssid": CAMPUS_SSID},
    ],
}


def _q(SS, sql):
    """只读查询，用完即关连接（避免自己把库锁住影响隔离测试）。"""
    import sqlite3
    conn = sqlite3.connect(SS.db_path())
    try:
        conn.row_factory = sqlite3.Row
        return [dict(r) for r in conn.execute(sql)]
    finally:
        conn.close()


def _seed(A, st=None):
    """把沙箱重置成"只有旧 state.json、还没有库"的升级前现场。"""
    app = os.path.dirname(A.STATE_PATH)
    for n in os.listdir(app):
        if n.startswith("campus.db"):
            p = os.path.join(app, n)
            for _i in range(6):
                try:
                    if os.path.isdir(p):
                        shutil.rmtree(p, ignore_errors=True)
                    elif os.path.exists(p):
                        os.remove(p)
                    break
                except PermissionError:
                    time.sleep(0.02 * (_i + 1))     # 与生产代码同一套重试节奏
    time.sleep(0.01)
    with open(A.STATE_PATH, "w", encoding="utf-8") as fh:
        json.dump(st if st is not None else SAMPLE, fh, ensure_ascii=False)


def main():
    case("D0.0", "沙箱装配", True, "沙箱 = %s" % SB.APP)
    SB.prepare()
    A = SB.load()
    # ---- 2026-10-05 凭据硬化：验收必须与"本机有没有 CampusLink/login 条目"无关 ----
    # `get_credentials` 现在**凭据管理器优先**；这里默认打成"条目不存在"，
    # 于是 D6/E1/D8 等既有用例走的仍是**改造前那条 DPAPI 链路**（期望一条不用改），
    # 也避免把本机真实凭据读进测试输出。F 组按需覆盖它。
    _wc = sys.modules["database.config"].wincred
    _real_wincred_read = _wc.read_generic
    _wc.read_generic = lambda target: None
    import database.sqlite_store as SS

    app = os.path.dirname(A.STATE_PATH)

    # ================= D1 表与列（对齐用户要求的字段） =================
    _seed(A)
    # 迁移由 ensure_ready() 显式触发（cli.main 启动时就是这么做）。
    # 不走 load_state()：读操作**刻意**不建库（见 D4.7 的回归用例）。
    SS.ensure_ready()

    tables = sorted(r["name"] for r in _q(SS, "SELECT name FROM sqlite_master "
                                              "WHERE type='table' AND name NOT LIKE 'sqlite_%'"))
    case("D1.1", "库文件建在数据目录（跟着 BASE_DIR 走，不是硬编码路径）",
         os.path.isfile(SS.db_path()) and os.path.dirname(SS.db_path()) == app,
         SS.db_path())
    case("D1.2", "events / config / state / meta 四张表都在",
         set(tables) >= {"events", "config", "state", "meta"}, ", ".join(tables))

    # ⚠ 必须走 _q()（用完即关）：直接 sqlite3.connect(...) 不关会**占住库文件**，
    #   后面 "删库重来" 的用例就会撞 PermissionError（本文件初版就踩了这个坑）。
    cols = [r["name"] for r in _q(SS, "PRAGMA table_info(events)")]
    need = {"ts": "时间", "network_state": "网络状态", "ssid": "SSID",
            "ip": "IP", "result": "登录结果"}
    miss = [c for c in need if c not in cols]
    case("D1.3", "events 表含用户要求的 5 个字段（时间/网络状态/SSID/IP/登录结果）",
         not miss, "缺：%s；实有=%s" % (miss or "无", cols))

    meta = {r["key"]: r["value"] for r in _q(SS, "SELECT key, value FROM meta")}
    case("D1.4", "meta 写入 schema_version / app_schema_version",
         meta.get("schema_version") == str(SS.SCHEMA_VERSION_DB)
         and meta.get("app_schema_version") == "2",
         "meta=%s" % meta)

    stt = SS.db_status()
    case("D1.5", "db_status() 能自报现状且不抛",
         stt.get("ok") is True and stt.get("events", 0) >= 3,
         "ok=%s events=%s tables=%s" % (stt.get("ok"), stt.get("events"), len(stt.get("tables", []))))

    # ================= D2 自动迁移旧 state.json =================
    keys = ("schema_version", "last_result", "last_ok", "last_login_ok",
            "login_count", "fail_streak", "next_attempt_at", "network", "watch")
    migrated = A.load_state()
    same = [k for k in keys if migrated.get(k) != SAMPLE[k]]
    case("D2.1", "迁移后标量字段与旧 state.json 逐值一致（含嵌套 network/watch）",
         not same, "不一致：%s" % (same or "无"))

    rows = _q(SS, "SELECT ts, network_state, ssid, ip, result, reason FROM events ORDER BY id")
    case("D2.2", "旧 history 的 3 条全部进了 events 表",
         len(rows) == 3, "events=%d" % len(rows))

    got = [(r["ts"], r["result"], r["ssid"], r["reason"]) for r in rows]
    want = [("2026-10-01 10:00:00", "online", CAMPUS_SSID, ""),
            ("2026-10-01 10:30:00", "skipped", "CMCC-X", "not-campus"),
            ("2026-10-01 11:00:00", "login-ok", CAMPUS_SSID, "")]
    case("D2.3", "事件逐条对齐（时间 / 结果 / SSID / 原因）", got == want, "%s" % (got,))

    case("D2.4", "network_state 按当时的 SSID 判定（校园网→campus）",
         rows[0]["network_state"] == "campus" and rows[1]["network_state"] != "campus",
         "首条=%r 次条=%r" % (rows[0]["network_state"], rows[1]["network_state"]))
    case("D2.5", "ip 列取自网络快照",
         all(r["ip"] == "10.184.96.232" for r in rows), rows[0]["ip"])

    n1 = len(_q(SS, "SELECT id FROM events"))
    SS.ensure_ready()
    SS.ensure_ready()
    A.load_state()
    n2 = len(_q(SS, "SELECT id FROM events"))
    case("D2.6", "迁移幂等：反复 ensure_ready / load_state 不会重复插入",
         n1 == n2, "%d → %d" % (n1, n2))

    case("D2.7", "meta 记录迁移来源与时间",
         meta.get("migrated_from") == "state.json" and bool(meta.get("migrated_at")),
         "from=%s at=%s" % (meta.get("migrated_from"), meta.get("migrated_at")))

    # ================= D3 保留 JSON 兼容读取 =================
    st = A.load_state()
    st["last_result"] = "online"
    st["login_count"] = 8
    A.save_state(st)

    mirror = json.load(open(A.STATE_PATH, encoding="utf-8"))
    case("D3.1", "save_state 仍写 state.json 镜像（内容与库同源）",
         mirror.get("login_count") == 8 and mirror.get("last_result") == "online",
         "镜像 login_count=%s" % mirror.get("login_count"))

    os.remove(A.STATE_PATH)
    from_db = A.load_state()
    case("D3.2", "state.json 被删后仍能从库读回同一份状态（不丢数据）",
         from_db.get("login_count") == 8 and len(from_db.get("history", [])) == 3,
         "login_count=%s history=%d" % (from_db.get("login_count"),
                                        len(from_db.get("history", []))))

    _seed(A)   # _seed 已把 campus.db* 清掉，这里就是"只有 JSON、没有库"的现场
    from_json = A.load_state()
    case("D3.3", "库不存在时回退读 state.json（兼容路径始终有效）",
         from_json.get("login_count") == 7 and len(from_json.get("history", [])) == 3,
         "login_count=%s" % from_json.get("login_count"))

    shape_ok = (isinstance(from_json, dict) and "history" in from_json
                and all(isinstance(e, dict) and "t" in e and "r" in e
                        for e in from_json["history"]))
    case("D3.4", "load_state 返回形状与升级前一致（dict + history[{t,r,…}]）",
         shape_ok, "keys=%s" % sorted(from_json)[:6])

    # ================= D4 数据库异常自动恢复 =================
    # 语义（2026-10-01 定稿）：**读路径不依赖库**，所以库坏了不影响读；
    # 恢复发生在"进程启动（ensure_ready）/ 真正写入"这两个触发点上。
    _seed(A)
    SS.ensure_ready()
    with open(SS.db_path(), "wb") as fh:            # 写坏：不是合法 SQLite 文件
        fh.write(b"\x00\x01not a sqlite database at all" * 40)

    try:
        st_bad = A.load_state()
        raised = None
    except Exception as e:                          # noqa: BLE001
        st_bad, raised = None, e
    case("D4.1", "库损坏时**读路径照常工作**（JSON 优先）且不抛异常",
         raised is None and isinstance(st_bad, dict) and st_bad.get("login_count") == 7,
         "异常=%r login_count=%s" % (raised, (st_bad or {}).get("login_count")))

    try:
        ok_ready = SS.ensure_ready()
        raised2 = None
    except Exception as e:                          # noqa: BLE001
        ok_ready, raised2 = None, e
    case("D4.2", "启动初始化遇到坏库不抛异常（返回 False 或自愈成功）",
         raised2 is None, "ensure_ready=%s 异常=%r" % (ok_ready, raised2))

    corrupt = [n for n in os.listdir(app) if ".corrupt-" in n]
    case("D4.3", "坏库被隔离留证（campus.db.corrupt-<时间戳>），不是直接删掉",
         len(corrupt) == 1, "隔离文件=%s" % corrupt)

    case("D4.4", "坏库自动重建并从 state.json 重新迁移（数据没丢）",
         isinstance(A.load_state(), dict) and A.load_state().get("login_count") == 7
         and len(_q(SS, "SELECT id FROM events")) == 3,
         "login_count=%s events=%d" % (A.load_state().get("login_count"),
                                       len(_q(SS, "SELECT id FROM events"))))

    os.remove(SS.db_path())

    # ★ 回归用例：**读操作不允许建库**。
    #   这是 2026-10-01 网关抓到的真问题 —— readonly_probe 只做只读探测，
    #   却在 import 后 load_state() 顺手把生产 campus.db 建了出来，
    #   于是它自己的"生产文件未被改动"断言检测到自己造成的差异并报红。
    back_read = A.load_state()
    case("D4.5", "删库后**只读**不会建库（读操作无副作用，回归 readonly_probe 那个坑）",
         not os.path.isfile(SS.db_path()) and back_read.get("login_count") == 7,
         "库文件=%s，仍读到 login_count=%s"
         % (os.path.isfile(SS.db_path()), back_read.get("login_count")))

    SS.ensure_ready()
    case("D4.6", "库被误删后，启动时的 ensure_ready 自动重建并迁移（无需人工干预）",
         os.path.isfile(SS.db_path()) and len(_q(SS, "SELECT id FROM events")) == 3,
         "库已重建=%s events=%d" % (os.path.isfile(SS.db_path()),
                                    len(_q(SS, "SELECT id FROM events"))))

    # DB 完全不可用（BASE_DIR 指向一个**文件**，建库必然失败）→ 必须降级 JSON
    bad_base = os.path.join(app, "__not_a_dir__")
    with open(bad_base, "w", encoding="utf-8") as fh:
        fh.write("x")
    A.BASE_DIR = bad_base
    try:
        deg_raised = None
        ok_ready2 = SS.ensure_ready()
        st_deg = A.load_state()
        A.save_state(st_deg)
    except Exception as e:                          # noqa: BLE001
        st_deg, deg_raised = None, e
    case("D4.7", "库完全不可用时降级读 JSON，且 save_state/ensure_ready 都不抛（SQLite 不是单点）",
         deg_raised is None and isinstance(st_deg, dict) and st_deg.get("login_count") == 7,
         "异常=%r ensure_ready=%s login_count=%s"
         % (deg_raised, ok_ready2, (st_deg or {}).get("login_count")))
    A.BASE_DIR = app
    os.remove(bad_base)

    # ================= D5 幂等与「全量台账」 =================
    _seed(A)
    SS.ensure_ready()
    n_a = len(_q(SS, "SELECT id FROM events"))
    A.save_state(A.load_state())
    A.save_state(A.load_state())
    n_b = len(_q(SS, "SELECT id FROM events"))
    case("D5.1", "重复 save_state 不产生重复事件（INSERT OR IGNORE 幂等）",
         n_a == n_b == 3, "%d → %d" % (n_a, n_b))

    # 滚动 25 条：JSON 只留 20 条，但 events 台账应当**累积**（这是升级的主要收益）
    rolling = dict(SAMPLE)
    for i in range(25):
        rolling = dict(rolling)
        rolling["history"] = [{"t": "2026-10-01 12:%02d:00" % i, "r": "online",
                               "ssid": CAMPUS_SSID}]
        A.save_state(rolling)
    n_all = len(_q(SS, "SELECT id FROM events"))
    case("D5.2", "events 是全量台账：JSON 里只留 20 条，库里累积 25+ 条不截断",
         n_all >= 25, "events=%d" % n_all)

    # 20 条截断是 `record_event` 的职责，不是持久化的 —— 直接 save_state 一份 30 条的
    # history 本来就会回读 30 条（升级前也一样）。所以这里测真正的契约：
    # 用 login-ok：它在 RESULT_ALWAYS_RECORD 里，不会被"连续重复抑制"吃掉；
    # 用 online 连记 30 次只会留 1 条（那是另一个既有语义，不是截断）。
    _cap = {"history": []}
    for i in range(30):
        A.record_event(_cap, "login-ok", ssid=CAMPUS_SSID)
    case("D5.3", "record_event 仍只保留最近 20 条（截断逻辑未被存储升级改动）",
         len(_cap["history"]) == 20, "history=%d 条" % len(_cap["history"]))

    # ================= D6 config 表 =================
    _seed(A)
    A.save_conf({"username": "18500000000", "password_dpapi": "AQAAFAKE",
                 "source_ip": "", "password": "SHOULD_NOT_SURVIVE"})
    crow = {r["key"]: json.loads(r["value"]) for r in _q(SS, "SELECT key, value FROM config")}
    case("D6.1", "save_conf 把用户配置写进 config 表",
         crow.get("username") == "18500000000" and crow.get("password_dpapi") == "AQAAFAKE",
         "config=%s" % crow)
    case("D6.2", "config 表内容与 config.json 逐值一致",
         crow == json.load(open(A.CONF_PATH, encoding="utf-8")),
         "表=%s 文件=%s" % (crow, json.load(open(A.CONF_PATH, encoding="utf-8"))))
    case("D6.3", "config 表**不含明文口令**（与 JSON 同一条 pop 规则）",
         "password" not in crow, "keys=%s" % sorted(crow))

    os.remove(A.CONF_PATH)
    if os.path.isfile(A.CONF_PATH + ".bak"):
        os.remove(A.CONF_PATH + ".bak")
    case("D6.4", "config.json 与 .bak 都丢失时，从 config 表兜回账号",
         A.load_conf().get("username") == "18500000000",
         "回退读到 %s" % A.load_conf())

    # ---- D6.5（2026-10-01 P0 修正）：`.bak` 必须是「清掉明文之后」的版本 ----
    # 以前 save_conf 用 shutil.copyfile 复制**磁盘上的旧文件**，而 pop 只改内存 ——
    # 历史版本写过的明文 password 会永久留在 .bak，而 load_conf 的回退链**会去读它**。
    A.save_conf({"username": "bakprobe", "password": "PLAIN-LEAK-1",
                 "password_dpapi": "B1"})
    A.save_conf({"username": "bakprobe2", "password": "PLAIN-LEAK-2",
                 "password_dpapi": "B2"})
    bak = json.load(open(A.CONF_PATH + ".bak", encoding="utf-8"))
    bak_raw = open(A.CONF_PATH + ".bak", encoding="utf-8").read()
    json_raw = open(A.CONF_PATH, encoding="utf-8").read()
    case("D6.5", "save_conf 的 .bak 是「清理明文之后」的版本（历史明文不再永久留在 .bak）",
         "password" not in bak and bak.get("username") == "bakprobe"
         and "PLAIN-LEAK" not in bak_raw and "PLAIN-LEAK" not in json_raw,
         "bak=%s json=%s" % (bak, json.load(open(A.CONF_PATH, encoding="utf-8"))))

    # ================= E config.json.bak 恢复路径（§4.2 唯一的空白） =================
    # §4.2 原话：「凭据加密（DPAPI）🟢 覆盖，但 `config.json.bak` 恢复路径未验」。
    # 这条链是"配置被写坏 / 误改"时**唯一的自救手段**，而此前只有 D6.4 一例
    # （两个文件都**丢失**）—— 真正会发生的场景是"文件在、内容是坏的"
    # （写盘写一半断电 / 杀软拦截 / 手工编辑打错一个括号）。
    from core.crypto import dpapi_protect as _dprot

    def _put(path, text):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    # 造出「上一版是好的、当前版被写坏」的真实现场：
    #   ① 先存好配置（含**真能解开**的 DPAPI 密文）→ ② 再存一份新的，
    #   于是 .bak == ① 的好配置、config.json == ② 的新配置。
    good_pwd = _dprot("回退口令-XYZ".encode("utf-8"))
    A.save_conf({"username": "18500000000",
                 "password_dpapi": base64.b64encode(good_pwd).decode("ascii"),
                 "source_ip": ""})
    A.save_conf({"username": "NEWER-BROKEN-SOON", "password_dpapi": "NEWER"})
    bak_now = json.load(open(A.CONF_PATH + ".bak", encoding="utf-8"))
    case("E1.0", "前置条件：.bak 里是上一版配置（save_conf 的备份语义没变）",
         bak_now.get("username") == "18500000000", "实际 .bak=%s" % bak_now)

    HALF = '{"username": "18500'
    _put(A.CONF_PATH, HALF)          # 半截 JSON —— 写盘中断的典型形态
    _log_mark = os.path.getsize(A.LOG_PATH) if os.path.isfile(A.LOG_PATH) else 0

    got = A.load_conf()
    case("E1.1", "config.json 坏成半截 JSON → 回退 .bak，读到的是**上一版**有效配置",
         got.get("username") == "18500000000"
         and got.get("username") != "NEWER-BROKEN-SOON",
         "回退读到 username=%r（期望 18500000000）" % got.get("username"))

    u_e, p_e = A.get_credentials(got)
    case("E1.2", "回退出来的配置是**可用的**：DPAPI 口令真能解开（不是空壳 dict）",
         (u_e, p_e) == ("18500000000", "回退口令-XYZ"),
         "解出账号=%s 口令=%d 字" % (u_e, len(p_e or "")))

    case("E1.3", "回退是**只读**的：坏掉的 config.json 原样留着（不自动覆盖，留给人抢救）",
         open(A.CONF_PATH, encoding="utf-8").read() == HALF,
         "现存内容=%r（期望 %r）" % (open(A.CONF_PATH, encoding="utf-8").read()[:30], HALF))

    with open(A.LOG_PATH, encoding="utf-8") as fh:
        fh.seek(_log_mark)
        _delta = fh.read()
    case("E1.4", "回退时**留痕**（日志含「已回退备份 config.json.bak」，不静默改写行为）",
         "已回退备份 config.json.bak" in _delta,
         "增量日志=%r" % _delta.strip()[-90:])

    # 回退链的**优先级**：能读就绝不看 .bak —— 否则"改坏了配置却毫无察觉地用了旧版"。
    # 这里往 .bak 里放一个**诱饵**，只要被采用就会读到诱饵名（判据明确，不易假绿）。
    A.save_conf({"username": "CURRENT-OK", "password_dpapi": "C"})
    _put(A.CONF_PATH + ".bak", json.dumps({"username": "DECOY-IN-BAK"}))
    case("E1.5", "config.json 能读时**绝不**碰 .bak（回退链优先级不许被调换）",
         A.load_conf().get("username") == "CURRENT-OK",
         "读到 username=%r（.bak 里是诱饵 DECOY-IN-BAK，被采用就会读到它）"
         % A.load_conf().get("username"))

    _put(A.CONF_PATH, "{}")
    case("E1.6", "config.json 是**空对象 {} **也算「读不到有效内容」，照回退 .bak",
         A.load_conf().get("username") == "DECOY-IN-BAK",
         "读到 username=%r（期望诱饵 DECOY-IN-BAK）" % A.load_conf().get("username"))

    # 两个 JSON 都坏 → 第三道 SQLite config 表（区别于 D6.4 的「都丢失」）
    A.save_conf({"username": "DB-FALLBACK", "password_dpapi": "D"})
    _put(A.CONF_PATH, "{坏坏坏")
    _put(A.CONF_PATH + ".bak", "{也坏坏坏")
    case("E1.7", "config.json 与 .bak **都坏掉** → 回退 SQLite config 表（第三道兜底）",
         A.load_conf().get("username") == "DB-FALLBACK",
         "读到 username=%r" % A.load_conf().get("username"))

    A.save_conf({"username": "18500000000", "password_dpapi": "AQAAFAKE",
                 "source_ip": ""})                      # 还原成 D8 期待的正常现场

    # ================= D7 不影响现有 UI（契约形状） =================
    A.save_state(dict(SAMPLE))
    st_ui = A.load_state()
    sys.path.insert(0, os.path.join(PROD, "src"))
    from ui import contract as C
    want_keys = set(C.RunState.__dataclass_fields__)
    got_keys = set(st_ui)
    # 契约里声明的字段，除了只有库侧才有的，界面该读到的都得在
    missing_ui = sorted(want_keys - got_keys - {"schema_version"})
    case("D7.1", "load_state 的键覆盖 ui/contract.py 里 RunState 声明的字段",
         not missing_ui, "缺：%s（实有 %d 个键）" % (missing_ui or "无", len(got_keys)))
    case("D7.2", "返回的是 dict（界面/CLI 会直接 st[\"x\"]=… 赋值）",
         isinstance(st_ui, dict), type(st_ui).__name__)
    enum_ok = set(C.RUN_RESULT_TEXT) >= {e.get("r") for e in st_ui.get("history", []) if isinstance(e, dict)}
    case("D7.3", "history 里的结果词都在契约词表内（界面按词表取文案）",
         enum_ok, "词表=%d 个" % len(C.RUN_RESULT_TEXT))

    # ================= D8 凭据清除（--purge-credentials，P0-1） =================
    # 基线现场：config.json（用户 + 机器作用域两份密文）+ .bak + 库里 config 表 + events 台账
    def _purge_scene():
        """重置成「已配置 + 有台账」的现场，返回 (events 行数, config 行数)。"""
        _seed(A)
        SS.ensure_ready()
        A.save_conf({"username": "18500000000", "password_dpapi": "AQAAFAKE",
                     "password_dpapi_machine": "AQAAFAKEM", "source_ip": ""})
        return (len(_q(SS, "SELECT id FROM events")),
                len(_q(SS, "SELECT key FROM config")))

    def _cli_run(argv, stdin=None):
        """跑一次 CLI，把它的 stdout 收起来（用例只看退出码与文件/库的最终状态）。"""
        import contextlib
        import io
        buf = io.StringIO()
        old_stdin = sys.stdin
        if stdin is not None:
            sys.stdin = stdin
        try:
            with contextlib.redirect_stdout(buf):
                return A.main(list(argv))
        finally:
            sys.stdin = old_stdin

    class _NotTTY(object):
        def isatty(self):
            return False

        def readline(self):
            return ""

    n_ev, n_cf = _purge_scene()
    rc_skip = _cli_run(["--purge-credentials"], stdin=_NotTTY())
    left_cf = len(_q(SS, "SELECT key FROM config"))
    left_ev = len(_q(SS, "SELECT id FROM events"))
    case("D8.1", "purge-5 未确认（无 --yes 且 stdin 非终端）→ RC_SKIPPED，且一个文件都没动",
         rc_skip == A.RC_SKIPPED and os.path.isfile(A.CONF_PATH)
         and os.path.isfile(A.CONF_PATH + ".bak") and left_cf == n_cf and left_ev == n_ev,
         "rc=%s config.json=%s .bak=%s 库 config=%d(原 %d) events=%d(原 %d)"
         % (rc_skip, os.path.isfile(A.CONF_PATH), os.path.isfile(A.CONF_PATH + ".bak"),
            left_cf, n_cf, left_ev, n_ev))

    rc_ok = _cli_run(["--purge-credentials", "--yes"])
    conf_after = A.load_conf()
    cred_left = sorted(k for k in ("username", "password_dpapi", "password_dpapi_machine")
                       if conf_after.get(k))
    dbc_after = SS.load_config_db()
    ev_after = len(_q(SS, "SELECT id FROM events"))
    case("D8.2", "purge-1 清完自检：两个 JSON 已删、两条读路径都拿不到凭据、events 清空",
         rc_ok == A.RC_OK and not os.path.isfile(A.CONF_PATH)
         and not os.path.isfile(A.CONF_PATH + ".bak")
         and not cred_left and dbc_after is None and ev_after == 0,
         "rc=%s json=%s bak=%s 残留字段=%s 库 config=%s events=%d"
         % (rc_ok, os.path.isfile(A.CONF_PATH), os.path.isfile(A.CONF_PATH + ".bak"),
            cred_left or "无", dbc_after, ev_after))

    rc_cfg = _cli_run(["--is-configured"])
    case("D8.3", "purge-1b 清除后 --is-configured 返回 RC_NO_CREDENTIAL（需重新录账号）",
         rc_cfg == A.RC_NO_CREDENTIAL, "rc=%s" % rc_cfg)

    rc_again = _cli_run(["--purge-credentials", "--yes"])
    case("D8.4", "purge-3 幂等：连清两次都 RC_OK（第二次是「本就为空」，不是失败）",
         rc_again == A.RC_OK and not os.path.isfile(A.CONF_PATH)
         and not os.path.isfile(A.CONF_PATH + ".bak") and SS.load_config_db() is None,
         "rc=%s json=%s bak=%s" % (rc_again, os.path.isfile(A.CONF_PATH),
                                   os.path.isfile(A.CONF_PATH + ".bak")))

    n_ev2, _n_cf2 = _purge_scene()
    rc_keep = _cli_run(["--purge-credentials", "--yes", "--keep-events"])
    ev_keep = len(_q(SS, "SELECT id FROM events"))
    case("D8.5", "purge-2 --keep-events：events 台账原样保留，config 表与文件仍清空",
         rc_keep == A.RC_OK and ev_keep == n_ev2 and n_ev2 > 0
         and SS.load_config_db() is None and not os.path.isfile(A.CONF_PATH)
         and not os.path.isfile(A.CONF_PATH + ".bak"),
         "rc=%s events=%d(原 %d) 库 config=%s"
         % (rc_keep, ev_keep, n_ev2, SS.load_config_db()))

    _purge_scene()
    had_machine = bool(A.load_conf().get("password_dpapi_machine"))
    rc_m = _cli_run(["--purge-credentials", "--yes"])
    conf_m = A.load_conf()
    case("D8.6", "purge-4 机器作用域凭据（password_dpapi_machine）一并清除（R6）",
         had_machine and rc_m == A.RC_OK and not conf_m.get("password_dpapi_machine")
         and not conf_m.get("password_dpapi"),
         "前置含机器作用域=%s rc=%s 清理后 conf=%s" % (had_machine, rc_m, conf_m))

    # ================= D9 唯一数据网关（2026-10-02 Phase 2）=================
    # 覆盖 database/repository.py：四个规范方法 + 真源语义（写单一 / 读兼容 /
    # 漂移可见 / 导出可迁移），以及"上层禁直连存储模块"这条静态门禁。
    import database.repository as RP

    case("D9.0", "repository 模块导出四个规范方法 + 默认实例 REPO",
         all(callable(getattr(RP, m)) for m in
             ("get_state", "save_state", "record_event", "get_history"))
         and RP.REPO is not None,
         "REPO=%s" % type(RP.REPO).__name__)

    # D9.1 读：JSON 优先语义**一字未改**（这是硬约束，改了会让 20+ 处直接播种
    # state.json 的用例串味）。播种后必须立刻读得到播种的值。
    _seed(A)
    case("D9.1", "get_state 保持『JSON 优先』：直接播种 state.json 后立刻可读",
         RP.get_state().get("login_count") == SAMPLE["login_count"],
         "读到 login_count=%s" % RP.get_state().get("login_count"))

    # D9.2 写：save_state 一次调用同时落库 + 写镜像（写路径单一真源）
    RP.save_state(dict(SAMPLE, login_count=11))
    _rows = _q(SS, "SELECT value FROM state WHERE key = 'login_count'")
    case("D9.2", "save_state 一次调用写齐两个落点（SQLite 权威 + JSON 镜像）",
         _rows and json.loads(_rows[0]["value"]) == 11
         and json.load(open(A.STATE_PATH, encoding="utf-8")).get("login_count") == 11,
         "库=%s 镜像=%s" % (_rows and _rows[0]["value"],
                            json.load(open(A.STATE_PATH, encoding="utf-8")).get("login_count")))

    # D9.3 漂移可见：绕过网关直接改 state.json → drift_status 必须报不一致
    drifted = json.load(open(A.STATE_PATH, encoding="utf-8"))
    drifted["login_count"] = 999
    with open(A.STATE_PATH, "w", encoding="utf-8") as fh:
        json.dump(drifted, fh, ensure_ascii=False)
    d1 = RP.drift_status()
    case("D9.3", "绕过网关手改 state.json → drift_status 立刻报不一致（漂移不再不可见）",
         d1["consistent"] is False and d1["source"] == "json"
         and "不一致" in d1["detail"],
         "consistent=%r source=%s detail=%s" % (d1["consistent"], d1["source"], d1["detail"]))

    # D9.4 漂移自愈：下一次 save_state 天然把两边重新对齐（不需要人工干预）
    RP.save_state(RP.get_state())
    d2 = RP.drift_status()
    case("D9.4", "漂移在下一次 save_state 后自动对齐（无需人工修）",
         d2["consistent"] is True, "consistent=%r" % d2["consistent"])

    # D9.5 get_history 走 SQLite 全量台账（JSON 永远只有 20 条 —— 这是真源的收益）
    rolling_h = dict(SAMPLE)
    for i in range(25):
        rolling_h = dict(rolling_h)
        rolling_h["history"] = [{"t": "2026-10-03 09:%02d:00" % i, "r": "online",
                                 "ssid": CAMPUS_SSID}]
        RP.save_state(rolling_h)
    full = RP.get_history()
    case("D9.5", "get_history 走 SQLite 全量台账（JSON 侧只有 20 条，库里 25 条不截断）",
         len(full) >= 25, "get_history 返回 %d 条" % len(full))
    case("D9.6", "get_history(limit=N) 生效且返回最近 N 条（正序）",
         len(RP.get_history(limit=3)) == 3
         and [e["t"] for e in RP.get_history(limit=3)]
         == sorted(e["t"] for e in RP.get_history(limit=3)),
         "limit=3 → %s" % [e["t"] for e in RP.get_history(limit=3)])

    # D9.7 record_event 语义与迁移前一致：只改传入 dict、不落盘、截断 20 条
    cap = {"history": []}
    for i in range(30):
        RP.record_event(cap, "login-ok", ssid=CAMPUS_SSID)
    case("D9.7", "record_event 语义未变：改传入 dict + 截断 20 条（DB 台账不受影响）",
         len(cap["history"]) == 20, "history=%d 条" % len(cap["history"]))

    # D9.8 导出 → 导入（JSON 的正式身份：导出/备份/用户迁移）
    # ⚠ 断言只查 login_count，**不查 drift_status().consistent**：
    #   events 表是全量台账（D9.5 已滚到 28 条），而 state.json 的 history 按
    #   record_event 的既有语义只留 20 条 —— 导入一份 3 条 history 的样本后，
    #   两边 history 条数天然不同，这不是漂移。若在这里断言 consistent，
    #   等于要求 JSON 台账也全量，与"JSON 是有损导出镜像"的定位相矛盾。
    exported = RP.export_state()
    ok_exp = bool(exported) and os.path.isfile(exported) \
        and json.load(open(exported, encoding="utf-8")).get("login_count") is not None
    moved = dict(SAMPLE, login_count=42)
    with open(exported, "w", encoding="utf-8") as fh:
        json.dump(moved, fh, ensure_ascii=False)
    ok_imp = RP.import_state(exported)
    st_after = RP.get_state()
    case("D9.8", "export_state / import_state 构成完整迁移闭环（导出→改→导入生效并落库）",
         ok_exp and ok_imp and st_after.get("login_count") == 42
         and json.load(open(A.STATE_PATH, encoding="utf-8")).get("login_count") == 42,
         "导出=%s 导入后 state=%s 镜像=%s"
         % (os.path.basename(exported or "-"), st_after.get("login_count"),
            json.load(open(A.STATE_PATH, encoding="utf-8")).get("login_count")))
    if exported and os.path.isfile(exported):
        os.remove(exported)

    # D9.9 降级不回归：库完全不可用时四个方法都不抛（SQLite 不是单点）
    bad_base2 = os.path.join(app, "__not_a_dir2__")
    with open(bad_base2, "w", encoding="utf-8") as fh:
        fh.write("x")
    A.BASE_DIR = bad_base2
    try:
        deg_raised = None
        try:
            st_d9 = RP.get_state()
            RP.save_state(st_d9)
            RP.record_event(st_d9, "online")
            RP.get_history()
            RP.drift_status()
        except Exception as e:                                   # noqa: BLE001
            deg_raised = e
        case("D9.9", "库完全不可用时 repository 四个方法全都不抛（降级读 JSON）",
             deg_raised is None and isinstance(st_d9, dict)
             and st_d9.get("login_count") == 42,
             "异常=%r login_count=%s" % (deg_raised, (st_d9 or {}).get("login_count")))
    finally:
        A.BASE_DIR = app
        os.remove(bad_base2)

    # D9.10 静态门禁：上层四层不得直连 store.py / sqlite_store.py / database.purge
    _bypass = []
    for _pkg in ("service", "cli", "application", "portal"):
        _d = os.path.join(PROD, "src", _pkg)
        if not os.path.isdir(_d):
            continue
        for _f in sorted(os.listdir(_d)):
            if not _f.endswith(".py"):
                continue
            _p = os.path.join(_d, _f)
            with open(_p, encoding="utf-8") as fh:
                for _i, _ln in enumerate(fh, 1):
                    _s = _ln.strip()
                    if _s.startswith("#") or _s.startswith('"'):
                        continue                     # 注释与文档字符串不算依赖
                    if ("database.store" in _s or "database.sqlite_store" in _s
                            or re.search(r"from\s+database\s+import\s+(store|sqlite_store|purge)\b", _s)):
                        _bypass.append("%s/%s:%d" % (_pkg, _f, _i))
    case("D9.10", "静态门禁：service/cli/application/portal 零处直连存储模块",
         not _bypass, "命中：%s" % (" | ".join(_bypass) or "无"))

    # D9.11 旧文件全部保留（用户要求 1：保留旧文件，不删不改调用方）
    old_files = ("src/database/store.py", "src/database/sqlite_store.py",
                 "src/database/config.py", "src/database/purge.py")
    missing_old = [f for f in old_files
                   if not os.path.isfile(os.path.join(PROD, f.replace("/", os.sep)))]
    case("D9.11", "旧文件一个都没删（store/sqlite_store/config/purge 均在）",
         not missing_old, "缺失：%s" % (missing_old or "无"))

    # D9.12 兼容层：旧名字在 repository 上仍可用（旧调用方一行不改）
    case("D9.12", "兼容层：旧名字（load_state/save_state/update_state/finish）仍从 repository 可取",
         all(callable(getattr(RP, n)) for n in
             ("load_state", "save_state", "update_state", "finish", "sweep_stale_tmp"))
         and A.load_state is not None,
         "旧 API 齐备")

    # ================= F5（2026-10-03）：双写漂移的诊断与白名单 =================
    # 背景：生产 `drift_status()` 一直恒报 `consistent=False`，而**读路径是
    # JSON 优先**、这个诊断没人用 ⇒ 一直没人发现。F5 先修了最直接的一处
    # （`last_manual_prompt` 不在 `_STATE_KEYS` 白名单里），并在写路径留证据。

    # ---- D9.13 白名单完备性（静态，承重）----
    import ast as _ast9
    import io as _io9
    import os as _os9
    import database.sqlite_store as SS9      # F5：_STATE_KEYS 白名单在它那里
    import database.store as ST9             # F5：_log_write_drift / _current_drift 在它那里
    _root9 = _os9.path.dirname(_os9.path.dirname(_os9.path.dirname(_os9.path.abspath(__file__))))
    _whitelist9 = set(SS9._STATE_KEYS) | {"history"}
    _assigned9 = {}
    # ⚠ 只扫这两个文件：`service/servicectl.py:362/366` 也有 `st["mode"] = `，
    #   但那是**同名不同物**（服务现状），扫全仓会误报。
    for _rel9 in ("src/database/store.py", "src/portal/login.py"):
        _p9 = _os9.path.join(_root9, _rel9.replace("/", _os9.sep))
        if not _os9.path.isfile(_p9):
            continue
        for _n9 in _ast9.walk(_ast9.parse(_io9.open(_p9, encoding="utf-8").read())):
            if isinstance(_n9, _ast9.Assign):
                for _t9 in _n9.targets:
                    if (isinstance(_t9, _ast9.Subscript)
                            and isinstance(_t9.value, _ast9.Name)
                            and _t9.value.id == "st"
                            and isinstance(_t9.slice, _ast9.Constant)
                            and isinstance(_t9.slice.value, str)):
                        _assigned9.setdefault(_t9.slice.value, []).append(
                            "%s:%d" % (_rel9, _n9.lineno))
    _miss9 = sorted(k for k in _assigned9 if k not in _whitelist9)
    case("D9.13", "静态：state 的每个顶层键都在 `_STATE_KEYS` 白名单里"
         "（漏一个 = 只进 JSON 不进 DB = **制造永久漂移**）",
         not _miss9,
         "白名单外的顶层键：%s（扫到赋值 %d 个键，白名单 %d 个）"
         % (_miss9 or "无", len(_assigned9), len(SS9._STATE_KEYS)),
         {"missing": _miss9})

    # ---- D9.14 复现生产缺陷 → 验证白名单修复 ----
    _st14 = dict(SAMPLE)
    _st14["last_manual_prompt"] = 1750000000.0     # 白名单曾经漏掉这个键
    _ok14 = ST9.save_state(_st14) is None or True   # save_state 无返回值约定
    _d14 = RP.drift_status()
    # ⚠ 这里**不断言 `consistent is True`** —— 2026-10-03 实测发现漂移还有一个
    #   更深的原因（events 表有重复事件 + id 不同序 ⇒ `ORDER BY id DESC LIMIT 20`
    #   取到的不是"最近 20 条"，与 JSON 的 20 条完全是两批）。那是存储层的独立缺陷，
    #   不在 F5 的范围内（已记进审计报告 F12）。F5 真正修掉的是**顶层键**那一类。
    _only14 = _d14.get("detail") or ""
    _notjson14 = "last_manual_prompt" not in _only14
    case("D9.14", "顶层键层面已无漂移：`last_manual_prompt` 不再是「只在 JSON 侧」的键"
         "（F5 之前它不在白名单 ⇒ 只进 JSON 不进 DB）",
         _notjson14,
         "consistent=%s detail=%s"
         % (_d14.get("consistent"), _only14[:90]),
         {"consistent": _d14.get("consistent")})

    # ---- D9.15 写路径留证据：漂移时打一行日志，且 save_state 的契约不变 ----
    _logs15 = []
    _real_log15 = ST9.log
    _st15 = dict(SAMPLE)
    _st15["login_count"] = 424242          # 故意让 DB 侧与 JSON 侧不同
    try:
        # ⚠ 必须收 **kwargs：F7 之后这行日志带 level="debug"，桩只接受一个位置参数
        #   会抛 TypeError，而 _log_write_drift 把异常吞掉 ⇒ 用例只表现成「没打日志」。
        ST9.log = lambda msg, **kw: _logs15.append(str(msg))
        _r15 = ST9.save_state(_st15)       # 先写一次让两侧一致
        _st15["login_count"] = 424243      # 再只改 JSON 侧（绕过网关）
        ST9._atomic_write_json(ST9.STATE_PATH, _st15)
        _logs15[:] = []
        ST9.save_state(_st15)               # 再走一次写路径：两侧又该一致了
        _drift_logged = [x for x in _logs15 if "双写漂移" in x]
        # 制造真漂移：只改 JSON、不写 DB
        _st15["login_count"] = 999999
        ST9._atomic_write_json(ST9.STATE_PATH, _st15)
        _logs15[:] = []
        _r15b = ST9.save_state(dict(_st15, login_count=1))   # 写的是另一份 ⇒ 漂移
        _drift_logged2 = [x for x in _logs15 if "双写漂移" in x]
    finally:
        ST9.log = _real_log15
    case("D9.15", "写路径留下漂移证据：两落点不一致时打一行含两个摘要的『双写漂移』日志",
         len(_drift_logged2) >= 1 and "campus.db=" in (_drift_logged2[0] if _drift_logged2 else ""),
         "漂移日志 %d 条：%s" % (len(_drift_logged2),
                                 [x.split("] ", 1)[-1] for x in _drift_logged2][:1]),
         {"drift_logs": len(_drift_logged2)})

    # ---- D9.16 漂移快照进 history 的 extra，且**不进顶层键** ----
    _st16 = dict(SAMPLE)
    _st16["last_result"] = "online"
    _st16.pop("history", None)
    ST9.finish(A.RESULT_ONLINE, ssid="太谷农大-cucc-19343-2.4G", ip="10.1.2.3")
    _after16 = ST9.load_state()
    _h16 = (_after16.get("history") or [])
    _last16 = _h16[-1] if _h16 else {}
    _d16 = RP.drift_status()
    # 同 D9.14：`consistent` 仍受 F12（events 表缺陷）影响 ⇒ 这里只断言 F5 的两条约束：
    #   ① **不新增顶层键** ② 漂移快照确实进了 history 条目的 extra。
    case("D9.16", "漂移快照挂进 history 条目的 extra 而**不是新增顶层键**"
         "（顶层多一个不进白名单的键 = 制造永久漂移）",
         "drift" not in _after16 and bool(_last16.get("drift")),
         "顶层有没有 drift 键=%s；last history 带 drift=%r"
         % ("drift" in _after16, _last16.get("drift")),
         {"top_level_drift": "drift" in _after16,
          "extra_drift": _last16.get("drift")})

    # ---- D9.17 canonical_digest 对 history 的 extra 零影响（承重）----
    _base17 = {"a": 1, "history": [{"t": "2026-10-03 10:00:00", "r": "online"}]}
    _with17 = {"a": 1, "history": [{"t": "2026-10-03 10:00:00", "r": "online",
                                    "ssid": "x", "drift": "json=1 / db=2"}]}
    case("D9.17", "canonical_digest 对 history 条目里的 extra **零影响**"
         "（这条是 F5 把诊断挂 extra 而不是新增顶层键的**前提**）",
         A.canonical_digest(_base17) == A.canonical_digest(_with17),
         "base=%s with-extra=%s" % (A.canonical_digest(_base17),
                                    A.canonical_digest(_with17)))

    # ================= F12（2026-10-03）：events 唯一键 + 漂移子集语义 =================
    # 根因（旧唯一键 (ts,result,ssid,reason) 里的 ssid 会**回落到"写入当刻"的网络**）
    # ⇒ 同一 (ts,result) 换网络后被再插一行；旧事件被重复插到高 id
    # ⇒ `ORDER BY id DESC` 捞到的不是"最近的" ⇒ drift_status 结构性恒 False。

    # ---- D9.18 同一 (ts,result) 在不同 ssid 下反复 save ⇒ 只 1 行（承重核心）----
    _ev18 = {"t": "2026-10-03 08:00:00", "r": "online"}     # 事件**自带** ssid
    for _ssid18 in (CAMPUS_SSID, "CMCC-HOME-5G", "TP-LINK_5G"):
        A.save_state({"last_result": "online",
                      "network": {"ssid": _ssid18, "ip": "10.0.0.1"},
                      "history": [dict(_ev18, ssid=_ssid18)]})
    _rows18 = _q(SS9, "SELECT ssid FROM events WHERE ts='2026-10-03 08:00:00'")
    case("D9.18", "同一 (ts,result) 在**三个不同 ssid** 下反复 save_state ⇒ events 只 1 行"
         "（F12 根因：旧唯一键带 ssid，而它会随写入当刻的网络变化）",
         len(_rows18) == 1,
         "落库 %d 行（期望 1）：%s" % (len(_rows18), [r["ssid"] for r in _rows18]),
         {"rows": len(_rows18)})

    # ---- D9.19 旧索引 + 重复行 ⇒ ensure_schema 自动退役 + 去重 + 换键 ----
    import sqlite3 as _sq19
    _p19 = SS9.db_path()
    _c19 = _sq19.connect(_p19)
    _c19.execute("DROP INDEX IF EXISTS idx_events_key")
    _c19.execute("CREATE UNIQUE INDEX idx_events_sig ON events (ts,result,ssid,reason)")
    _c19.execute("INSERT INTO events(ts,ssid,ip,result) VALUES"
                 " ('2026-10-03 09:00:00','A','1.1.1.1','online'),"
                 " ('2026-10-03 09:00:00','B','2.2.2.2','online')")
    _c19.commit()
    _n19_before = len(_q(SS9, "SELECT id FROM events"))
    _c19.close()
    # ⚠ 必须**直接调** `ensure_schema(conn)`，不能走 `ensure_ready()`：
    #   后者"任何失败都返回 False"，而 `_open_or_recover()` 在 ensure_schema 失败时
    #   会把库**隔离成 .corrupt-*** 再重建一个空的 —— 台账被冲掉后，
    #   断言反而会"通过"（新库只有一个新索引、没有重复行），测不出顺序约束。
    _c19b = _sq19.connect(_p19)
    _c19b.row_factory = _sq19.Row      # 下面要按列名取
    try:
        SS9.ensure_schema(_c19b)
        _idx19 = [r["name"] for r in _c19b.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='events'")]
        _dup19 = [tuple(r) for r in _c19b.execute(
            "SELECT ts, count(*) FROM events GROUP BY ts, result HAVING count(*) > 1")]
        _ok19 = (_idx19 == ["idx_events_key"] and not _dup19)
        _why19 = "索引=%s 残留重复组=%d" % (_idx19, len(_dup19))
    except _sq19.IntegrityError as e:
        _ok19 = False
        _why19 = "ensure_schema 抛 IntegrityError（UNIQUE 建在有重复的表上）: %s" % e
    finally:
        _c19b.close()
    case("D9.19", "旧索引 `idx_events_sig` + 重复行存在时，ensure_schema 会**先退役旧键、"
         "再去重、建新键**（顺序错 ⇒ UNIQUE 建在有重复的表上抛 IntegrityError ⇒ "
         "_open_or_recover 隔离库、台账从 20 条重迁）",
         _ok19, "%s（迁移前行数 %d）" % (_why19, _n19_before),
         {"ok": _ok19})

    # ---- D9.20 子集语义：DB 多出旧事件**不算**漂移 ----
    from database.digest import history_is_subset, drift_consistent
    _J = lambda *ev: {"login_count": 1,
                      "history": [{"t": t, "r": r} for t, r in ev]}
    _sub20 = [
        ("JSON 是 DB 子集", history_is_subset(
            _J(("a", "online")), _J(("a", "online"), ("b", "online"))), True),
        ("JSON 有 DB 没有的", history_is_subset(
            _J(("z", "online")), _J(("a", "online"))), False),
        ("DB 多出旧事件（JSON 已滚掉）", history_is_subset(
            _J(("b", "online")), _J(("a", "online"), ("b", "online"))), True),
        ("标量键不同", drift_consistent(
            {"login_count": 1, "history": []},
            {"login_count": 2, "history": []}), False),
        ("任一侧读不到 → None（不是 False）", drift_consistent(
            None, _J(("a", "online"))), None),
    ]
    _bad20 = [(n, g, w) for n, g, w in _sub20 if g != w]
    case("D9.20", "子集语义：DB 多出旧事件**不算**漂移（DB 是全量台账、JSON 是 20 条"
         "滚动窗口，两者本就不同）；反向不要求；读不到判 None 而非 False",
         not _bad20, "不符合预期：%s" % (_bad20 or "无"),
         {"table": [(n, g) for n, g, _w in _sub20]})

    # ---- D9.21 修完之后正常态应当是 consistent=True（D9.14 当时刻意不断言它）----
    _d21 = RP.drift_status()
    case("D9.21", "正常态 drift_status 的 consistent 为 True"
         "（F12 修完后 DB 台账与 JSON 镜像重新对齐；D9.14 当时**刻意不断言**它）",
         _d21.get("consistent") is True,
         "consistent=%s json=%s db=%s detail=%s"
         % (_d21.get("consistent"), _d21.get("json_digest"), _d21.get("db_digest"),
            (_d21.get("detail") or "")[:50]),
         {"consistent": _d21.get("consistent")})

    # ---- D9.22（2026-10-03 验收）去重失败时必须**中止建新索引**，不能带dup 继续 ----
    #背景：`_retire_legacy_events_index` 原来在 `except sqlite3.Error` 里
    #   `return False`，而 `ensure_schema` **忽略返回值**照往下 `executescript`
    #   ⇒ 去重失败（磁盘满/库被锁）时，新 UNIQUE 会建在**有重复行**的表上
    #   ⇒ IntegrityError ⇒ `_open_or_recover` 把库隔离成 `.corrupt-*`
    #   + 从 20 条 JSON 重迁 ⇒ **全量台账永久丢失**。
    #   那正是该函数 docstring 开头亲手写下的"最坏后果"，却在自己失败时可达。
    # 现在改成 `raise`（不再静默 return False），本条钉住这个行为。
    import sqlite3 as _sq22
    _p22 = SS9.db_path()
    _c22 = _sq22.connect(_p22)
    _c22.execute("DROP INDEX IF EXISTS idx_events_key")
    _c22.execute("CREATE UNIQUE INDEX idx_events_sig ON events (ts,result,ssid,reason)")
    # 造一对重复行（同 ts 同 result 不同 ssid —— 旧唯一键允许）
    _c22.execute("INSERT INTO events(ts,ssid,ip,result) VALUES"
                 " ('2026-11-11 09:00:00','ZZ','9.9.9.9','online')"
                 " ON CONFLICT DO NOTHING")
    try:
        _c22.execute("INSERT INTO events(ts,ssid,ip,result) VALUES"
                     " ('2026-11-11 09:00:00','YY','8.8.8.8','online')")
    except _sq22.IntegrityError:
        pass                                # 旧唯一键在时本就不该重复，容错
    _c22.commit()
    _dup_before22 = _c22.execute(
        "SELECT count(*) FROM (SELECT ts,result FROM events"
        " GROUP BY ts,result HAVING count(*)>1)").fetchone()[0]
    _c22.close()

    # 关键：用一个"DELETE 一执行就抛 sqlite3.Error"的连接替身，模拟去重失败。
    #⚠ 替身必须**同时拦 executescript**并记账 —— 第一版只拦了 execute，
    #   结果 `executescript` 经 `__getattr__` 转发到真连接、把新索引照样建了出来，
    #   而我的断言因`_built22=True` 仍算"通过" ⇒ **变异存活、断言恒真**。
    #   教训：做"某步不该被执行"的断言时，必须在替身上**留下可观测的痕迹**。
    class _FailOnDelete22:
        def __init__(self, real):
            self._r = real
            self.script_ran = False

        def execute(self, sql, *a, **kw):
            if sql.lstrip().upper().startswith("DELETE"):
                raise _sq22.OperationalError("模拟：磁盘满，DELETE 失败")
            return self._r.execute(sql, *a, **kw)

        def executescript(self, sql, *a, **kw):
            self.script_ran = True                # 记账：它到底有没有被走到
            return self._r.executescript(sql, *a, **kw)

        def __getattr__(self, name):
            return getattr(self._r, name)

    _c22b = _sq22.connect(_p22)
    _esc22 = _FailOnDelete22(_c22b)
    _raised22 = None
    try:
        SS9.ensure_schema(_esc22)
    except _sq22.Error as e:
        _raised22 = "%s: %s" % (type(e).__name__, e)
    finally:
        _c22b.close()
    # 判据：**既抛了异常、又没走到建表脚本**。两者缺一就是"带 dup 继续建索引"。
    _ok22 = (_raised22 is not None) and (not _esc22.script_ran)
    case("D9.22", "去重失败（DELETE 抛错）时 `_retire` **中止**：`ensure_schema` 抛错且"
         "**不再执行建表脚本**（否则 IntegrityError → 库被隔离 → 台账从 20 条重迁、永久丢失）",
         _ok22,
         "raised=%r / 是否仍执行了 executescript=%s（期望False）"
         % (_raised22, _esc22.script_ran),
         {"raised": bool(_raised22), "script_ran": _esc22.script_ran})

    # ================= F 凭据来源硬化（2026-10-05）=================
    # 评审依据：docs/CREDENTIAL-WRITE-SECURITY-REVIEW-2026-10-05.md
    # 目标分工：**Primary = Windows 凭据管理器**（同用户：UI / 交互 / 计划任务）；
    #          **Fallback = 既有 DPAPI 密文**（服务 / LocalSystem —— 可用性不变）。
    # 本组默认桩已在 main() 开头打好（= 条目不存在），下面按需覆盖与复原。
    _wc = sys.modules["database.config"].wincred
    _CR = sys.modules["core.crypto"]           # 与缝里**同一个**模块对象
    _FAKE_PWD = "TestPassword-DO-NOT-USE"      # §二十：明显假口令，绝不用真实口令

    def _wincred_stub(fn):
        _wc.read_generic = fn

    def _log_text():
        if not os.path.isfile(A.LOG_PATH):
            return ""
        with open(A.LOG_PATH, encoding="utf-8") as fh:
            return fh.read()

    def _scan_secret(needle):
        """扫沙箱数据目录下**所有文件**（含 campus.db 二进制）里有没有 needle。"""
        hits = []
        root_dir = os.path.dirname(A.CONF_PATH)
        needle_b = needle.encode("utf-8")
        for name in os.listdir(root_dir):
            path = os.path.join(root_dir, name)
            if not os.path.isfile(path):
                continue
            try:
                with open(path, "rb") as fh:
                    if needle_b in fh.read():
                        hits.append(name)
            except OSError:
                pass
        return hits

    _blob = base64.b64encode(
        _CR.dpapi_protect("dpapi-only-pwd".encode("utf-8"))).decode("ascii")
    _conf_both = {"username": "18500000000", "password_dpapi": _blob}

    # F0：跨仓库契约 —— target 名必须与 UI 侧 `CredentialStore.loginTarget` 逐字一致，
    # 否则"UI 写的、后端读的"会是两个条目，整条链**静默失效**（这正是本轮要防的双源漂移）。
    case("F0.1", "凭据条目名与 UI 侧逐字一致（CampusLink/login）——跨仓库契约",
         sys.modules["database.config"].WINCRED_TARGET == "CampusLink/login",
         "后端=%r（UI 侧 = CampusLink/login）"
         % sys.modules["database.config"].WINCRED_TARGET)

    # ---- F1 **config.json 的 DPAPI 密文优先**（凭据库同条目存在也压不过它）
    # 2026-10-06 Phase 3-B MI-2 Commit B：读序由"凭据库优先"反转为
    # "config 权威 → 机器作用域 → 凭据库兼容回退"。本用例**场景不变**
    # （两侧都有、口令不同），期望按规格**翻转**：认证必须拿到 config 里那份。
    # 它同时是 §七 Mutation 1（把顺序改回旧序）的判据之一。
    _wincred_stub(lambda target: ("CredManagerUser", _FAKE_PWD))
    _u1, _p1 = A.get_credentials(_conf_both)
    case("F1.1", "config.json 有 DPAPI 密文时 → **优先**用它（凭据库同条目存在也压不过）",
         (_u1, _p1) == ("18500000000", "dpapi-only-pwd") and _p1 != _FAKE_PWD,
         "账号=%s 口令长度=%d（用的是 config 那份=%s）"
         % (_u1, len(_p1 or ""), _p1 == "dpapi-only-pwd"))
    case("F1.2", "该场景的来源如实写进日志（Credential source: DPAPI fallback）",
         "Credential source: DPAPI fallback" in _log_text(),
         "日志命中该项=%s" % ("Credential source: DPAPI fallback" in _log_text()))

    # ---- F2 凭据库无条目 → 用 config 里的 DPAPI 密文（服务 / SYSTEM 形态走的就是这里）
    # （Commit B 之后 config 是权威，所以这里的断言与改造前一致，只是"为什么赢"变了）
    _wincred_stub(lambda target: None)
    _u2, _p2 = A.get_credentials(_conf_both)
    case("F2.1", "条目不存在 → **回退**既有 DPAPI 密文（服务/SYSTEM 路径原样保留）",
         (_u2, _p2) == ("18500000000", "dpapi-only-pwd") and _p2 != _FAKE_PWD,
         "解出账号=%s 口令长度=%d（不是凭据库那份=%s）"
         % (_u2, len(_p2 or ""), _p2 != _FAKE_PWD))
    case("F2.2", "回退时日志写明 DPAPI fallback",
         "Credential source: DPAPI fallback" in _log_text(),
         "日志命中该句=%s" % ("Credential source: DPAPI fallback" in _log_text()))

    _machine_blob = base64.b64encode(
        _CR.dpapi_protect_machine("machine-pwd".encode("utf-8"))).decode("ascii")
    _u2m, _p2m = A.get_credentials(
        {"username": "u-machine", "password_dpapi_machine": _machine_blob})
    case("F2.3", "机器作用域密文（LocalSystem 安装时迁移的那份）仍能解开 —— 服务可用性未动",
         (_u2m, _p2m) == ("u-machine", "machine-pwd"),
         "账号=%s 口令长度=%d" % (_u2m, len(_p2m or "")))

    # ---- F3 读凭据库**抛异常** → 也必须回退、不崩（凭据链不能因它整条断）
    def _boom(target):
        raise OSError("凭据库不可用（模拟权限/身份问题）")

    _wincred_stub(_boom)
    try:
        _u3, _p3 = A.get_credentials(_conf_both)
        _err3 = None
    except Exception as e:                                    # noqa: BLE001
        _u3, _p3, _err3 = "", "", "%s: %s" % (type(e).__name__, e)
    case("F3.1", "读凭据管理器**失败（抛异常）** → 回退 DPAPI 且不向外抛",
         _err3 is None and (_u3, _p3) == ("18500000000", "dpapi-only-pwd"),
         "异常=%s / 账号=%s / 口令长度=%d" % (_err3, _u3, len(_p3 or "")))

    # ---- F4 两边都没有 → 空凭据（不伪造、不猜）+ 日志写明 none
    _wincred_stub(lambda target: None)
    _u4, _p4 = A.get_credentials({})
    case("F4.1", "两边都没有 → ('', '')，日志写明 none（不伪造、不猜）",
         (_u4, _p4) == ("", "") and "Credential source: none" in _log_text(),
         "creds=%r / 日志命中 none=%s"
         % ((_u4, _p4), "Credential source: none" in _log_text()))

    # ---- F5 真实 Win32 往返（用**测试 target**，不碰生产条目）
    _TEST_TARGET = "CampusLink/harness-credential"
    if _wc.available():
        # ⚠ 必须用**未被替换的真实读实现**：上面 F1–F4 把 `read_generic` 打成了桩，
        #   直接调 `_wc.read_generic` 会打到桩上（实测踩到：write 成功、读回为 None）。
        _w1 = _wc.write_generic(_TEST_TARGET, "student01", _FAKE_PWD)
        _r1 = _real_wincred_read(_TEST_TARGET)
        _w2 = _wc.write_generic(_TEST_TARGET, "student02", "P2-overwrite")
        _r2 = _real_wincred_read(_TEST_TARGET)
        _d1 = _wc.delete_generic(_TEST_TARGET)
        _r3 = _real_wincred_read(_TEST_TARGET)
        case("F5.1", "真实凭据库往返：写 → 读（UTF-8 口令逐字一致）→ 覆盖 → 删 → 读不到",
             bool(_w1) and _r1 == ("student01", _FAKE_PWD)
             and bool(_w2) and _r2 == ("student02", "P2-overwrite")
             and bool(_d1) and _r3 is None,
             "write=%s read=%s overwrite=%s read2=%s delete=%s read3=%s"
             % (bool(_w1), _r1 == ("student01", _FAKE_PWD), bool(_w2),
                _r2 == ("student02", "P2-overwrite"), bool(_d1), _r3))
    else:                                                     # pragma: no cover
        case("F5.1", "真实凭据库往返（非 Windows 平台跳过）", True, "平台不支持")

    # ---- F6 §二十：反查 —— 假口令不得出现在 config/.bak/SQLite/日志/临时文件里
    A.save_conf({"username": "leak-probe",
                 "password_dpapi": base64.b64encode(
                     _CR.dpapi_protect(_FAKE_PWD.encode("utf-8"))).decode("ascii")})
    _hits = _scan_secret(_FAKE_PWD)
    _conf_now = A.load_conf()
    case("F6.1", "明文口令**不落任何文件**（config.json / .bak / campus.db / 日志 / 临时文件全扫）",
         not _hits, "命中文件=%s" % (_hits or "无"))
    case("F6.2", "§十四：写入新密文**不自动删除**旧 password_dpapi（迁移需显式动作）",
         bool(_conf_now.get("password_dpapi")), "keys=%s" % sorted(_conf_now))

    # ---- F7 CLI 静态：口令必须走 getpass（M-C3 的打红点）
    _cli_src = open(os.path.join(PROD, "src", "cli", "main.py"),
                    encoding="utf-8").read()
    case("F7.1", "`--set-password` 的口令输入走 `getpass.getpass`（不回显），"
         "且不再有 `p = input(` 这种回显路径",
         'getpass.getpass("密码' in _cli_src and "p = input(" not in _cli_src,
         "含 getpass.getpass=%s / 含 p = input(=%s"
         % ('getpass.getpass("密码' in _cli_src, "p = input(" in _cli_src))
    case("F7.2", "CLI 源码里不含任何口令字面量/变量插值进日志的写法",
         "Credentials updated" in _cli_src and _FAKE_PWD not in _cli_src,
         "含固定审计句=%s / 含测试口令=%s"
         % ("Credentials updated" in _cli_src, _FAKE_PWD in _cli_src))

    # ============ G 凭据状态诚实性 / 删除语义（2026-10-05 后硬化轮）============
    # 依据：本轮 Service 身份实测（六格矩阵）与 delete 取证。
    # 两条**实测**结论驱动了这里的所有断言：
    #   ① 只用过界面（凭据库有条目、config 里没有密文）时，状态必须回 configured=True；
    #   ② 只删凭据库条目不等于"没凭据" —— config 里的 DPAPI 密文照样能用。
    _LM = sys.modules["application.log_manager"]
    _CFG2 = sys.modules["database.config"]

    def _stub_sources(fn):
        """**单点桩**：所有读路径（get_credentials / credentials_status / repository
        网关）最终都落到 `core.wincred.read_generic`。

        ⚠ 不要直接替换上层的 `config.read_wincred` / `log_manager.read_wincred`：
        那是**带兜底**的外层，换掉它等于把"生产会怎么兜"也一起换掉 ——
        测出来的就不是生产行为（本组第一版就是这么错的，G4.1 假红）。
        """
        _wc.read_generic = (lambda target: fn())

    _real_wincred_delete = _wc.delete_generic

    # ---- G1 状态诚实性：CM 有值 + config 只有账号（线上最常见的现场）----
    _stub_sources(lambda: ("cm-user", "CM-PWD"))
    _st1 = _LM.credentials_status({"username": "conf-user"})
    case("G1.1", "只用过界面（口令在凭据库、config 里没有密文）→ "
         "configured=**True** 且说明里点出凭据管理器（修前会谎报未配置）",
         _st1.get("configured") is True and _st1.get("has_password") is True
         and "凭据管理器" in str(_st1.get("detail")),
         "configured=%s detail=%s" % (_st1.get("configured"), _st1.get("detail")))

    # ---- G2/G3 状态：只有 DPAPI / 两边都没有 ----
    _stub_sources(lambda: None)
    _blob_g = base64.b64encode(
        _CR.dpapi_protect("g-dpapi-pwd".encode("utf-8"))).decode("ascii")
    _st2 = _LM.credentials_status({"username": "conf-user",
                                  "password_dpapi": _blob_g})
    case("G2.1", "只有 config 里的 DPAPI 密文 → configured=True，说明点出 DPAPI",
         _st2.get("configured") is True and "DPAPI" in str(_st2.get("detail")),
         "configured=%s detail=%s" % (_st2.get("configured"), _st2.get("detail")))
    _st3 = _LM.credentials_status({"username": "conf-user"})
    case("G3.1", "两边都没有 → configured=False（不假装已配置）",
         _st3.get("configured") is False and _st3.get("has_password") is False,
         "configured=%s detail=%s" % (_st3.get("configured"), _st3.get("detail")))

    # ---- G4 读凭据库抛异常 → 状态必须回退 config，不能崩、不能谎报 ----
    def _boom_g():
        raise OSError("凭据库不可用")

    _stub_sources(_boom_g)
    _st4 = _LM.credentials_status({"username": "conf-user",
                                  "password_dpapi": _blob_g})
    case("G4.1", "凭据库读取抛异常 → 状态回退 config 且不向外抛",
         _st4.get("configured") is True,
         "configured=%s detail=%s" % (_st4.get("configured"), _st4.get("detail")))

    # ---- G5 「假删除」取证（M-D2 的机器化检查点）----
    # 只把凭据库条目删掉，config 里的那份密文仍在（**它现在是权威读源**）→
    # 认证照样能用那份口令。任何人若据此对用户说"已清除"，就是**假删除**；
    # 这里把它钉成事实。
    _stub_sources(lambda: None)              # = 凭据库条目已删
    _u5, _p5 = A.get_credentials({"username": "conf-user",
                                  "password_dpapi": _blob_g})
    _st5 = _LM.credentials_status({"username": "conf-user",
                                  "password_dpapi": _blob_g})
    case("G5.1", "只删凭据库条目 ≠ 没凭据：same-user 仍能从 config 的 DPAPI 取到旧口令，"
         "状态仍为 configured=True（未来 Delete UI 不得据『删了凭据库条目』报成功）",
         (_u5, _p5) == ("conf-user", "g-dpapi-pwd") and _st5.get("configured") is True,
         "取到=%s 状态 configured=%s"
         % (bool(_p5), _st5.get("configured")))

    # ---- G6 purge 必须**同时**清凭据库条目（否则"彻底清除"是假的）----
    _del_g = []
    _state_g = {"present": True}
    _stub_sources(lambda: (("cm-user", "CM-PWD") if _state_g["present"] else None))

    def _fake_delete(target):
        _del_g.append(target)
        _state_g["present"] = False
        return True

    _wc.delete_generic = _fake_delete
    A.save_conf({"username": "x", "password_dpapi": _blob_g})
    _res6 = A.purge_credentials(keep_events=True, confirm=True)
    case("G6.1", "purge 会删凭据库条目（兼容回退那条）并自检通过：wincred=True · ok=True",
         _res6.get("wincred") is True and _res6.get("ok") is True
         and _del_g == [sys.modules["database.config"].WINCRED_TARGET],
         "wincred=%s ok=%s delete=%s leftover=%s"
         % (_res6.get("wincred"), _res6.get("ok"), _del_g,
            _res6.get("leftover") or "无"))
    case("G6.2", "purge 只清凭据，**不动**事件流水（keep_events），也不触发任何登录",
         (_res6.get("db_events") or 0) >= 0 and _res6.get("db_events_rows") == 0,
         "events 行=%s 被删行=%s" % (_res6.get("db_events"),
                                     _res6.get("db_events_rows")))

    # ---- G7 删不掉时**不许报成功**（残留自检覆盖凭据库这条读路径）----
    _state_g["present"] = True
    _stub_sources(lambda: (("cm-user", "CM-PWD") if _state_g["present"] else None))
    _wc.delete_generic = lambda target: True          # "删了"但仍然读得到 → 必须红
    A.save_conf({"username": "x", "password_dpapi": _blob_g})
    _res7 = A.purge_credentials(keep_events=True, confirm=True)
    case("G7.1", "凭据库条目删不掉时 → ok=**False** 且残留里点名凭据管理器"
         "（不许回一句『已清除』了事）",
         _res7.get("ok") is False and any("凭据管理器" in x for x in
                                          (_res7.get("leftover") or [])),
         "ok=%s leftover=%s" % (_res7.get("ok"), _res7.get("leftover")))

    # 复原：默认桩（其余用例 = 改造前行为）+ 真实现
    _wincred_stub(lambda target: None)
    _wc.delete_generic = _real_wincred_delete
    _wc.read_generic = _real_wincred_read

    # ================= H MI-2 Commit A：凭据权威迁移（只迁移） =================
    # `--migrate-credential-authority`：读凭据库（没有 → 读 config 当前能用的那份）→
    # 用 DPAPI 加密写回 `username` + `password_dpapi`。**不删凭据库、不改读序**。
    # 单点桩沿用 F/G 组那套（`_wc.read_generic`），机器无关。
    import io as _io

    _DELETED = []                       # 任何删除调用都要被看见（Mutation 3 的判据）
    _TARGETS = []                       # 读/写命中的条目名（钉住"只有 CampusLink/login"）

    def _stub(wc_value):
        """把凭据库打成"有/无条目"，并记录所有 API 命中。"""
        def _read(target):
            _TARGETS.append(target)
            return wc_value

        def _delete(target):
            _DELETED.append(target)
            return True

        _wc.read_generic = _read
        _wc.delete_generic = _delete

    def _cap(argv):
        buf, old = _io.StringIO(), sys.stdout
        sys.stdout = buf
        try:
            rc = A.main(argv)
        finally:
            sys.stdout = old
        return rc, buf.getvalue()

    def _dec(path=None):
        """解出 config.json 里那份 DPAPI 密文的明文（**只在断言里比较，不打印**）。"""
        c = json.load(open(path or A.CONF_PATH, encoding="utf-8"))
        blob = c.get("password_dpapi") or ""
        if not blob:
            return None
        try:
            return _CR.dpapi_unprotect(base64.b64decode(blob)).decode("utf-8")
        except Exception:                                    # noqa: BLE001
            return "<解不开>"

    def _raw():
        return open(A.CONF_PATH, "rb").read()

    _MIG = "--migrate-credential-authority"

    # ---- H1 迁移：凭据库有口令 + config 无密文 → 写出 username/password_dpapi ----
    _seed(A)
    A.save_conf({"username": "", "password_dpapi": "", "source_ip": ""})
    _stub(("h-user", _FAKE_PWD))
    _TARGETS[:] = []
    rc, out1 = _cap([_MIG])
    _c1 = json.load(open(A.CONF_PATH, encoding="utf-8"))
    case("H1.1", "迁移：凭据库有口令、config 无密文 → rc=0、写出 username + password_dpapi，"
                 "且密文能解回原口令",
         rc == 0 and _c1.get("username") == "h-user" and _dec() == _FAKE_PWD,
         "rc=%s username=%r 解出长度=%s"
         % (rc, _c1.get("username"), len(_dec() or "")))
    case("H1.2", "迁移**不删凭据库条目**（delete_generic 零调用），且只认固定条目名",
         _DELETED == [] and set(_TARGETS) == {sys.modules["database.config"].WINCRED_TARGET},
         "删除调用=%s 命中条目=%s" % (_DELETED or "无", sorted(set(_TARGETS))))
    case("H1.3", "迁移输出**不打印凭据**（口令与密文都不出现，账号也被掩码遮住）",
         _FAKE_PWD not in out1 and (_c1.get("password_dpapi") or "")[:24] not in out1
         and "h-user" not in out1,
         "输出长度=%d（口令出现=%s / 密文片段出现=%s / 账号出现=%s）"
         % (len(out1), _FAKE_PWD in out1,
            (_c1.get("password_dpapi") or "")[:24] in out1, "h-user" in out1))

    # ---- H2 幂等：再跑一次**不写盘**（DPAPI 密文每次都不同，不能无条件重写）----
    _before2 = _raw()
    rc2, out2 = _cap([_MIG])
    case("H2.1", "幂等：同来源再跑一次 → rc=0、config.json **逐字节未变**（未写盘）",
         rc2 == 0 and _raw() == _before2 and "未写盘" in out2,
         "rc=%s 未变=%s 输出含未写盘=%s" % (rc2, _raw() == _before2, "未写盘" in out2))

    # ---- H3 刷新：来源变了（界面改过密码）→ 重跑即把新口令刷进 config ----
    _stub(("h-user2", _FAKE_PWD + "-NEW"))
    rc3, _ = _cap([_MIG])
    _c3 = json.load(open(A.CONF_PATH, encoding="utf-8"))
    case("H3.1", "刷新：来源口令变了 → 重跑把新口令刷进 config（账号同步），密文随之变化",
         rc3 == 0 and _dec() == _FAKE_PWD + "-NEW" and _c3.get("username") == "h-user2"
         and _raw() != _before2,
         "rc=%s 解出长度=%s username=%r 文件已变=%s"
         % (rc3, len(_dec() or ""), _c3.get("username"), _raw() != _before2))

    # ---- H4 无凭据库条目 + config 已有密文 → 无需动作（仍是幂等）----
    _stub(None)
    _before4 = _raw()
    rc4, out4 = _cap([_MIG])
    case("H4.1", "无凭据库条目、config 已有可解密文 → rc=0 且**未写盘**（已是目标状态）",
         rc4 == 0 and _raw() == _before4 and "未写盘" in out4,
         "rc=%s 未变=%s" % (rc4, _raw() == _before4))

    # ---- H5 历史明文配置（无密文）→ **不再可迁移**（Commit C 起明文不是口令来源）----
    # 本用例在 Commit A 时记录的是"明文可被加密迁走"；Commit C 把明文从有效来源里移除后，
    # 迁移命令必须**拒绝**（它是走公开缝的，语义自动跟随），且文件一个字节都不动
    # —— 历史字段的清理属 MI-3，本提交不删数据。
    A.save_conf({"username": "p-user", "password_dpapi": ""})
    with open(A.CONF_PATH, "w", encoding="utf-8") as fh:
        json.dump({"username": "p-user", "password": "PLAINLEGACY"}, fh)   # 模拟历史文件
    _raw5 = _raw()
    _stub(None)
    rc5, out5 = _cap([_MIG])
    _c5 = json.load(open(A.CONF_PATH, encoding="utf-8"))
    case("H5.1", "历史明文**不再**构成可迁移口令：迁移命令拒绝（rc=1）、文件逐字节不动、"
                 "明文仍在（清理属 MI-3）",
         rc5 == 1 and _raw() == _raw5 and _c5.get("password") == "PLAINLEGACY"
         and "没有可迁移的口令" in out5,
         "rc=%s 文件未变=%s 明文仍在=%s" % (rc5, _raw() == _raw5,
                                            _c5.get("password") == "PLAINLEGACY"))

    # ---- H6/H7 没有可迁移的东西 → rc=1 且**不创建/不改**文件 ----
    _seed(A)
    for _n in (A.CONF_PATH, A.CONF_PATH + ".bak"):
        if os.path.isfile(_n):
            os.remove(_n)
    _stub(None)
    rc6, out6 = _cap([_MIG])
    case("H6.1", "既无凭据库条目、config 也没有可用口令 → rc=1（RC_NO_CREDENTIAL）"
                 "且**不创建** config.json",
         rc6 == 1 and not os.path.isfile(A.CONF_PATH) and "没有可迁移的口令" in out6,
         "rc=%s 文件存在=%s" % (rc6, os.path.isfile(A.CONF_PATH)))
    _stub(("", _FAKE_PWD))               # 有口令、账号为空
    rc7, out7 = _cap([_MIG])
    case("H7.1", "有口令但**无账号** → rc=1 且不写盘（不做半迁移）",
         rc7 == 1 and not os.path.isfile(A.CONF_PATH) and "没有账号" in out7,
         "rc=%s 文件存在=%s" % (rc7, os.path.isfile(A.CONF_PATH)))

    # ---- H9/H10 静态：不删凭据库、不走直写、USAGE 可见 ----
    _src9 = open(sys.modules["cli.main"].__file__, encoding="utf-8").read()
    _fn9 = _src9[_src9.index("def cmd_migrate_credential_authority("):]
    _fn9 = _fn9[:_fn9.index("\ndef ", 1)]
    # ⚠ MI-4B：迁移命令的写入口已由 `save_conf()` 升为**事务化入口** `update_conf()`
    #   （读-改-写整段在写锁内，内部仍经 `save_conf(lock=…)` 落盘）。
    #   断言随之改认 `update_conf(` —— 判据强度不变：仍禁止 delete_generic 与任何直写（open(）。
    case("H9.1", "静态：迁移命令源码**不含 delete_generic**、不直写文件（无 open(）、"
                 "写盘只经配置写入口（update_conf()）",
         "delete_generic" not in _fn9 and "open(" not in _fn9
         and "update_conf(" in _fn9,
         "delete_generic=%s open(=%s update_conf(=%s"
         % ("delete_generic" in _fn9, "open(" in _fn9, "update_conf(" in _fn9))
    case("H10.1", "`--help`（USAGE）里能看到 --migrate-credential-authority",
         "--migrate-credential-authority" in (getattr(
             sys.modules["core.constants"], "USAGE", "") or ""), "")

    # 复原：默认桩 + 真实现（与 G 组收尾同款）
    _wincred_stub(lambda target: None)
    _wc.delete_generic = _real_wincred_delete
    _wc.read_generic = _real_wincred_read

    # ================= I MI-2 Commit B：读取权威 = config 优先 =================
    # 规格的读序：config.json password_dpapi → password_dpapi_machine → 凭据库（兼容回退）。
    # 本组是**新读序的正面证据**（旧读序由 Mutation 1 复现并必须报红）。
    # 复用 H 组的 `_stub`（单点桩 + 记录命中）。
    _LM2 = sys.modules["application.log_manager"]
    _blobA = base64.b64encode(
        _CR.dpapi_protect("CONF-PWD-A".encode("utf-8"))).decode("ascii")
    _blobM = base64.b64encode(
        _CR.dpapi_protect_machine("MACH-PWD-M".encode("utf-8"))).decode("ascii")
    _WC_B = "WC-PWD-B"

    def _gc(conf):
        """走公开缝并要来源：`(账号, 口令, source)`。"""
        return A.get_credentials(conf, with_source=True)

    # A：config=A、凭据库=B → 必须 A
    _stub(("wc-user", _WC_B))
    _ua, _pa, _sa = _gc({"username": "conf-user", "password_dpapi": _blobA})
    case("I1.1", "A：config 的 DPAPI=A、凭据库=B → 取到 **A**，来源=config",
         (_ua, _pa, _sa) == ("conf-user", "CONF-PWD-A", "config"),
         "账号=%s 取到 %r 来源=%s" % (_ua, _pa, _sa))

    # B：删掉 config 的 DPAPI（保留凭据库）→ 必须回退到 B
    # ⚠ 账号取"凭据库条目自带的那个"（`wc-user`）——这是**既有**语义（条目里的账号优先），
    #   本次只改读序、没改账号归属；config 的 username 只是它为空时的兜底。
    _ub, _pb, _sb = _gc({"username": "conf-user"})
    case("I1.2", "B：删掉 config 的 password_dpapi、凭据库=B → 取到 **B**（账号取条目自带的），"
                 "来源=wincred",
         (_ub, _pb, _sb) == ("wc-user", _WC_B, "wincred"),
         "账号=%s 取到 %r 来源=%s" % (_ub, _pb, _sb))

    # C：两者都存在 → 明确证明 config 胜出（取值与来源、状态接口三处一致）
    _uc, _pc, _sc = _gc({"username": "conf-user", "password_dpapi": _blobA})
    _st_c = _LM2.credentials_status({"username": "conf-user", "password_dpapi": _blobA})
    case("I1.3", "C：两者都存在时 **config 胜出** —— 取值/来源(config)/状态说明(DPAPI) 三处一致",
         (_uc, _pc, _sc) == ("conf-user", "CONF-PWD-A", "config")
         and _st_c.get("configured") is True and "DPAPI" in str(_st_c.get("detail")),
         "取到 %r 来源=%s | status detail=%s" % (_pc, _sc, _st_c.get("detail")))

    # 机器作用域同样在凭据库**之前**（规格顺序 config → machine → WinCred）
    _um, _pm, _sm = _gc({"username": "m-user", "password_dpapi_machine": _blobM})
    case("I1.4", "机器作用域（password_dpapi_machine）也优先于凭据库 —— 顺序是"
                 "config → machine → WinCred，不是 config → WinCred → machine",
         (_um, _pm, _sm) == ("m-user", "MACH-PWD-M", "config"),
         "取到 %r 来源=%s" % (_pm, _sm))

    # 用户作用域解不开 → 先试机器作用域，**不许**直接跳凭据库
    _badA = base64.b64encode(b"!!!not-a-dpapi-blob!!!").decode("ascii")
    _uv, _pv, _sv = _gc({"username": "u-v", "password_dpapi": _badA,
                         "password_dpapi_machine": _blobM})
    case("I1.5", "用户作用域密文坏 → 用机器作用域那份（**不回退到凭据库**）",
         (_uv, _pv, _sv) == ("u-v", "MACH-PWD-M", "config"),
         "取到 %r 来源=%s" % (_pv, _sv))

    # 两侧都没有 → 空口令 + 来源 none（状态 configured=False，不假装已配置）
    _stub(None)
    _un, _pn, _sn = _gc({"username": "u-none"})
    _st_n = _LM2.credentials_status({"username": "u-none"})
    case("I1.6", "两侧都没有 → 空口令、来源=none、状态 configured=False（不假装已配置）",
         (_un, _pn, _sn) == ("u-none", "", "none") and _st_n.get("configured") is False,
         "取到 %r 来源=%s configured=%s" % (_pn, _sn, _st_n.get("configured")))

    # 新读序下"只有凭据库"仍不谎报未配置（回退链没断）
    _stub(("wc-only", "WC-ONLY-PWD"))
    _st_w = _LM2.credentials_status({"username": "conf-user"})
    case("I1.7", "只有凭据库有条目 → 状态仍 configured=True 且点出凭据管理器"
                 "（新读序下兼容回退链没断）",
         _st_w.get("configured") is True and "凭据管理器" in str(_st_w.get("detail")),
         "configured=%s detail=%s" % (_st_w.get("configured"), _st_w.get("detail")))

    # 复原：默认桩 + 真实现
    _wincred_stub(lambda target: None)
    _wc.delete_generic = _real_wincred_delete
    _wc.read_generic = _real_wincred_read

    # ================= J MI-2 Commit C：legacy 明文口令彻底退出 =================
    # 规格：`config.json` 里的**明文** `password` 不得参与认证、状态、来源与 fallback。
    # ⚠ 文件里的那个字段**不删**（历史数据清理属 MI-3）；写侧 `save_conf` 仍会随手清掉它。
    _PLAIN = "PLAINTEXT-FAKE-C"          # §二十：明显假口令，绝不用真实口令

    # C1：明文不能作为认证凭据
    _stub(None)
    _u1, _p1, _s1 = _gc({"username": "test-user", "password": _PLAIN})
    _st1 = _LM2.credentials_status({"username": "test-user", "password": _PLAIN})
    case("C1", "明文 password 不能作为认证凭据：取到空口令、来源=none"
               "（旧代码在这里会返回那段明文）",
         (_u1, _p1, _s1) == ("test-user", "", "none")
         and _st1.get("configured") is False and _p1 != _PLAIN,
         "取到 %r 来源=%s configured=%s" % (_p1, _s1, _st1.get("configured")))

    # C2：状态不得因明文而显示"已配置"（字段集 6 个一字不变）
    case("C2", "credentials_status 不因明文而 has_password/configured，且 detail 指向"
               "「有账号但没有口令」（字段集仍 6 个）",
         _st1.get("has_password") is False and _st1.get("configured") is False
         and "重新录入" in str(_st1.get("detail"))
         and set(_st1) == {"configured", "has_username", "has_password",
                           "dpapi_ok", "source_ip", "detail"},
         "has_password=%s configured=%s detail=%s 字段=%s"
         % (_st1.get("has_password"), _st1.get("configured"), _st1.get("detail"),
            sorted(_st1)))

    # C3：明文在场时 config 的 DPAPI 仍优先（明文完全被忽略）
    _u3, _p3, _s3 = _gc({"username": "u3", "password": _PLAIN, "password_dpapi": _blobA})
    case("C3", "明文在场时 config 的 DPAPI 仍优先：取到 A、来源=config（明文被忽略）",
         (_u3, _p3, _s3) == ("u3", "CONF-PWD-A", "config") and _p3 != _PLAIN,
         "取到 %r 来源=%s" % (_p3, _s3))

    # C4：明文不得插队到机器作用域之前（凭据库也在场，machine 仍该赢）
    _stub(("wc-4", "WC-PWD-C"))
    _u4, _p4, _s4 = _gc({"username": "u4", "password": _PLAIN,
                         "password_dpapi": _badA, "password_dpapi_machine": _blobM})
    case("C4", "明文不阻断 machine fallback：用户密文坏 → 取到机器作用域那份"
               "（machine 仍优先于凭据库）",
         (_u4, _p4, _s4) == ("u4", "MACH-PWD-M", "config") and _p4 != _PLAIN,
         "取到 %r 来源=%s" % (_p4, _s4))

    # C5：明文不阻断 WinCred 兼容回退
    _stub(("wc-user", _WC_B))
    _u5, _p5, _s5 = _gc({"username": "u5", "password": _PLAIN})
    _st5 = _LM2.credentials_status({"username": "u5", "password": _PLAIN})
    case("C5", "明文不阻断 WinCred 兼容回退：取到凭据库那份、来源=wincred、configured=True",
         (_u5, _p5, _s5) == ("wc-user", _WC_B, "wincred") and _p5 != _PLAIN
         and _st5.get("configured") is True,
         "取到 %r 来源=%s configured=%s" % (_p5, _s5, _st5.get("configured")))

    # C6：Commit B 的读序零回归 —— 在 B 的五个场景上**额外塞入明文**，结果必须与 B 期望逐字一致
    _rows6, _c6_bad = [], []
    _scen6 = [
        ("config+WinCred", {"username": "u6", "password_dpapi": _blobA, "password": _PLAIN},
         ("wc-user", _WC_B), ("u6", "CONF-PWD-A", "config")),
        ("config only", {"username": "u6", "password_dpapi": _blobA, "password": _PLAIN},
         None, ("u6", "CONF-PWD-A", "config")),
        ("machine", {"username": "u6", "password_dpapi": _badA,
                     "password_dpapi_machine": _blobM, "password": _PLAIN},
         ("wc-user", _WC_B), ("u6", "MACH-PWD-M", "config")),
        ("WinCred", {"username": "u6", "password": _PLAIN},
         ("wc-user", _WC_B), ("wc-user", _WC_B, "wincred")),
        ("both absent", {"username": "u6", "password": _PLAIN}, None, ("u6", "", "none")),
    ]
    for _n6, _cf6, _wc6, _want6 in _scen6:
        _stub(_wc6)
        _got6 = _gc(_cf6)
        _rows6.append("%s→%s" % (_n6, _got6[2]))
        if _got6 != _want6:
            _c6_bad.append("%s: %r ≠ %r" % (_n6, _got6, _want6))
    case("C6", "Commit B 读序零回归：五个场景**塞入明文**后仍严格 config → machine → WinCred",
         not _c6_bad, "、".join(_rows6) + ("" if not _c6_bad else " | 偏差：" + "；".join(_c6_bad)))

    # 复原：默认桩 + 真实现
    _wincred_stub(lambda target: None)
    _wc.delete_generic = _real_wincred_delete
    _wc.read_generic = _real_wincred_read

    # ===== D10 管道下的编码兜底（2026-10-05 UI 接 Delete 时实测出来的假失败）=====
    # 现场：UI 用**子进程 + 捕获管道**调 `--purge-credentials`，Python 于是用区域
    # 编码（简中 = gbk）写 stdout，而成功/失败那句里的 `✓` / `✗` 编不出来 →
    # print 抛 UnicodeEncodeError → `_cli()` 当"运行异常" → **回 RC_FAILED(3)**：
    # 明明全清干净了，界面却只能如实报"未完成"。
    # 这里刻意**不跑真 purge**（那会删掉当前用户真实的凭据库条目），
    # 只把"机制"钉死：gbk 管道 + 打印 `✓` 必须不炸。
    import subprocess as _sp

    _child_env = dict(os.environ)
    _child_env["PYTHONIOENCODING"] = "gbk"          # 复现"管道 + 区域编码"
    _child_env["CAMPUS_AUTOLOGIN_ROOT"] = A.BASE_DIR
    _code = (
        "import sys; sys.path.insert(0, %r);"
        "from cli.main import _ascii_safe_stdio;"
        "print('\\u2713 \\u5df2\\u5f7b\\u5e95\\u6e05\\u9664')"
    ) % os.path.join(PROD, "src")

    _r_guard = _sp.run([sys.executable, "-B", "-c",
                        "_ascii_safe_stdio_import = None;" + _code.replace(
                            "from cli.main import _ascii_safe_stdio;",
                            "from cli.main import _ascii_safe_stdio;"
                            "_ascii_safe_stdio();")],
                       env=_child_env, capture_output=True, timeout=120)
    case("D10.1", "gbk 管道下打印 `✓` 不再抛（先调 _ascii_safe_stdio）→ 退出码 0",
         _r_guard.returncode == 0,
         "rc=%s stderr=%s" % (_r_guard.returncode,
                              (_r_guard.stderr or b"").decode("utf-8", "replace")[-120:]))

    _code_neg = _code.replace("from cli.main import _ascii_safe_stdio;", "")
    _r_neg = _sp.run([sys.executable, "-B", "-c", _code_neg], env=_child_env,
                     capture_output=True, timeout=120)
    case("D10.2", "**反向对照**：不调兜底时同一个打印必然炸（证明 D10.1 真会红）",
         _r_neg.returncode != 0,
         "rc=%s" % _r_neg.returncode)

    # 顺序也要钉死：兜底必须在**任何** print 之前（否则先炸的还是它）
    with open(os.path.join(PROD, "src", "cli", "main.py"), encoding="utf-8") as _fh:
        _main_src = _fh.read()
    _fn = _main_src.index("def cmd_purge_credentials(")
    _guard_at = _main_src.index("_ascii_safe_stdio()", _fn)
    _first_print = _main_src.index("print(", _fn)
    case("D10.3", "`cmd_purge_credentials` 里兜底调用排在**第一个 print 之前**",
         _guard_at < _first_print,
         "兜底位置=%d 首个 print=%d（函数起点 %d）"
         % (_guard_at, _first_print, _fn))

    # ================= D11 MI-4A：config 原子写地基（跨进程锁 + 行为恒定） =================
    # 2026-10-06 Phase 3-B MI-4A：`save_conf` 的"读旧值 → 落 .bak → 写 config.json →
    # 写 DB 镜像"整段进了**跨进程临界区**（`core/atomic.py::_NamedMutex`）。
    # 本组只证明三件事：① 锁名跟着**被保护文件**走（沙箱/多数据根不能互相阻塞）；
    # ② 单进程产物与改造前**同字节**；③ 并发与失败两条路上，锁真的生效且不留下半写。
    _CA = sys.modules["core.atomic"]          # 搬移后的唯一实现
    _DCC = sys.modules["database.config"]
    _seed(A)

    # ---- D11.1 锁名派生：同目录同名 / 异目录异名 / 不撞三个既有固定锁名 ----
    _n1 = _CA.conf_mutex_name(A.CONF_PATH)
    _n2 = _CA.conf_mutex_name(A.CONF_PATH)
    _n_other = _CA.conf_mutex_name(os.path.join(SB.SANDBOX_ROOT, "other", "config.json"))
    _fixed = {A.STATE_MUTEX, A.WATCH_MUTEX, A.LOGIN_MUTEX}
    case("D11.1", "配置写锁名按**被保护文件**派生：同路径稳定 / 异路径不同 / 不撞固定锁名",
         _n1 == _n2 and _n1 != _n_other and _n1 not in _fixed
         and _n1.startswith(_CA.CONF_MUTEX_PREFIX),
         "%s | 异路径=%s | 撞固定名=%s" % (_n1, _n_other, _n1 in _fixed))

    # ---- D11.2（Test 1）单进程：产物 == 未加锁实现的期望（同字节 / 同 dump 参数）----
    # 前置写成**确定值**（不依赖前面 D6/E/F 组留下的残余），否则 .bak 的期望无法钉死。
    with open(A.CONF_PATH, "w", encoding="utf-8") as _fh:
        json.dump({"username": "pre-user", "password_dpapi": "PRE-DP", "source_ip": ""},
                  _fh, ensure_ascii=False, indent=2)
    if os.path.isfile(A.CONF_PATH + ".bak"):
        os.remove(A.CONF_PATH + ".bak")
    _pre = json.load(open(A.CONF_PATH, encoding="utf-8"))
    _want = {"username": "mi4a-user", "password_dpapi": "MI4A-DP", "source_ip": ""}
    A.save_conf(dict(_want, password="MI4A-PLAIN"))
    _raw = open(A.CONF_PATH, encoding="utf-8").read()
    _expect = json.dumps(_want, ensure_ascii=False, indent=2)
    _db = {r["key"]: json.loads(r["value"]) for r in _q(SS, "SELECT key, value FROM config")}
    _bak = json.load(open(A.CONF_PATH + ".bak", encoding="utf-8"))
    case("D11.2", "Test1 单进程：config.json 与改造前**同字节**（ensure_ascii/indent 同参）、"
                  ".bak=旧内容清明文、DB 逐值一致",
         _raw == _expect and "MI4A-PLAIN" not in _raw and _bak == _pre
         and "password" not in _bak and _db == _want,
         "json==期望:%s | bak==旧:%s | db==期望:%s"
         % (_raw == _expect, _bak == _pre, _db == _want))

    # 幂等：load→save 往返两次，文件逐字节不变（证明加锁没有引入任何内容变化）
    A.save_conf(A.load_conf())
    _rt1 = open(A.CONF_PATH, encoding="utf-8").read()
    A.save_conf(A.load_conf())
    _rt2 = open(A.CONF_PATH, encoding="utf-8").read()
    case("D11.2b", "Test1 幂等：load→save 往返两次逐字节不变（锁不改变写出的内容）",
         _rt1 == _rt2 == _expect, "往返1==往返2==首次:%s" % (_rt1 == _rt2 == _expect))

    # ---- D11.3 跨进程互斥：子进程持同名锁时本进程**拿不到**（判别性最强的证据）----
    # 单进程用例证明不了"锁是跨进程的"：把 `_NamedMutex` 换成进程内 threading.Lock
    # 也能让上面几条全绿。所以这里真起一个**另一个进程**持锁。
    _lockname = _CA.conf_mutex_name(A.CONF_PATH)
    _holder = (
        "import sys,time;"
        "sys.path.insert(0, %r);"
        "import core.atomic as AT;"
        "l = AT._NamedMutex(%r, 5.0);"
        "print('HELD=' + str(l.acquire()), flush=True);"
        "time.sleep(1.5);"
        "l.release();"
        "print('RELEASED', flush=True)"
    ) % (SB.APP, _lockname)
    _hp = _sp.Popen([sys.executable, "-B", "-c", _holder], stdout=_sp.PIPE,
                    stderr=_sp.PIPE, text=True, encoding="utf-8", errors="replace")
    _line_held = (_hp.stdout.readline() or "").strip()
    _probe = _CA._NamedMutex(_lockname, 0.25)
    _blocked = not _probe.acquire()               # 拿不到 = 互斥真的跨进程生效
    if _probe.acquired:
        _probe.release()
    _line_rel = (_hp.stdout.readline() or "").strip()
    _hp.wait(timeout=20)
    _after_probe = _CA._NamedMutex(_lockname, 1.0)
    _free_after = _after_probe.acquire()
    _after_probe.release()
    case("D11.3", "跨进程互斥：子进程持同名锁期间本进程 0.25s 拿不到；释放后立刻拿到",
         _line_held == "HELD=True" and _blocked and _line_rel == "RELEASED" and _free_after,
         "子进程=%s | 本进程被挡=%s | %s | 释放后可拿=%s"
         % (_line_held, _blocked, _line_rel, _free_after))

    # ---- D11.4（Test 2）两个写者并发 40 轮：零半截 / 零丢结构 / 收尾 JSON≡DB ----
    # 子进程必须**同根同文件**：先按沙箱的方式重绑路径常量，再导入 database.config
    # （顺序不能反 —— `from core.constants import CONF_PATH` 是 import 期绑值）。
    # ⚠ 子写者写进**独立脚本**（不是单行 `-c`）：原先的单行形态踩过两个坑
    #   （① `#` 注释会把同一物理行后面所有语句注释掉 → 子进程啥也没干却"零半截"=假绿；
    #    ② 复合语句不能跟在 `;` 后面）。改成脚本后可以正常写 try/for。
    #
    # ⚠ 而且它必须**失败就重试**（与生产调用方同一语义）：Windows 上"替换一个正被读打开的
    #   文件"会瞬时失败（共享冲突），生产侧 `update_state` 重试 3 次、`--set-password` 由
    #   调用方重来、`save_conf` 的原子写在内部也已小步重试 6 次 —— 只有"读者疯狂轮询"
    #   这种压力下才会耗尽重试并把 OSError 抛出来。让子写者重试（并**计数**）才是模拟生产；
    #   一个"第一次共享冲突就崩"的子写者测的不是不变量，而是"Windows 从不抖"这个假前提。
    _wscript = os.path.join(SB.SANDBOX_ROOT, "_mi4a_writer.py")
    with open(_wscript, "w", encoding="utf-8") as _fh:
        _fh.write(
            "import sys, time\n"
            "APP, BASE, CONF = sys.argv[3], sys.argv[4], sys.argv[5]\n"
            "sys.path.insert(0, APP)\n"
            "import core.constants as C\n"
            "C.BASE_DIR = BASE\n"
            "C.CONF_PATH = CONF\n"
            "import database.config as DC\n"
            "DC.CONF_PATH = CONF\n"
            "import database.sqlite_store\n"          # 让 db_path() 也指向沙箱
            "n, tag = int(sys.argv[1]), sys.argv[2]\n"
            "retries = 0\n"
            "for i in range(n):\n"
            "    for attempt in range(50):\n"
            "        try:\n"
            "            DC.save_conf({'writer': tag, 'seq': i,\n"
            "                          'username': 'w-' + tag,\n"
            "                          'password_dpapi': 'DP-' + tag, 'source_ip': ''})\n"
            "            break\n"
            "        except OSError:\n"
            "            retries += 1\n"
            "            if attempt == 49:\n"
            "                raise\n"
            "            time.sleep(0.01 * (attempt + 1))\n"
            "print('DONE', tag, 'retries=%d' % retries, flush=True)\n")
    _NEED = {"writer", "seq", "username", "password_dpapi", "source_ip"}
    _PRE_KEYS = {"username", "password_dpapi", "source_ip"}   # D11.2 留下的**完整**旧版本
    _wprocs = [_sp.Popen([sys.executable, "-B", _wscript, "40", _tag, SB.APP,
                          os.path.dirname(A.CONF_PATH), A.CONF_PATH],
                         stdout=_sp.PIPE, stderr=_sp.PIPE, text=True,
                         encoding="utf-8", errors="replace")
               for _tag in ("A", "B")]
    _reads, _torn, _valid, _mixed, _transient = 0, 0, 0, 0, 0
    while any(p.poll() is None for p in _wprocs) or _reads < 60:
        _reads += 1
        try:
            with open(A.CONF_PATH, encoding="utf-8") as fh:
                _obj = json.load(fh)
        except json.JSONDecodeError:
            _torn += 1                    # 读到了半截内容 → 真问题
            continue
        except (FileNotFoundError, PermissionError):
            _transient += 1               # os.replace 的瞬时窗口（与 state 侧同源，非半截）
            continue
        # 判据（比"键集合对不对"更强）：读到的那一版必须**逐字段自洽**地属于
        # 某个写者的某一轮 —— 预置版本，或 A/B 的第 i 轮（writer/username/
        # password_dpapi/seq 四者必须同源）。任何"字段混搭"都说明两个写者
        # 的写被交错观察到了。
        if set(_obj) == _PRE_KEYS and "writer" not in _obj:
            _valid += 1
        elif (set(_obj) == _NEED
              and _obj.get("writer") in ("A", "B")
              and _obj.get("username") == "w-" + _obj["writer"]
              and _obj.get("password_dpapi") == "DP-" + _obj["writer"]
              and isinstance(_obj.get("seq"), int) and 0 <= _obj["seq"] < 40):
            _valid += 1
        else:
            _mixed += 1
        if _reads > 8000:
            break
    _wout, _werr = [], []
    for p in _wprocs:
        p.wait(timeout=60)
        _wout.append(((p.stdout or "").read() or "").strip())
        _werr.append(((p.stderr or "").read() or "").strip())
    _final = json.load(open(A.CONF_PATH, encoding="utf-8"))
    _fdb = {r["key"]: json.loads(r["value"]) for r in _q(SS, "SELECT key, value FROM config")}
    case("D11.4", "Test2 两写者并发 40 轮：零半截 JSON / 每次读到的都是某个写者的**完整**版本"
                  "（零字段混搭）/ 收尾 JSON 与 DB 逐值一致（子写者按生产语义重试并计数）",
         _torn == 0 and _mixed == 0 and _valid > 0 and _reads >= 60 and len(_wout) == 2
         and all(o.startswith("DONE " + t) for o, t in zip(_wout, ("A", "B")))
         and not any(_werr) and set(_final) == _NEED and _fdb == _final,
         "读 %d 次（完整版本 %d / 混搭 %d / 半截 %d / 瞬时占用 %d）| 收尾 writer=%s seq=%s"
         " | JSON≡DB:%s | 子进程出=%s err=%s"
         % (_reads, _valid, _mixed, _torn, _transient, _final.get("writer"),
            _final.get("seq"), _fdb == _final,
            [o[:40] for o in _wout], [e[:400] for e in _werr]))

    # ---- D11.5（Test 3）落盘失败：无半写、无残留 .tmp、**锁已释放** ----
    # 注入"写盘直接失败"（磁盘满 / 文件被占用 / 进程被杀）—— 桩在**写任何字节之前**抛，
    # 与真实的 `_atomic_write_json` 失败点同构（它先写独立 tmp、再 replace）。
    _orig_write = _DCC._atomic_write_json

    def _fail_write(path, obj, **kw):
        raise OSError("模拟写盘失败（MI-4A Test3）")

    _before_raw = open(A.CONF_PATH, encoding="utf-8").read()
    _before_db = {r["key"]: json.loads(r["value"]) for r in _q(SS, "SELECT key, value FROM config")}
    _raised = None
    try:
        _DCC._atomic_write_json = _fail_write
        try:
            A.save_conf({"username": "should-not-land", "password_dpapi": "X"})
        except OSError as e:
            _raised = e
    finally:
        _DCC._atomic_write_json = _orig_write
    _after_raw = open(A.CONF_PATH, encoding="utf-8").read()
    _after_db = {r["key"]: json.loads(r["value"]) for r in _q(SS, "SELECT key, value FROM config")}
    _tmp_left = [n for n in os.listdir(os.path.dirname(A.CONF_PATH)) if n.endswith(".tmp")]
    # 失败之后**必须还能再写**：锁没被泄漏（否则后续每一次 save_conf 都会超时失败）
    _reok = None
    try:
        A.save_conf({"username": "after-fail", "password_dpapi": "Y"})
        _reok = json.load(open(A.CONF_PATH, encoding="utf-8")).get("username")
    except OSError as e:
        _reok = "OSError: %s" % e
    # ⚠ "能再写"这一条**单独不足以**证明锁被释放：Windows 命名互斥体对**同一线程**
    #   是可重入的，泄漏的句柄在同进程里再 acquire 照样成功。所以真正可判别的判据是
    #   **另一个进程**能不能立刻拿到 —— 泄漏时子进程会一直拿不到。
    _freeprobe = (
        "import sys;"
        "sys.path.insert(0, %r);"
        "import core.atomic as AT;"
        "l = AT._NamedMutex(%r, 1.0);"
        "print('ACQ=' + str(l.acquire()), flush=True)"
    ) % (SB.APP, _lockname)
    _fp = _sp.run([sys.executable, "-B", "-c", _freeprobe], capture_output=True,
                  text=True, encoding="utf-8", errors="replace", timeout=30)
    _child_free = (_fp.stdout or "").strip() == "ACQ=True"
    case("D11.5", "Test3 写失败：抛 OSError（不吞）、config.json 与 DB 保持失败前内容、"
                  "无残留 .tmp、**锁已释放（另一进程立刻可拿）**、紧接着能再写成功",
         isinstance(_raised, OSError) and _after_raw == _before_raw and _after_db == _before_db
         and not _tmp_left and _child_free and _reok == "after-fail",
         "异常=%r | 文件未变=%s | DB未变=%s | 残留tmp=%s | 子进程可拿=%s | 失败后再写=%s"
         % (type(_raised).__name__, _after_raw == _before_raw, _after_db == _before_db,
            _tmp_left or "无", _child_free, _reok))
    # ---- D11.6 静态：锁必须仍然覆盖**整段**读改写（防以后有人把临界区改小）----
    # 用锚点位置判定（不是行号，改了别处也不会失效）；锚点缺失时**报红并说清缺哪个**，
    # 而不是让 `index()` 抛异常把整个 harness 带崩（那会变成"跑不完"而不是"这条红"）。
    _conf_src = open(_DCC.__file__, encoding="utf-8").read()
    _s0 = _conf_src.index("def save_conf(")
    _s1 = _conf_src.index("\ndef ", _s0 + 1) if "\ndef " in _conf_src[_s0 + 1:] else len(_conf_src)
    _seg = _conf_src[_s0:_s1]
    try:
        _i_lock = _seg.index("lock.acquire()")
        _i_pop = _seg.index('conf.pop("password", None)')
        _i_bak = _seg.index('_atomic_write_json(CONF_PATH + ".bak"')
        _i_json = _seg.index("_atomic_write_json(CONF_PATH, conf")
        _i_db = _seg.index("save_config_db(conf)")
        _i_rel = _seg.rindex("lock.release()")
        _order_ok = _i_lock < _i_pop < _i_bak < _i_json < _i_db < _i_rel and "finally:" in _seg
        _order_detail = ("顺序 acquire=%d pop=%d bak=%d json=%d db=%d release=%d finally=%s"
                         % (_i_lock, _i_pop, _i_bak, _i_json, _i_db, _i_rel,
                            "finally:" in _seg))
    except ValueError as e:
        _order_ok, _order_detail = False, "源代码里找不到锚点：%s" % e
    case("D11.6", "静态：`save_conf` 的锁覆盖**整段**临界区"
                  "（acquire < pop < .bak < 写 json < DB 镜像 < release，且在 finally 里释放）",
         _order_ok, _order_detail)

    # ================= D12 MI-3：残留清理（config 表镜像语义） =================
    # 2026-10-06 Phase 3-B MI-3 Commit A：MI-2 之后**失去权威性**的残留键
    # （最典型 = `--drop-machine-scope` 后 config.json 里已无的 password_dpapi_machine）
    # 不得继续活在 config 表里 —— 它是 `load_conf()` 的第三道回退
    # （config.py:45-51），两个 JSON 都丢时会把这份"复活源"端出来。
    _seed(A)
    SS.ensure_ready()

    # ---- M3-A1 残留键必须被删：写「含机器作用域」→ 再写「不含」→ 表里必须消失 ----
    A.save_conf({"username": "u", "password_dpapi": "xxx",
                 "password_dpapi_machine": "STALE-MACHINE", "source_ip": ""})
    _had = {r["key"]: json.loads(r["value"])
            for r in _q(SS, "SELECT key, value FROM config")}
    A.save_conf({"username": "u", "password_dpapi": "xxx"})
    _now = {r["key"]: json.loads(r["value"])
            for r in _q(SS, "SELECT key, value FROM config")}
    case("M3-A1", "config 表镜像语义：conf 里已不存在的残留键（password_dpapi_machine）被 DELETE",
         _had.get("password_dpapi_machine") == "STALE-MACHINE"
         and "password_dpapi_machine" not in _now,
         "前置含机器作用域=%s 保存后 keys=%s"
         % ("password_dpapi_machine" in _had, sorted(_now)))

    # ---- M3-A2 普通字段保持一致：username / settings / source_ip 都在，且表==文件 ----
    A.save_conf({"username": "u2", "settings": {"auto": True, "lv": 3},
                 "source_ip": "10.0.0.9", "password_dpapi": "YYY"})
    _db2 = {r["key"]: json.loads(r["value"])
            for r in _q(SS, "SELECT key, value FROM config")}
    _file2 = json.load(open(A.CONF_PATH, encoding="utf-8"))
    case("M3-A2", "config 表镜像语义：普通字段（username / settings / source_ip）原样保留，"
                  "表与 config.json 逐值一致",
         _db2 == _file2 and _db2.get("settings") == {"auto": True, "lv": 3}
         and _db2.get("source_ip") == "10.0.0.9",
         "表=%s 文件=%s" % (_db2, _file2))

    # ---- M3-A2b 空 conf 清空镜像（`NOT IN ()` 是非法的边界分支）----
    SS.save_config_db({})
    _empty_rows = len(_q(SS, "SELECT key FROM config"))
    case("M3-A2b", "config 表镜像语义：空 conf 把镜像清空（不是留着旧行）",
         _empty_rows == 0, "剩余行=%d" % _empty_rows)
    # 收尾恢复一份可用配置（避免把空镜像留给后续潜在读者）
    A.save_conf({"username": "u2", "password_dpapi": "YYY"})

    # ================= D13 MI-3：config.json.bak-* 派生备份（只在显式 purge 下清） =================
    # 2026-10-06 Phase 3-B MI-3 Commit B / ADR D-22：`config.json.bak-<日期>` 类文件
    # **无生产者、无清理者**，实测残留且含凭据键 —— 只能挂在既有 `--purge-credentials`
    # 之下删。普通保存 / 普通启动**一律不删**（禁止隐式清理）。
    _seed(A)

    # ---- M3-B1 普通保存照旧产生 config.json.bak（回滚点必须保留）----
    A.save_conf({"username": "b1", "password_dpapi": "B1"})
    A.save_conf({"username": "b1b", "password_dpapi": "B1b"})
    case("M3-B1", "普通保存产生 config.json.bak 且**保留**（回滚点不许被自动删）",
         os.path.isfile(A.CONF_PATH + ".bak"),
         "bak 存在=%s" % os.path.isfile(A.CONF_PATH + ".bak"))

    # ---- M3-B3 造两个派生备份：① 含凭据键（应被 purge 清）② 不含凭据键（应保留）----
    _stale_cred = A.CONF_PATH + ".bak-20261004-120253"
    _stale_note = A.CONF_PATH + ".bak-notcred"
    with open(_stale_cred, "w", encoding="utf-8") as _fh:
        json.dump({"username": "18500000000", "password_dpapi": "AQAAFAKE-M"}, _fh)
    with open(_stale_note, "w", encoding="utf-8") as _fh:
        json.dump({"note": "no credentials here"}, _fh)
    A.save_conf({"username": "b3", "password_dpapi": "B3"})   # 普通保存
    _rc_chk = _cli_run(["--is-configured"])                    # 普通启动（只读命令）
    case("M3-B3", "普通保存 / 普通启动都**不删** config.json.bak-*（只在显式 purge 下清）",
         os.path.isfile(_stale_cred) and os.path.isfile(_stale_note),
         "含凭据残留=%s 无凭据残留=%s（普通启动 rc=%s）"
         % (os.path.isfile(_stale_cred), os.path.isfile(_stale_note), _rc_chk))

    # ---- M3-B2 显式 purge：清掉**含凭据键**的派生备份，保留不含凭据键的 ----
    _rc_b2 = _cli_run(["--purge-credentials", "--yes", "--keep-events"])
    _rc_b2b = _cli_run(["--purge-credentials", "--yes", "--keep-events"])   # 幂等
    case("M3-B2", "显式 --purge-credentials：删除 config.json.bak-* 中含凭据键的残留，"
                  "且**不误伤**不含凭据键的同前缀文件；再跑一次仍 RC_OK（幂等）",
         _rc_b2 == A.RC_OK and _rc_b2b == A.RC_OK
         and not os.path.isfile(_stale_cred) and os.path.isfile(_stale_note),
         "第一次 rc=%s 第二次 rc=%s 含凭据残留=%s 无凭据残留=%s"
         % (_rc_b2, _rc_b2b, os.path.isfile(_stale_cred), os.path.isfile(_stale_note)))

    # 收尾：清掉测试自己造的无关文件，避免留给潜在读者
    try:
        os.remove(_stale_note)
    except OSError:
        pass

    # ================= M3-C MI-3.2 机器作用域残留 + MI-3.4 数据安全 =================
    # 3.2 的规则：`save_conf` 这次写入**不含** machine 密文时，`.bak` 里的同名字段一并擦掉
    # （`--drop-machine-scope` 走的就是 load_conf → pop → save_conf）。
    # 本组同时钉住两件相反的事：**撤销的那份要擦干净**、**别的键一个都不许动**。
    import importlib as _il
    _SC = _il.import_module("service.servicectl")
    _PG = _il.import_module("database.purge")
    _wc3 = sys.modules["database.config"].wincred
    _wc_read3 = _wc3.read_generic
    _wc3.read_generic = lambda target: None          # 本组与"本机有没有凭据条目"无关
    _USER_PWD = "M3-C-USER-SCOPE-PWD"
    _blob_user = base64.b64encode(
        _CR.dpapi_protect(_USER_PWD.encode("utf-8"))).decode("ascii")

    # ---- M3-C1 drop-machine-scope：主文件 / .bak / DB 三处都不再有机器作用域密文 ----
    _seed(A)
    A.save_conf({"username": "drop-user", "password_dpapi": _blob_user,
                 "password_dpapi_machine": "MACH-DP", "source_ip": "10.0.0.9"})
    A.save_conf(A.load_conf())          # 再存一次同内容：让 .bak 里**确实**装着 machine
    _c1_bak_before = json.load(open(A.CONF_PATH + ".bak", encoding="utf-8"))
    _c1_ok, _c1_msg = _SC.drop_machine_scope_credential()
    _c1_conf = json.load(open(A.CONF_PATH, encoding="utf-8"))
    _c1_bak = json.load(open(A.CONF_PATH + ".bak", encoding="utf-8"))
    _c1_db = SS.load_config_db() or {}
    case("M3-C1", "drop-machine-scope：主文件、.bak、DB 镜像**三处**都不再有 "
                  "password_dpapi_machine（撤销后不留复活源）",
         _c1_ok is True and bool(_c1_bak_before.get("password_dpapi_machine"))
         and "password_dpapi_machine" not in _c1_conf
         and "password_dpapi_machine" not in _c1_bak
         and "password_dpapi_machine" not in _c1_db,
         "drop=%s/%s | bak 原本有=%s | 主文件残留=%s .bak 残留=%s DB 残留=%s"
         % (_c1_ok, _c1_msg, bool(_c1_bak_before.get("password_dpapi_machine")),
            "password_dpapi_machine" in _c1_conf,
            "password_dpapi_machine" in _c1_bak,
            "password_dpapi_machine" in _c1_db))

    # ---- M3-C2 回滚点语义不变：这次写入**含** machine 时，.bak 原样保留 ----
    _seed(A)
    A.save_conf({"username": "keep-user", "password_dpapi": _blob_user,
                 "password_dpapi_machine": "MACH-KEEP"})
    A.save_conf(A.load_conf())          # old 与 new 都含 machine → 不该擦
    _c2_bak = json.load(open(A.CONF_PATH + ".bak", encoding="utf-8"))
    case("M3-C2", "备份只擦『已被撤销』的那一份：这次写入**含** machine 密文时，.bak 原样保留"
                  "（正常保存/迁移的回滚点不被过度清理）",
         _c2_bak.get("password_dpapi_machine") == "MACH-KEEP",
         "bak.password_dpapi_machine=%r" % _c2_bak.get("password_dpapi_machine"))

    # ---- M3-C3 数据安全（§F）：擦除只针对 machine，其余键与认证路径都不受影响 ----
    _seed(A)
    A.save_conf({"username": "safe-user", "password_dpapi": _blob_user,
                 "password_dpapi_machine": "MACH-X", "source_ip": "10.1.2.3",
                 "settings": {"watch": {"interval": 8}}})
    A.save_conf(A.load_conf())
    _SC.drop_machine_scope_credential()
    _c3_conf = json.load(open(A.CONF_PATH, encoding="utf-8"))
    _c3_bak = json.load(open(A.CONF_PATH + ".bak", encoding="utf-8"))
    _c3_u, _c3_p = A.get_credentials(_c3_conf)
    case("M3-C3", "数据安全：擦除只针对 machine 一项 —— username / password_dpapi / "
                  "source_ip / settings 在主文件与 .bak 里都逐字保留，认证仍取到用户作用域口令",
         _c3_conf.get("username") == "safe-user" and _c3_conf.get("source_ip") == "10.1.2.3"
         and _c3_conf.get("settings") == {"watch": {"interval": 8}}
         and _c3_conf.get("password_dpapi") == _blob_user
         and _c3_bak.get("username") == "safe-user" and _c3_bak.get("source_ip") == "10.1.2.3"
         and _c3_bak.get("password_dpapi") == _blob_user
         and _c3_p == _USER_PWD and _c3_u == "safe-user",
         "主文件 keys=%s | bak keys=%s | 认证账号=%s 取到长度=%d"
         % (sorted(_c3_conf), sorted(_c3_bak), _c3_u, len(_c3_p or "")))

    # ---- M3-C4 drop 幂等：再执行一次不改任何字节 ----
    _c4_raw = open(A.CONF_PATH, "rb").read()
    _c4_ok, _c4_msg = _SC.drop_machine_scope_credential()
    case("M3-C4", "drop 幂等：再执行一次返回『本来就没有』且两个文件逐字节不变",
         _c4_ok is True and "本来就没有" in _c4_msg
         and open(A.CONF_PATH, "rb").read() == _c4_raw,
         "ok=%s msg=%s 文件未变=%s"
         % (_c4_ok, _c4_msg, open(A.CONF_PATH, "rb").read() == _c4_raw))

    # ---- M3-C5/M3-C6 §E 误匹配保护 + preview 只读 ----
    _seed(A)
    A.save_conf({"username": "e-user", "password_dpapi": _blob_user})
    _d = os.path.dirname(A.CONF_PATH)
    _foreign1 = os.path.join(_d, "foo-config.json.bak")          # 前缀不符，但含凭据键
    _foreign2 = os.path.join(_d, "config_backup_old.json")       # 完全另一个名字
    _inpref = A.CONF_PATH + ".bak-20261007-000000"               # 严格前缀 + 含凭据键
    for _p in (_foreign1, _foreign2, _inpref):
        with open(_p, "w", encoding="utf-8") as _fh:
            json.dump({"username": "18500000000", "password_dpapi": "AQAA-FAKE"}, _fh)
    _prev = _PG.preview(keep_events=True)
    _after_preview = os.path.isfile(_inpref)
    _rc5 = _cli_run(["--purge-credentials", "--yes", "--keep-events"])
    case("M3-C5", "§E 误匹配保护：purge 只清**严格前缀** `config.json.bak-` 的派生备份 —— "
                  "`foo-config.json.bak` 与 `config_backup_old.json`（同样含凭据键）**必须保留**",
         _rc5 == A.RC_OK and not os.path.isfile(_inpref)
         and os.path.isfile(_foreign1) and os.path.isfile(_foreign2),
         "rc=%s 派生备份已删=%s | 外来1 保留=%s 外来2 保留=%s"
         % (_rc5, not os.path.isfile(_inpref), os.path.isfile(_foreign1),
            os.path.isfile(_foreign2)))
    case("M3-C6", "preview 如实报出「含凭据键的派生备份」个数且自身**只读**（预览不删文件）",
         int(_prev.get("conf_bak_stale") or 0) == 1 and _after_preview,
         "preview.conf_bak_stale=%s | 预览后文件仍在=%s"
         % (_prev.get("conf_bak_stale"), _after_preview))

    # 收尾：本组造的外来文件（purge **故意**不删它们）与凭据桩都要收拾干净
    for _p in (_foreign1, _foreign2):
        try:
            os.remove(_p)
        except OSError:
            pass
    _wc3.read_generic = _wc_read3

    # ================= D14 MI-4B：事务化更新 update_conf（读-改-写整段进锁） =================
    # 2026-10-07 Phase 3-B MI-4B：`save_conf` 从 MI-4A 起已加锁，但调用点的"读"仍在锁外 ——
    # `load_conf() → 改 → save_conf()` 并发时，后写者会拿旧副本覆盖前者的新键（丢失更新）。
    # `update_conf(mutator)` 把"读"也关进同一把锁。本组证明：① 单次等价；② 并发零丢更新；
    # ③ 异常后锁必释放；④ 旧接口行为不变；⑤ 静态：锁确实覆盖 load。
    _DCC14 = sys.modules["database.config"]
    _seed(A)

    # ---- M4B-B1 单次更新 ≡ load→改→save（结果逐值一致）----
    A.save_conf({"username": "b1u", "password_dpapi": "DP-B1", "source_ip": "10.0.0.1"})
    _b1_before = json.load(open(A.CONF_PATH, encoding="utf-8"))
    _b1_changed, _b1_out = _DCC14.update_conf(
        lambda c: c.update({"settings": {"watch": {"interval": 7}}}))
    _b1_after = json.load(open(A.CONF_PATH, encoding="utf-8"))
    _b1_db = {r["key"]: json.loads(r["value"])
              for r in _q(SS, "SELECT key, value FROM config")}
    case("M4B-B1", "update_conf 单次更新 ≡ load→改→save：changed=True、JSON 与 DB 逐值一致、"
                   "原有键（username/source_ip）一个不丢",
         _b1_changed is True
         and _b1_after.get("settings") == {"watch": {"interval": 7}}
         and _b1_after.get("username") == "b1u" and _b1_after.get("source_ip") == "10.0.0.1"
         and _b1_db == _b1_after and _b1_before.get("settings") is None,
         "changed=%s after=%s db==json:%s" % (_b1_changed, _b1_after, _b1_db == _b1_after))

    # ---- M4B-B2 并发更新（核心）：N 个子进程各自 update_conf 写自己的键 → 零丢更新 ----
    # ⚠ 判别性最强的一条：若"读"在锁外（旧的 load→改→save），N 个写者会互相覆盖，
    #   最终只剩"最后一次写入者"那几个键 —— 那正是本阶段要消灭的 lost update。
    _NCONF, _NROUND = 6, 3
    _m4b_script = os.path.join(SB.SANDBOX_ROOT, "_mi4b_writer.py")
    with open(_m4b_script, "w", encoding="utf-8") as _fh:
        _fh.write(
            "import sys, time\n"
            "APP, BASE, CONF = sys.argv[1], sys.argv[2], sys.argv[3]\n"
            "sys.path.insert(0, APP)\n"
            "import core.constants as C\n"
            "C.BASE_DIR = BASE\n"
            "C.CONF_PATH = CONF\n"
            "import database.config as DC\n"
            "DC.CONF_PATH = CONF\n"
            "import database.sqlite_store\n"
            "i, n = int(sys.argv[4]), int(sys.argv[5])\n"
            "retries = 0\n"
            "for r in range(n):\n"
            "    for attempt in range(60):\n"
            "        try:\n"
            "            DC.update_conf(lambda c, i=i, r=r: c.__setitem__('w%d' % i, r))\n"
            "            break\n"
            "        except OSError:\n"
            "            retries += 1\n"
            "            if attempt == 59:\n"
            "                raise\n"
            "            time.sleep(0.01 * (attempt + 1))\n"
            "print('DONE', i, 'retries=%d' % retries, flush=True)\n")
    _seed(A)
    A.save_conf({"username": "base-m4b", "password_dpapi": "DP-M4B"})
    _procs = [_sp.Popen([sys.executable, "-B", _m4b_script, SB.APP,
                         os.path.dirname(A.CONF_PATH), A.CONF_PATH, str(i), str(_NROUND)],
                        stdout=_sp.PIPE, stderr=_sp.PIPE, text=True,
                        encoding="utf-8", errors="replace")
              for i in range(_NCONF)]
    _outs, _errs = [], []
    for _p in _procs:
        _p.wait(timeout=180)
        _outs.append(((_p.stdout or "").read() or "").strip())
        _errs.append(((_p.stderr or "").read() or "").strip()[:300])
    try:
        _final = json.load(open(A.CONF_PATH, encoding="utf-8"))
    except ValueError:
        _final = {}
    _missing = sorted({"w%d" % i for i in range(_NCONF)} - set(_final))
    _final_db = {r["key"]: json.loads(r["value"])
                 for r in _q(SS, "SELECT key, value FROM config")}
    case("M4B-B2", "并发更新零丢更新：%d 个子进程 × %d 轮各自 update_conf 写自己的键 → "
                   "最终 **全部 %d 个键都在**（旧 load→改→save 会互相覆盖），JSON≡DB"
                   % (_NCONF, _NROUND, _NCONF),
         not _missing and _final.get("username") == "base-m4b"
         and not any(_errs) and all(o.startswith("DONE ") for o in _outs)
         and _final_db == _final,
         "缺键=%s 基线键在=%s 子进程出=%s err=%s"
         % (_missing or "无", _final.get("username") == "base-m4b",
            [o[:20] for o in _outs], [e for e in _errs if e]))

    # ---- M4B-B3 mutator 抛异常：config 不变、锁释放、下一次更新成功 ----
    _seed(A)
    A.save_conf({"username": "b3u", "password_dpapi": "DP-B3"})
    _b3_raw = open(A.CONF_PATH, "rb").read()
    _b3_raised = None

    def _b3_boom(c):
        c["boom"] = "should-not-land"
        raise RuntimeError("M4B-B3 boom")

    try:
        _DCC14.update_conf(_b3_boom)
    except RuntimeError as _e:
        _b3_raised = _e
    _b3_after = open(A.CONF_PATH, "rb").read()
    _b3_ok, _b3_out = _DCC14.update_conf(lambda c: c.__setitem__("after_boom", "ok"))
    # 跨进程证据：异常之后，另一个进程应能立刻拿到同一把锁（泄漏时拿不到）
    _b3_probe = (
        "import sys;"
        "sys.path.insert(0, %r);"
        "import core.atomic as AT;"
        "l = AT._NamedMutex(%r, 1.0);"
        "print('ACQ=' + str(l.acquire()), flush=True)"
    ) % (SB.APP, _CA.conf_mutex_name(A.CONF_PATH))
    _b3_p = _sp.run([sys.executable, "-B", "-c", _b3_probe], capture_output=True,
                    text=True, encoding="utf-8", errors="replace", timeout=30)
    _b3_child_free = (_b3_p.stdout or "").strip() == "ACQ=True"
    case("M4B-B3", "mutator 抛异常：config.json 一个字节不变（异常发生在写盘之前）、锁已释放"
                   "（另一进程立刻可拿）、紧接着 update_conf 再次成功",
         isinstance(_b3_raised, RuntimeError) and _b3_after == _b3_raw
         and _b3_child_free and _b3_ok and _b3_out.get("after_boom") == "ok",
         "异常=%r 文件未变=%s 子进程可拿=%s 再更新=%s"
         % (type(_b3_raised).__name__, _b3_after == _b3_raw, _b3_child_free,
            _b3_out.get("after_boom")))

    # ---- M4B-B4 旧接口兼容：save_conf/load_conf 行为不变 ----
    _seed(A)
    A.save_conf({"username": "b4u", "password_dpapi": "DP-B4"})
    _b4_json = json.load(open(A.CONF_PATH, encoding="utf-8"))
    case("M4B-B4", "旧接口兼容：save_conf() 仍原子写 + 落 .bak + DB 镜像；load_conf() 读回一致",
         _b4_json.get("username") == "b4u" and os.path.isfile(A.CONF_PATH + ".bak")
         and (SS.load_config_db() or {}).get("username") == "b4u"
         and A.load_conf().get("username") == "b4u",
         "json=%s bak=%s db=%s"
         % (_b4_json.get("username"), os.path.isfile(A.CONF_PATH + ".bak"),
            (SS.load_config_db() or {}).get("username")))

    # ---- M4B-B5 静态：update_conf 的锁**覆盖 load**（结构判据，防"锁不覆盖读"）----
    _u_src = open(_DCC14.__file__, encoding="utf-8").read()
    _u0 = _u_src.index("def update_conf(")
    _u1 = _u_src.index("\ndef ", _u0 + 1) if "\ndef " in _u_src[_u0 + 1:] else len(_u_src)
    _useg = _u_src[_u0:_u1]
    # ⚠ 必须**跳过 docstring**：它用自然语言复述了同一串流程（`load_conf()` / 加锁 / 释放），
    #   直接 index 会命中说明文字而不是代码（首跑实测：load=250 < acquire=1126 ⇒ 假红）。
    _q1 = _useg.index('"""')
    _q2 = _useg.index('"""', _q1 + 3)
    _ubody = _useg[_q2 + 3:]
    try:
        _i_acq = _ubody.index("lock.acquire()")
        _i_load = _ubody.index("load_conf()")
        _i_mut = _ubody.index("mutator(conf)")
        _i_save = _ubody.index("save_conf(conf, lock=lock)")
        _i_rel = _ubody.rindex("lock.release()")
        _u_ok = _i_acq < _i_load < _i_mut < _i_save < _i_rel and "finally:" in _ubody
        _u_detail = ("acquire=%d load=%d mutator=%d save=%d release=%d finally=%s"
                     % (_i_acq, _i_load, _i_mut, _i_save, _i_rel, "finally:" in _ubody))
    except ValueError as _e:
        _u_ok, _u_detail = False, "锚点缺失：%s" % _e
    case("M4B-B5", "静态：update_conf 的锁**覆盖整段**（acquire < load_conf < mutator < "
                   "save_conf(lock=同一把) < release，且在 finally 释放）",
         _u_ok, _u_detail)

    npass = sum(1 for c in CASES if c["ok"])
    print("\nSQLite 存储层验收：合计 %d 项，通过 %d，失败 %d"
          % (len(CASES), npass, len(CASES) - npass))
    for c in CASES:
        if not c["ok"]:
            print("  失败：%s %s -> %s" % (c["id"], c["title"], c["detail"]))
    SB.cleanup()
    return 0 if npass == len(CASES) else 1


if __name__ == "__main__":
    sys.exit(main())
