# -*- coding: utf-8 -*-
"""认证主链路真实验收 `--live-verify` 的**离线**验收（Phase 0 的 0.1）。

分五组：

  L1 环节完整性   七个环节的标识与顺序；未执行的环节要被如实报告。
  L2 **不假装成功**（本套件的核心）环境不满足时**必须**判「未完成」，
                 绝不能因为"没看到失败"就写"全部通过"。
                 这条是实测当场抓到的 bug：初版只查有无失败环节，
                 于是「只跑了 2/7」被写成"七个环节全部通过"——
                 而那正是本模块最该防的事。**必须有回归用例钉死它。**
  L3 环境拒绝    非校园网 / 拿不到 wlanuserip 两种情形，
                 都要给出可执行的处置建议（不是只说"失败了"）。
  L4 产物落盘     evidence/live-verify.{json,txt} 原子写、结构完整、
                 verdict 与 rc 自洽（**incomplete 必须配 rc=4**）。
  L5 边界安全     产物写到临时目录不碰生产；口令**绝不出现在**产物里。

⚠ 本套件**不提交任何认证**：diagnose / check_online / do_login 全打桩。
打桩打在 **live_verify 模块自己的 __dict__** 上 —— 它用
`from core.campus import campus_ssid_state`，import 期把函数绑死了，
给源模块打桩**打不到**（项目铁律：转发层必须动态解析，否则测试假绿）。

真实验收要连回校园网跑 `--live-verify`（0.1 的另一半，由人来做）。

用法：.venv\\Scripts\\python.exe -B tests\\harness\\live_verify_unit.py
"""
import ast
import json
import os
import shutil
import sys
import tempfile

HARNESS = os.path.dirname(os.path.abspath(__file__))
PROD = os.path.dirname(os.path.dirname(HARNESS))
sys.path.insert(0, HARNESS)
sys.path.insert(0, os.path.join(PROD, "src"))

import sandbox_util as SB          # noqa: E402

CASES = []

#: live_verify **模块级**绑定的可桩名字（都是 `from X import f` 绑死的函数）。
#: ⚠ `load_conf` / `get_credentials` / `login` 不在此列 —— 它们在 `run_live_verify`
#:   **函数体内** import（凭据只在真跑时用，不值得拖慢每次 import），
#:   所以要打在 `database.config` / `application.login_manager` 上。
MODULE_STUBS = ("diagnose", "current_ssid", "local_ip", "campus_ssid_state",
                "campus_ssid_ok", "check_online", "resolve_portal", "do_login",
                "get_captcha_token", "get_captcha_image", "ocr_captcha",
                "load_state")


def case(cid, title, ok, detail=""):
    CASES.append({"id": cid, "title": title, "ok": bool(ok), "detail": str(detail)})
    print("[%s] %-6s %s\n        -> %s" % ("PASS" if ok else "FAIL", cid, title, detail))


class _Health(object):
    """diagnose() 的替身。字段名对齐 network/health.py::NetworkHealth。"""
    ip = "192.168.1.50"
    ssid = "CMCC-HOME-5G"           # 宿舍路由 —— 明确的"非校园网"
    dns_ok = https_ok = None
    wifi_state = "connected"
    verdict = "online"
    detail = ""


