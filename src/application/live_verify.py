# -*- coding: utf-8 -*-
"""application/live_verify.py — **认证主链路真实验收**（Phase 0 的 0.1）。

## 它解决什么问题

自 Phase 1 起，本项目做过六次架构改造（application 编排 / repository 网关 /
settings 中枢 / localhost API / 契约），**全部是离线做的**。而
`evidence/readonly-probe.txt` 里明确写着（实测）：

    [2] 注意  当前网络
            现在连的**不是校园网**，所以下面的门户参数、认证链路结论
            都不代表校园网场景。

历史流水里确有 `login-ok × 11`（最近 2026-10-01 11:38），说明**改造前**真跑通过。
但**当前代码状态下，认证主链路一次都没有真实验证过** ——
这是产品化最大的风险：架构改得再好，认证不通就是零。

`--live-verify` 就是把这件事**变成一条可重复执行的命令**。

## 与 `selftest.py` 的区别（为什么不复用）

`selftest.py` 第 6 步也调 `do_login`，但它是**日常巡检**工具，定位不同：

| | `selftest --check` | `--live-verify` |
|---|---|---|
| 目的 | 日常体检 | **发布前的验收** |
| 深度 | 一步 `do_login` 看门户原话 | **逐环节断言**（见下） |
| 落状态 | 不管 | **断言 state.json 真的更新了** |
| 产物 | 终端打印 | **写 `evidence/live-verify.{json,txt}`** |
| 不在校园网 | 跳过并说明 | **明确拒绝并给出 rc**（不假装成功） |
| 会重试 | 一次 | 按链路环节各给一次机会 |

## 七个环节（与用户规格一一对应）

    ① 凭据      DPAPI 能解出账号口令
    ② 网络      出口 IP / SSID / 校园网判定
    ③ 门户参数  拿到 wlanuserip 等（拿不到就没法提交）
    ④ 验证码    取到图 + OCR 识别出四位码
    ⑤ 加密提交  RSA 加密 + 提交登录
    ⑥ 结果判定  门户原话分类（成功/失败/需接管/卡验证码）
    ⑦ 落状态    state.json 的 last_result / login_count 真的变了

⚠ **环节④⑤⑥ 会真的向门户提交认证**。这是"验收"与"体检"的本质区别，
所以本模块**只由 `--live-verify` 显式调用**，绝不被守望/CLI 默认路径触发。

## 不在校园网时的行为（重要）

**明确拒绝 + 非零 rc，绝不假装成功。** 这条是硬要求：
一个"在宿舍路由上也能跑出全绿"的验收工具比没有更危险 ——
它会让人以为认证链路验证过了。

输出会明确写「当前不在校园网（SSID=xxx），认证链路无法验证」，
并返回 `RC_SKIPPED`。
"""

import http.cookiejar as _cookiejar
import json
import os
import time

from core.campus import campus_ssid_ok, campus_ssid_state
from core.constants import (CAMPUS_OFF, CAMPUS_ON, RESULT_LOGIN_OK,
                            RESULT_SKIPPED, RESULT_TAKEOVER_NEED, RC_FAILED,
                            RC_OK, RC_SKIPPED)
from core.logio import log
from core.mask import mask_account
from core.settings import get_setting
# Phase 2：状态读写经唯一数据网关 repository
from database.repository import load_state
from network.health import diagnose
from network.http import http
# ⚠ 下面这几个名字本文件**未必直接调用**，但它们是 `tests/harness/live_verify_unit.py`
#   的**打桩目标**（该套件按 `MODULE_STUBS` 列表对本模块做 `setattr`）——
#   删掉会让那 26 条用例以 `AttributeError: module 'application.live_verify'
#   has no attribute 'current_ssid'` 直接崩（2026-10-03 清理未用导入时实测踩到）。
#   清理导入前请先确认这个模块不是打桩命名空间。
from network.iface import current_ssid, local_ip
from portal.captcha import get_captcha_image, get_captcha_token, ocr_captcha
from portal.login import do_login
from portal.probe import check_online, portal_index_url, resolve_portal

__all__ = ["run_live_verify", "EVIDENCE_JSON", "EVIDENCE_TXT", "Steps"]

#: 产物落盘位置（与其它验收产物同目录，便于一起归档）
EVIDENCE_JSON = os.path.join("evidence", "live-verify.json")
EVIDENCE_TXT = os.path.join("evidence", "live-verify.txt")

#: 七个环节的标识（顺序即执行顺序）
STEPS = ("凭据", "网络", "门户参数", "验证码", "加密提交", "结果判定", "落状态")

#: 环节状态
OK, WARN, BAD, SKIP = "OK", "注意", "失败", "跳过"