def main():
    tmp = tempfile.mkdtemp(prefix="calogin-liveverify-")
    guard = SB.prod_guard()
    try:
        return _run(tmp, guard)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _run(tmp, guard):
    from application import live_verify as LV
    from core import constants as C

    saved = {n: getattr(LV, n) for n in MODULE_STUBS}
    # 函数内 import 的那几个（打桩打在它们的**源模块**上，那里是普通属性）
    from application import login_manager as _LM
    from database import config as _DC
    lazy_saved = {("config", "load_conf"): _DC.load_conf,
                  ("config", "get_credentials"): _DC.get_credentials,
                  ("login_manager", "login"): _LM.login}
    submitted = []
    seq = {"n": 0}
    # 验证码取码的调用记录（**提到 install_stubs 外面**，供L4.6/L4.8 在桩装配之外断言）
    cap_calls = {"token": [], "image": []}

    def install_stubs(on_campus, online_seq, with_params=True):
        """把七个环节的取数全部打桩。on_campus 决定第②环节的判定。"""
        LV.diagnose = lambda source_ip=None: _Health()
        LV.current_ssid = lambda: _Health.ssid
        LV.local_ip = lambda: _Health.ip
        LV.campus_ssid_state = lambda ssid: (C.CAMPUS_ON if on_campus
                                             else C.CAMPUS_OFF)
        LV.campus_ssid_ok = lambda ssid: on_campus
        _DC.load_conf = lambda: {"username": "u", "password_dpapi": "x"}
        _DC.get_credentials = lambda conf: ("13800138000", "hunter2")
        _LM.login = lambda conf=None, src=None: 0
        LV.do_login = (lambda *a, **k: submitted.append(a)
                       or ("认证成功", False, False))
        #⚠ 2026-10-03：这三个桩原先也写成 0/1 参数（`lambda: "tok"` /
        #   `lambda tok: b"fake"`），与真实签名（4 / 5 个位置参数）不符 ——
        #   **正是它们把`live_verify.py` 的调用 bug 一起掩盖了**：
        #   生产代码调 0 参、桩也接 0 参 ⇒ 两边"错得一致"，永远测不出来。
        #   现在桩按真实签名接参，并记录收到的 token 以便断言配对。

        def _cap_token(portal_base, jar, source_ip, referer):
            cap_calls["token"].append((portal_base, type(jar).__name__,
                                       source_ip, referer))
            return "tok"

        def _cap_image(portal_base, token, jar, source_ip, referer):
            cap_calls["image"].append((portal_base, token, type(jar).__name__,
                                       source_ip, referer))
            return b"fake"

        LV.get_captcha_token = _cap_token
        LV.get_captcha_image = _cap_image
        LV.ocr_captcha = lambda img: "1381"
        # 第④步现在会先 GET referer 建立会话再取码 ⇒ 需要 http 与 portal_index_url
        LV.http = lambda *a, **k: (200, {}, b"")
        LV.portal_index_url = lambda portal_base, params: \
            "%s/portalIndex.wlan?wlanuserip=%s" % (
                portal_base, (params or {}).get("wlanuserip", ""))
        _params = ({"wlanuserip": "10.1.2.3", "wlanacname": "AC",
                    "ssid": "太谷农大-cucc-19343-5G"} if with_params else {})
        LV.resolve_portal = lambda src=None, probe=None: ("http://p.test", _params)

        def _co(src=None, timeout=None):
            seq["n"] += 1
            return online_seq[min(seq["n"], len(online_seq)) - 1]

        LV.check_online = _co
        LV.load_state = lambda: {"last_result": "login-ok", "login_count": 4}

    try:
        # ============ 场景 A：不在校园网（最常见，也是本套件的核心）============
        j_a, t_a = os.path.join(tmp, "a.json"), os.path.join(tmp, "a.txt")
        install_stubs(on_campus=False, online_seq=[(True, None)])
        rc_a, text_a, steps_a = LV.run_live_verify(out_json=j_a, out_txt=t_a,
                                                   echo=False)
        vline = [ln for ln in text_a.splitlines() if ln.startswith("结论")]

        case("L3.1", "不在校园网 → rc=4（环境不满足），不是 0 也不是 3",
             rc_a == 4, "rc=%s" % rc_a)
        case("L3.2", "不在校园网 → 第②环节判「跳过」并说明原因",
             any(s.status == LV.SKIP for s in steps_a)
             and "不在" in steps_a[1].detail, "第②环节=%s" % steps_a[1].status)
        case("L3.3", "不在校园网 → 给出可执行的下一步（连回校园网后重跑）",
             "重跑" in steps_a[1].detail,
             steps_a[1].detail.splitlines()[-1][:64])
        case("L2.1", "**不假装成功**：未跑满 7 环节时结论不得写「全部通过」",
             "全部通过" not in text_a and "✅" not in text_a, vline)
        case("L2.2", "**不假装成功**：报告明说「未完成」并给出未执行数",
             "未完成" in text_a and str(7 - len(steps_a)) in text_a, vline)
        case("L2.3", "**不提交认证**：不在校园网时绝不调 do_login",
             not submitted, "do_login 调用次数=%d" % len(submitted))
        case("L1.1", "凭据环节仍会跑（先确认能不能解密，再谈网络）",
             bool(steps_a) and steps_a[0].name == "凭据"
             and steps_a[0].status == LV.OK, "第①环节=%s" % steps_a[0].status)

        # ============ L4 产物 ============
        case("L4.1", "产物 JSON 已落盘", os.path.isfile(j_a), j_a)
        case("L4.2", "产物 TXT 已落盘", os.path.isfile(t_a), t_a)
        d_a = json.load(open(j_a, encoding="utf-8")) if os.path.isfile(j_a) else {}
        m_a = d_a.get("meta") or {}
        case("L4.3", "verdict=incomplete（**不是** passed）",
             m_a.get("verdict") == "incomplete", "verdict=%s" % m_a.get("verdict"))
        case("L4.4", "未执行环节数与跳过环节被如实记录",
             m_a.get("steps_not_run") == 7 - len(steps_a)
             and m_a.get("steps_skipped") == ["网络"],
             "done=%s/%s not_run=%s skipped=%s"
             % (m_a.get("steps_done"), m_a.get("steps_total"),
                m_a.get("steps_not_run"), m_a.get("steps_skipped")))
        case("L4.5", "verdict 与 rc **自洽**（incomplete 必须配 rc=4）",
             not (m_a.get("verdict") == "incomplete" and m_a.get("rc") == 0)
             and not (m_a.get("verdict") == "passed" and m_a.get("rc") != 0),
             "verdict=%s rc=%s" % (m_a.get("verdict"), m_a.get("rc")))

        # ============ L4.6~L4.8：验证码环节的**调用契约**（2026-10-03 新增）============
        # 起因：`live_verify.py` 原来调 `get_captcha_token()` 一个参数都不传，
        # 而真实签名要 4 个 ⇒ 必然 TypeError ⇒ 被宽 except 吞成"取码/OCR 抛异常"
        # ⇒ **本环节此前必然失败**。而测试的桩也写成 0 参数，
        # 两边"错得一致"⇒ 永远测不出来。
        #
        # ⚠ 这三条必须放在**场景 B（全过）之后**：场景 A「不在校园网」在第②步就
        # 返回了，根本走不到第④步 ⇒ 放前面 `cap_calls` 恒为空 ⇒ 断言恒红。
        # （第一版就踩了这个：L4.6/L4.7 在场景 A 后断言，token 调用 0 次。）
        # L4.8 放在最后，专门证"第④步确实被执行过"，否则前面两条可能恒真。

        # ============ L5 边界安全 ============
        blob = (open(j_a, encoding="utf-8").read() if os.path.isfile(j_a) else "") + \
               (open(t_a, encoding="utf-8").read() if os.path.isfile(t_a) else "")
        case("L5.1", "产物里**没有**明文口令", "hunter2" not in blob, "")
        case("L5.2", "产物里没有完整手机号（只该出现掩码形态）",
             "13800138000" not in blob,
             "完整号码=%s 掩码形态=%s" % ("13800138000" in blob,
                                       "138****8000" in blob))
        case("L5.3", "产物只写临时目录，未碰生产 evidence/",
             j_a.startswith(tmp) and t_a.startswith(tmp), tmp)

        # ============ 场景 B：七环节全过（反向证明上面不是恒真）============
        _Health.ssid = "太谷农大-cucc-19343-5G"        # 校园网 SSID
        seq["n"] = 0
        submitted[:] = []
        install_stubs(on_campus=True,
                      online_seq=[(False, "http://p/i?wlanuserip=1"), (True, None)])
        j_b, t_b = os.path.join(tmp, "b.json"), os.path.join(tmp, "b.txt")
        rc_b, text_b, steps_b = LV.run_live_verify(out_json=j_b, out_txt=t_b,
                                                   echo=False)
        m_b = (json.load(open(j_b, encoding="utf-8")).get("meta") or {}) \
            if os.path.isfile(j_b) else {}
        case("L2.5", "全过场景：verdict=passed 且 rc=0"
                     "（**反向**证明 L2.1/L2.2 不是恒真）",
             m_b.get("verdict") == "passed" and rc_b == 0,
             "verdict=%s rc=%s" % (m_b.get("verdict"), rc_b))
        case("L1.2", "全过场景：七个环节一个不落",
             len(steps_b) == 7, "%d/7" % len(steps_b))
        case("L2.6", "全过场景：结论里确实出现「全部通过」",
             "全部通过" in text_b and "✅" in text_b,
             [ln for ln in text_b.splitlines() if ln.startswith("结论")])
        case("L2.4", "全过场景：七个环节状态都是 OK",
             all(s.status == LV.OK for s in steps_b),
             [(s.name, s.status) for s in steps_b])

        # ============ L4.8：验证码调用契约 ============
        _cap_step_b = [s for s in steps_b if s.name == "验证码"]
        case("L4.6", "第④步按**真实签名**调取码：token 收 4 参 / image 收 5 参，"
             "且 token 与图**配对**（image 收到的 token == token 的返回值）",
             bool(cap_calls["token"]) and bool(cap_calls["image"])
             and len(cap_calls["token"][0]) == 4 and len(cap_calls["image"][0]) == 5
             and cap_calls["image"][0][1] == "tok"
             and cap_calls["image"][0][0] == cap_calls["token"][0][0],
             "token 调用 %d 次（参数 %d 个）%s；image 调用 %d 次（参数 %d 个）%s"
             % (len(cap_calls["token"]), len(cap_calls["token"][0]) if cap_calls["token"] else -1,
                cap_calls["token"][:1], len(cap_calls["image"]),
                len(cap_calls["image"][0]) if cap_calls["image"] else -1,
                cap_calls["image"][:1]))
        case("L4.7", "第④步**没有**「取码/OCR 抛异常」"
             "（真按签名调通后，不该再有 TypeError 被宽 except 吞成验证码异常）",
             bool(_cap_step_b) and not any("抛异常" in (s.detail or "")
                                           for s in _cap_step_b),
             "第④步=%s" % ([(s.status, (s.detail or "")[:70]) for s in _cap_step_b]
                           or "未产出（未走到）"))
        case("L4.8", "反向证明：第④步**确实执行过**且状态为 OK"
             "（否则 L4.6/L4.7 会因'没调用'而恒真）",
             bool(cap_calls["token"]) and bool(cap_calls["image"])
             and any(s.name == "验证码" and s.status == LV.OK for s in steps_b),
             "token=%d 次 image=%d 次；第④步=%s"
             % (len(cap_calls["token"]), len(cap_calls["image"]),
                [(s.status, (s.detail or "")[:60]) for s in _cap_step_b]))

        # ============ 场景 C：拿不到 wlanuserip → 失败并说明 ============
        seq["n"] = 0
        submitted[:] = []
        install_stubs(on_campus=True, online_seq=[(False, None)], with_params=False)
        j_c, t_c = os.path.join(tmp, "c.json"), os.path.join(tmp, "c.txt")
        rc_c, text_c, steps_c = LV.run_live_verify(out_json=j_c, out_txt=t_c,
                                                   echo=False)
        case("L3.4", "拿不到 wlanuserip → rc=3（真失败，不是「没测」）",
             rc_c == 3, "rc=%s" % rc_c)
        case("L3.5", "拿不到 wlanuserip → 不提交认证并说明为什么",
             not submitted and any(s.status == LV.BAD for s in steps_c),
             "do_login=%d 次；状态=%s" % (len(submitted),
                                       [s.status for s in steps_c]))
    finally:
        for n, v in saved.items():
            setattr(LV, n, v)
        _DC.load_conf = lazy_saved[("config", "load_conf")]
        _DC.get_credentials = lazy_saved[("config", "get_credentials")]
        _LM.login = lazy_saved[("login_manager", "login")]
        _Health.ssid = "CMCC-HOME-5G"

    # ================= 静态：分层 =================
    tree = ast.parse(open(os.path.join(PROD, "src", "application", "live_verify.py"),
                          encoding="utf-8").read())
    imports = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and n.module:
            imports.add(n.module.split(".")[0])
        elif isinstance(n, ast.Import):
            imports.update(a.name.split(".")[0] for a in n.names)
    # 口径：application 层**本就可以**调 portal/network/database —— 那正是它的
    # 职责。Phase 4 的 api_no_low_level_import 约束的是 **api/**。
    # 所以这里核的是"没有反向依赖表现层"。
    banned = imports & {"service", "api", "cli", "ui"}
    case("L5.4", "live_verify **不反向依赖表现层**（禁 service/api/cli/ui）",
         not banned, "反向依赖=%s" % (sorted(banned) or "无"))

    _after, diffs = SB.assert_prod_untouched(guard)
    _owned, unexplained = SB.classify_prod_diffs(diffs)
    case("L5.6", "整套验收未写生产文件", not unexplained,
         "未解释差异=%s" % (unexplained or "无"))

    # ================= 小结 =================
    failed = [c for c in CASES if not c["ok"]]
    print("\n" + "=" * 70)
    print("live_verify_unit 小结：%d/%d 通过%s"
          % (len(CASES) - len(failed), len(CASES),
             "" if not failed else "；失败：" + "、".join(c["id"] for c in failed)))
    print("=" * 70)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