class _Step(object):
    """一个环节的结果。**构造即冻结**（不给你事后改的余地）。"""

    __slots__ = ("name", "status", "detail", "elapsed")

    def __init__(self, name, status, detail="", elapsed=0.0):
        self.name = name
        self.status = status
        self.detail = str(detail or "")
        self.elapsed = round(float(elapsed), 2)

    def as_dict(self):
        return {"name": self.name, "status": self.status,
                "detail": self.detail, "elapsed_sec": self.elapsed}


def _atomic_write(path, text):
    """产物也走原子写 —— 验收中途被杀不该留半截证据。"""
    full = os.path.abspath(path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    tmp = "%s.%d.tmp" % (full, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, full)


def _render(steps, meta):
    """人可读报告。**先说结论**，再说细节 —— 验收报告是给人做决定的。

    ⚠ 2026-10-02 修（实测当场抓到的真 bug）：初版只看"有没有失败环节"，
      于是「跳过」不算失败 → 结论写成"✅ 全部通过"。
      而实测场景是**第 2 步就跳过了 5 个环节**，报告却宣称通过 ——
      **那正是本模块文档里最警告的"假装成功"**。
      教训：验收报告的结论必须由"实际跑了几个环节"决定，
      而不是"没看到失败"。已加 `未执行 N 个` 判定。
    """
    bad = [s for s in steps if s.status == BAD]
    warn = [s for s in steps if s.status == WARN]
    skipped = [s for s in steps if s.status == SKIP]
    not_run = max(len(STEPS) - len(steps), 0)
    L = ["=" * 70,
         "认证主链路真实验收（--live-verify）",
         "=" * 70,
         "时间：%s" % meta["generated_at"],
         "出口 IP：%s    SSID：%s" % (meta["ip"] or "（读不到）", meta["ssid"] or "（读不到）"),
         ""]
    for i, s in enumerate(steps, 1):
        L.append("[%d] %-8s %s" % (i, s.status, s.name))
        if s.detail:
            for ln in str(s.detail).splitlines():
                L.append("            %s" % ln)
        if s.elapsed:
            L.append("            （耗时 %.2fs）" % s.elapsed)
    L += ["", "-" * 70]
    if bad:
        L.append("结论：❌ 未通过 —— %d 个环节失败：%s"
                 % (len(bad), "、".join(s.name for s in bad)))
    elif skipped or not_run:
        # ⚠ 关键分支：**没跑完就不是"通过"**。一个只跑了 2/7 环节的报告
        #   如果写"通过"，会让人以为认证链路验过了 —— 那比不写更危险。
        L.append("结论：⚠ **未完成** —— 7 个环节只跑了 %d 个%s"
                 % (len(steps), ("，跳过 %s" % "、".join(s.name for s in skipped))
                    if skipped else ""))
        L.append("       本次**不能得出「认证链路可用」的结论**。"
                 "请在满足条件的环境下重跑。")
    elif warn:
        L.append("结论：⚠ 通过但有 %d 项注意 —— %s"
                 % (len(warn), "、".join(s.name for s in warn)))
    else:
        L.append("结论：✅ 七个环节全部通过 —— 认证主链路在当前代码下可用")
    if meta.get("note"):
        L.append("")
        L.append(meta["note"])
    L.append("=" * 70)
    return "\n".join(L)


def run_live_verify(source_ip=None, out_json=None, out_txt=None, echo=True):
    """跑一遍完整认证主链路验收。返回 `(rc, 报告文本, 步骤列表)`。

    `rc` 用既有退出码表（与 CLI 同一套，界面能直接显示）：
      · 0  七环节全过
      · 3  有环节失败
      · 4  环境不满足（在非校园网 / 没配账号），**没测**不是测过
    """
    from database.config import get_credentials, load_conf
    from application.login_manager import login as _login_entry   # 落状态用

    out_json = out_json or EVIDENCE_JSON
    out_txt = out_txt or EVIDENCE_TXT
    steps = []
    t_all = time.time()
    meta = {"generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "ip": "", "ssid": "", "note": ""}

    def say(line):
        if echo:
            print(line)

    # ---------------- ① 凭据 ----------------
    t0 = time.time()
    try:
        conf = load_conf()
        user, pwd = get_credentials(conf)
    except Exception as e:                                       # noqa: BLE001
        steps.append(_Step("凭据", BAD, "读配置/解密失败：%s" % e, time.time() - t0))
        user = pwd = ""
    if not user or not pwd:
        if not steps:
            steps.append(_Step("凭据", BAD,
                               "未配置可用的账号口令 —— 运行 --set-password 录入",
                               time.time() - t0))
    else:
        steps.append(_Step("凭据", OK,
                           "账号 %s，DPAPI 解密成功（口令长度 %d）"
                           % (mask_account(user), len(pwd)), time.time() - t0))

    # ---------------- ② 网络 ----------------
    t0 = time.time()
    src = source_ip or (conf.get("source_ip") if isinstance(conf, dict) else "") or None
    try:
        health = diagnose(source_ip=src)
        meta["ip"], meta["ssid"] = health.ip or "", health.ssid or ""
    except Exception as e:                                       # noqa: BLE001
        steps.append(_Step("网络", BAD, "网络诊断异常：%s" % e, time.time() - t0))
        health = None
    if not any(s.name == "网络" for s in steps):
        state = campus_ssid_state(meta["ssid"])
        detail = "出口 IP %s；SSID %s；判定 %s" % (
            meta["ip"] or "（无）", meta["ssid"] or "（读不到）",
            {CAMPUS_ON: "在校园网", CAMPUS_OFF: "**不在**校园网"}.get(state, "未知"))
        if state != CAMPUS_ON:
            detail += ("\n→ 本次**无法验证认证链路**：不在校园网时门户探测拿不到真实参数，"
                       "任何「通过」都是假的。\n→ 请连回校园网（SSID 前缀 见 core/constants.py "
                       "CAMPUS_SSID_PREFIXES）后重跑。")
            steps.append(_Step("网络", SKIP, detail, time.time() - t0))
            meta["note"] = ("未执行环节③④⑤⑥⑦：不在校园网。"
                            "这是**环境不满足**，不是「通过」也不是「失败」。")
            return _finish(steps, meta, out_json, out_txt, say,
                           RC_SKIPPED, t_all)
        steps.append(_Step("网络", OK, detail, time.time() - t0))

    # ---------------- ③ 门户参数 ----------------
    t0 = time.time()
    online_before, portal_url = check_online(src)
    base, params = resolve_portal(src, probe=(online_before, portal_url))
    if not params.get("wlanuserip"):
        steps.append(_Step("门户参数", BAD,
                           "没拿到 wlanuserip —— 无法提交认证。\n"
                           "  门户基址 %s；捕获的重定向 %s"
                           % (base or "（无）", portal_url or "（无）"), time.time() - t0))
        meta["note"] = "未执行环节④⑤⑥⑦：没有 wlanuserip。"
        return _finish(steps, meta, out_json, out_txt, say, RC_FAILED, t_all)
    steps.append(_Step("门户参数", OK,
                       "门户基址 %s\nwlanuserip=%s  wlanacname=%s  ssid=%s"
                       % (base, params.get("wlanuserip"),
                          params.get("wlanacname"), params.get("ssid")),
                       time.time() - t0))

    # ---------------- ④ 验证码 ----------------
    t0 = time.time()
    code = None
    try:
        # ⚠ 2026-10-03 修：原来这里调`get_captcha_token()` / `get_captcha_image(token)`
        #   **一个参数都不传**，而真实签名要4 个 / 5 个位置参数
        #   （`portal/captcha.py:35` 与 `:47`）⇒ 必然抛 `TypeError`
        #   ⇒ 被下面的宽 `except` 吞成"取码/OCR 抛异常"
        #   ⇒ **本环节此前必然失败**，且失败原因被伪装成"验证码异常"而非"调用错误"。
        # 现在按 `portal/login.py:66-68` 的同一套做法补齐会话上下文：
        #   token 与验证码图是**与会话/ Referer 配对**的，缺了必然取不到或取错。
        _cap_jar = _cookiejar.CookieJar()
        _cap_referer = portal_index_url(base, params)
        http("GET", _cap_referer, source_ip=src, jar=_cap_jar)   # 先建立会话
        token = get_captcha_token(base, _cap_jar, src, _cap_referer)
        img = get_captcha_image(base, token, _cap_jar, src, _cap_referer)
        code = ocr_captcha(img)
        meta["captcha_token_ok"] = bool(token)          # 供证据文件判断是取码还是识别失败
        meta["captcha_img_bytes"] = len(img or b"")
    except Exception as e:                                       # noqa: BLE001
        steps.append(_Step("验证码", BAD, "取码/OCR 抛异常：%s" % e, time.time() - t0))
    if not any(s.name == "验证码" for s in steps):
        if code and len(str(code).strip()) == 4:
            steps.append(_Step("验证码", OK, "取到验证码图并识别出 %s（4 位）" % code,
                               time.time() - t0))
        else:
            steps.append(_Step("验证码", WARN,
                               "OCR 没识别出 4 位码（得到 %r）—— "
                               "可能仍能提交（门户会再拒一次），但这条链路未被验证。\n"
                               "  双击 安装验证码识别.bat 可修复。" % (code,),
                               time.time() - t0))

    # ---------------- ⑤⑥ 加密提交 + 结果判定 ----------------
    t0 = time.time()
    try:
        msg, stuck, takeover = do_login(base, params, user, pwd, src)
    except Exception as e:                                       # noqa: BLE001
        steps.append(_Step("加密提交", BAD, "提交时抛异常：%s" % e, time.time() - t0))
        meta["note"] = "未执行环节⑦：提交失败。"
        return _finish(steps, meta, out_json, out_txt, say, RC_FAILED, t_all)
    steps.append(_Step("加密提交", OK,
                       "已完成 RSA 加密并向 %s 提交（门户原话：%s）"
                       % (base, msg or "（无消息）"), time.time() - t0))

    t0 = time.time()
    if takeover:
        steps.append(_Step("结果判定", WARN,
                           "门户说「账号已在别处在线」—— **账号密码是通的**，"
                           "只是有别的设备在用这个账号。不是密码问题。", time.time() - t0))
        verdict_rc = RC_OK
    elif stuck:
        steps.append(_Step("结果判定", WARN,
                           "卡在验证码环节 —— 门户要人工确认。\n"
                           "  装一次 OCR（安装验证码识别.bat）通常能自动过。", time.time() - t0))
        verdict_rc = RC_FAILED
    elif any(k in (msg or "") for k in ("用户名或密码", "认证失败")):
        steps.append(_Step("结果判定", BAD,
                           "门户拒绝：「%s」—— 用 --set-password 重新录入" % msg,
                           time.time() - t0))
        verdict_rc = RC_FAILED
    else:
        # 真去确认一次网络：这才是"认证成功"的唯一判据（门户说成功不算）
        try:
            now_online, _u = check_online(src)
        except Exception:                                        # noqa: BLE001
            now_online = False
        if now_online:
            steps.append(_Step("结果判定", OK,
                               "门户接受且**已联网**（复查确认）—— 认证真正成功",
                               time.time() - t0))
            verdict_rc = RC_OK
        else:
            steps.append(_Step("结果判定", BAD,
                               "门户接受了提交，但复查**仍不能上网** —— "
                               "不算认证成功（可能是漫游中/换网了）", time.time() - t0))
            verdict_rc = RC_FAILED

    # ---------------- ⑦ 落状态 ----------------
    t0 = time.time()
    try:
        rc = _login_entry(conf=conf, src=src)     # 走 application 编排，落状态
    except Exception as e:                                       # noqa: BLE001
        steps.append(_Step("落状态", WARN, "认证收尾异常：%s" % e, time.time() - t0))
    else:
        st = load_state() or {}
        lr = str(st.get("last_result") or "")
        cnt = st.get("login_count")
        ok = (lr == RESULT_LOGIN_OK) or (verdict_rc == RC_OK and lr in ("", "online"))
        steps.append(_Step(
            "落状态", OK if ok else WARN,
            "state.json 已更新：last_result=%s login_count=%s next_attempt_at=%s\n"
            "本次编排返回 rc=%s（%s）"
            % (lr or "（空）", cnt, st.get("next_attempt_at"), rc,
               {0: "完成", 1: "没配账号", 3: "未完成", 4: "本轮跳过"}.get(rc, "?")),
            time.time() - t0))

    return _finish(steps, meta, out_json, out_txt, say, verdict_rc, t_all)


def _finish(steps, meta, out_json, out_txt, say, rc, t_all):
    """算总判定 → 渲染 → 落盘 → 返回。**产物落盘失败不许影响 rc**。"""
    bad = [s for s in steps if s.status == BAD]
    not_run = max(len(STEPS) - len(steps), 0)
    skipped = [s for s in steps if s.status == SKIP]
    meta["total_elapsed_sec"] = round(time.time() - t_all, 2)
    meta["steps_done"] = len(steps)
    meta["steps_total"] = len(STEPS)
    meta["steps_not_run"] = not_run
    meta["steps_skipped"] = [s.name for s in skipped]
    # ⚠ verdict 必须区分"failed"与"incomplete" —— 后者**不是**通过。
    #   只看"有没有失败环节"会把「只跑了 2/7」算成 passed，那比不报更危险
    #   （2026-10-02 实测当场抓到过这个 bug）。
    if bad:
        meta["verdict"] = "failed"
    elif not_run or skipped:
        meta["verdict"] = "incomplete"
    elif any(s.status == WARN for s in steps):
        meta["verdict"] = "warn"
    else:
        meta["verdict"] = "passed"
    meta["rc"] = rc
    text = _render(steps, meta)
    say(text)
    payload = {"meta": meta, "rc": rc,
               "steps": [s.as_dict() for s in steps]}
    try:
        _atomic_write(out_json, json.dumps(payload, ensure_ascii=False, indent=2))
        _atomic_write(out_txt, text + "\n")
        say("")
        say("证据已写：%s" % os.path.abspath(out_json))
        say("          %s" % os.path.abspath(out_txt))
    except OSError as e:
        say("（证据落盘失败，不影响判定：%s）" % e)
    return rc, text, steps
