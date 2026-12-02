# -*- coding: utf-8 -*-
"""
校园网自动登录 —— 自检 / 测试

分五层检查，逐层说明"这一步能证明什么、不能证明什么"：

  1. 配置       账号能否读出、密码能否用 DPAPI 解开
  2. 当前网络   现在是在线还是需要认证，出口 IP / SSID
  3. 门户参数   能否定位到本次认证要用的 wlanuserip / wlanacname / ssid
  4. 计划任务   任务在不在、触发器、运行身份、上次执行结果
  5. 状态       state.json 里的最近结果与事件流水
  6. 认证链路   可选（--login）：真的向门户提交一次认证，报门户原话

用法：
    python selftest.py            # 只做 1-5 层，不向门户提交任何东西
    python selftest.py --login    # 额外真的提交一次认证（验证账号密码与链路）
"""

import json
import os
import sys
import time
import xml.etree.ElementTree as ET

import autologin as A

TASK_NAME = "CampusNet-AutoLogin"
# 计划任务的 XML 定义只在 Windows 的这个固定位置（工具本身就是 Windows 专用）
TASK_XML = r"C:\Windows\System32\Tasks\%s" % TASK_NAME

# 结果说明**只从核心取**（`autologin.RESULT_TEXT` 是唯一来源，方案 §9）。
# 以前自检和界面各写一份，加一个结果就要改三处，很容易漂移成"界面显示英文码"。
RESULT_DESC = dict(A.RESULT_TEXT)

OK, WARN, BAD = "OK", "注意", "失败"
results = []

# 校园网判定的**唯一来源**在 autologin（方案 §7）：
#   campus_ssid_state() → 'campus' / 'not-campus' / 'unknown'
# 这里只保留"IP 像不像校园网"的**诊断**用途（SSID 读不到时给一句提示），
# 不再自己维护一套关键字/网段判据。


def step(no, title, status, detail):
    results.append(status)
    print("[%s] %-8s %s" % (no, status, title))
    for line in detail.splitlines():
        print("            " + line)


# --------------------------------------------------------------------------
# 1. 配置
# --------------------------------------------------------------------------
def check_config():
    conf = A.load_conf()
    user, pwd = A.get_credentials(conf)
    if not user or not pwd:
        step("1", "配置", BAD,
             "账号或密码读不出来。请运行：python autologin.py --set-password\n"
             "若刚执行过 --purge-credentials（凭据已清除），这是**预期结果**——\n"
             "重新录入一次即可：python autologin.py --set-password\n"
             "config.json: %s" % A.CONF_PATH)
        return conf
    masked = "*" * len(pwd)
    step("1", "配置", OK,
         "账号 %s，密码可解密（DPAPI），长度 %d → %s\nconfig.json 里无明文字段：%s"
         % (A.mask_account(user), len(pwd), masked, "password" not in conf))
    return conf


# --------------------------------------------------------------------------
# 2. 当前网络
# --------------------------------------------------------------------------
def current_ssid():
    """当前关联的 SSID（取不到返回 None）。

    2026-09-28 改为直接复用主程序的实现：这里原本有一份重复代码，且没带
    CREATE_NO_WINDOW（自检时会闪一个控制台窗口），两处逻辑也容易漂移。
    """
    return A.current_ssid()


def on_campus(ssid, ip=None):
    """判断当前是不是连在校园网上（决定这次自检有没有意义）。

    2026-10-01 起判据只有一处：`autologin.campus_ssid_state()`（方案 §7）。
    以前自检用子串 hints、运行时用前缀，SSID 形如 `CUCC-SXXY`（门户兜底值）时会出现
    "自检说在校园网、脚本却跳过认证" 这种自相矛盾的结论。
    第二个参数（出口 IP）保留是为了兼容调用处，判定不再看它。
    """
    _ = ip
    return A.campus_ssid_state(ssid) == A.CAMPUS_ON


def campus_ip_hint(ip):
    """出口 IP 是否落在校园网段（纯诊断：SSID 读不到时提示"IP 像校园网"）。"""
    return bool(ip and str(ip).startswith(A.CAMPUS_IP_HINTS[0]))


def check_network(src):
    online, portal = A.check_online(src)
    ip = A.local_ip()
    ssid = current_ssid()
    detail = "出口 IP %s" % ip
    if ssid:
        detail += "，当前 SSID %s" % ssid

    if not on_campus(ssid, ip):
        if not ssid:
            detail += ("\n读不到当前 SSID（未知网络）——按策略**不会自动提交认证**。"
                       "\n若确认在校园网，请在界面点「立即登录」或跑 --force 强制一次。")
            if campus_ip_hint(ip):
                detail += ("\n（出口 IP %s 看起来像校园网段，但那只作诊断，"
                           "不作为放行依据。）" % ip)
        else:
            detail += ("\n现在连的**不是校园网**，所以下面的门户参数、认证链路结论"
                       "\n都不代表校园网场景。要测校园网，请先连回 CUCC 的 SSID。")
        step("2", "当前网络", WARN, detail)
        return online, False

    if online:
        detail += "\n状态：已联网（BRAS 放行中，无需认证）"
        step("2", "当前网络", OK, detail)
    elif portal:
        detail += "\n状态：需要认证，已捕获门户重定向：\n  %s" % portal
        step("2", "当前网络", WARN, detail)
    else:
        detail += "\n状态：探测不到公网，也拿不到门户重定向"
        step("2", "当前网络", WARN, detail)
    return online, True


# --------------------------------------------------------------------------
# 3. 门户参数
# --------------------------------------------------------------------------
def check_portal(src, online):
    base, params = A.resolve_portal(src)
    if not params.get("wlanuserip"):
        step("3", "门户参数", BAD,
             "拿不到 wlanuserip，说明本机没有连上校园网 WiFi")
        return
    # 判断参数是"从真实重定向抓到的"还是"兜底值"
    _, portal = A.check_online(src)
    from_redirect = bool(portal and A._params_from_url(portal))
    if from_redirect:
        step("3", "门户参数", OK,
             "portal = %s\nwlanuserip=%s  wlanacname=%s\nssid=%s  来源：从 BRAS 重定向实时抓到（准确）"
             % (base, params.get("wlanuserip"), params.get("wlanacname"),
                params.get("ssid")))
    elif online:
        # 已联网时 BRAS 不会重定向，抓不到真实值，用兜底值是正常的，不是问题
        step("3", "门户参数", "-",
             "portal = %s\nwlanuserip=%s（= 本机校园网 IP）\n来源：兜底值"
             "\n已联网时 BRAS 不会重定向，所以抓不到真实参数——这是正常的。"
             "\n真断线时脚本会从重定向里现抓准确值，不影响使用。"
             % (base, params.get("wlanuserip")))
    else:
        step("3", "门户参数", WARN,
             "portal = %s\nwlanuserip=%s  wlanacname=%s  ssid=%s\n来源：兜底值"
             "（没抓到重定向，可能门户是 JS 跳转或探测超时）"
             % (base, params.get("wlanuserip"), params.get("wlanacname"),
                params.get("ssid")))


# --------------------------------------------------------------------------
# 4. 计划任务
# --------------------------------------------------------------------------
def check_task():
    if not os.path.exists(TASK_XML):
        step("4", "计划任务", BAD,
             "找不到任务 %s —— 双击“安装.bat”安装" % TASK_NAME)
        return
    try:
        with open(TASK_XML, "r", encoding="utf-16") as f:
            root = ET.fromstring(f.read())
    except Exception as e:
        step("4", "计划任务", WARN, "任务在，但读不出内容：%s" % e)
        return

    ns = "{http://schemas.microsoft.com/windows/2004/02/mit/task}"
    cmd = root.findtext(".//%sCommand" % ns) or ""
    args = root.findtext(".//%sArguments" % ns) or ""
    userid = root.findtext(".//%sUserId" % ns) or ""
    logon = root.findtext(".//%sLogonType" % ns) or ""

    triggers = []
    if root.find(".//%sLogonTrigger" % ns) is not None:
        triggers.append("登录时")
    tt = root.find(".//%sTimeTrigger" % ns)
    if tt is not None:
        rep = tt.find("%sRepetition" % ns)
        iv = rep.findtext("%sInterval" % ns) if rep is not None else None
        if iv and iv.startswith("PT") and iv.endswith("M"):
            triggers.append("每 %s 分钟" % iv[2:-1])
        else:
            triggers.append("定时")

    problems = []
    if not os.path.exists(cmd.strip('"')):
        problems.append("解释器不存在：%s" % cmd)
    if not triggers:
        problems.append("没有任何触发器")
    if not userid:
        problems.append("读不到运行身份")

    detail = ("动作  %s %s\n触发器 %s\n运行身份 %s（%s）"
              % (cmd, args, "、".join(triggers) or "(无)", userid, logon))
    if logon.lower() not in ("interactive", "interactivetoken"):
        detail += ("\n注意：运行身份不是交互式（%s），用户级 DPAPI 加密的密码可能解不开"
                   % logon)
    step("4", "计划任务", BAD if problems else OK,
         detail + ("\n问题：" + "；".join(problems) if problems else ""))


# --------------------------------------------------------------------------
# 5. 状态（已取消周期心跳，这里只报告最近一次运行结果与事件流水）
# --------------------------------------------------------------------------
def check_state():
    st = A.load_state()
    last = st.get("last_ok")
    if not last:
        step("5", "状态", WARN,
             "state.json 里还没有 last_ok —— 任务可能还没成功跑过")
        return

    detail = "last_ok = %s\nlast_result = %s（%s）" % (
        last, st.get("last_result"), RESULT_DESC.get(st.get("last_result"), ""))
    if st.get("last_login_ok"):
        detail += ("\n脚本自动认证成功过 %s 次，最近一次 %s"
                   % (st.get("login_count", 0), st["last_login_ok"]))
    else:
        detail += "\n还没有自动认证成功的记录（一直免认证在线、或还没遇上需要认证）"
    if st.get("last_error"):
        detail += "\nlast_error = %s" % st["last_error"]

    # 失败退避（方案 §4）：让"为什么没自动认证"一眼可见
    streak = int(st.get("fail_streak") or 0)
    nxt = int(st.get("next_attempt_at") or 0)
    if streak or nxt:
        left = max(nxt - int(time.time()), 0)
        # 2026-10-03 F6：接管退避与失败退避分开说（判据与理由见
        # `application/watch_manager.py` 退避闸门处的注释）。⚠ 都含"退避"二字。
        if st.get("last_result") == "takeover-need":
            detail += ("\n接管退避（takeover backoff）：门户说账号在别处在线，"
                       "等你确认；%s"
                       % (("还剩 %d 秒（换了网络会立即再试）" % left) if left
                          else "已到点，下次会自动再试"))
        else:
            detail += ("\n失败退避：连续失败 %d 次，%s"
                       % (streak, ("还剩 %d 秒（到点会自动再试）" % left) if left
                          else "已到点，下次会自动再试"))
    # 最近一次认证时的网络（认证期间换网会被记成 unconfirmed，这里能对上号）
    net = st.get("network") if isinstance(st.get("network"), dict) else {}
    if net:
        detail += "\n最近一次的网络：SSID=%s  IP=%s" % (
            net.get("ssid") or "（读不到）", net.get("ip") or "（读不到）")
    # 守望健康（方案 §17）：state 里的 watch 记录 + PID 是否还活着
    watch = st.get("watch") if isinstance(st.get("watch"), dict) else {}
    wpid = int(watch.get("pid") or 0)
    tick = int(watch.get("last_tick") or 0)
    if wpid and A._pid_alive(wpid):
        detail += ("\n守望：● 运行中（PID %d，%d 秒前还在巡检，间隔 %s 秒）"
                   % (wpid, max(int(time.time()) - tick, 0),
                      watch.get("interval", "?")))
    elif wpid:
        detail += ("\n守望：○ 未运行（state 里记的 PID %d 已经不在；"
                   "要开就双击「启动守望.bat」）" % wpid)
    else:
        detail += "\n守望：○ 没有记录（还没跑过 --watch；开机自启由计划任务负责）"

    hist = st.get("history") or []
    if hist:
        detail += "\n事件流水（只在结果变化时记，最近 %d 条）：" % len(hist)
        for h in hist[-6:]:
            detail += "\n  %s  %-14s %s" % (h.get("t"), h.get("r"),
                                            RESULT_DESC.get(h.get("r"), ""))
    else:
        detail += "\n还没有事件流水"

    step("5", "状态", OK, detail)


# --------------------------------------------------------------------------
# 6. 认证链路（可选，会真的向门户提交）
# --------------------------------------------------------------------------
def check_login(conf, src):
    A.set_manual_tag("手动测试")        # 让日志里能区分"我手动测的"和"任务自动跑的"
    user, pwd = A.get_credentials(conf)
    base, params = A.resolve_portal(src)
    if not params.get("wlanuserip"):
        step("6", "认证链路", BAD, "没有 wlanuserip，无法测试")
        return
    msg, stuck, takeover = A.do_login(base, params, user, pwd, src)
    if takeover:
        verdict = ("账号密码通过校验 ✓（门户提示“已在线”，说明是别的设备在用这个账号，"
                   "不是密码问题）")
        st = WARN
    elif stuck:
        verdict = "卡在验证码 —— 双击“安装验证码识别.bat”装一次即可自动过"
        st = WARN
    elif any(k in msg for k in ("用户名或密码", "认证失败")):
        verdict = "账号或密码被门户拒绝 —— 用 --set-password 重新录入"
        st = BAD
    else:
        verdict = "门户接受了这次提交"
        st = OK
    step("6", "认证链路", st, "门户原话：%s\n判定：%s" % (msg or "(无消息)", verdict))


# --------------------------------------------------------------------------
def main(argv):
    if "--help" in argv or "-h" in argv:
        print(__doc__)
        return 0

    print("=" * 62)
    print(" 校园网自动登录 - 自检")
    print("=" * 62)
    print()
    conf = check_config()
    if conf is None:
        conf = A.load_conf()
    src = conf.get("source_ip") or None
    online, campus = check_network(src)
    if campus:
        check_portal(src, online)
    else:
        step("3", "门户参数", "-",
             "已跳过：当前不在校园网，测出来的 wlanuserip/ssid 都不是校园网的，没有意义")
    check_task()
    check_state()

    if not campus:
        step("6", "认证链路", "-",
             "已跳过：不在校园网时提交认证，门户只会报参数错误，测不出真实结论")
    elif "--login" in argv:
        print()
        print("---- 第 6 层：真的向门户提交一次认证 ----")
        check_login(conf, src)
    else:
        step("6", "认证链路", "-",
             "未测试（加 --login 可真的提交一次，用来验证账号密码与链路）")

    print()
    print("=" * 62)
    if BAD in results:
        print(" 结论：有失败项，脚本现在**不能**恢复网络，先按上面的提示修")
    elif WARN in results:
        print(" 结论：基本可用，但有需要注意的项（上面的“注意”行）")
    else:
        print(" 结论：各层都正常")

    if not campus:
        print()
        print(" ⚠ 你现在不在校园网，所以这份自检只能证明「脚本和计划任务运转正常」，")
        print("   证明不了校园网的自动认证。回到校园网（CUCC 的 SSID）后重跑本自检，")
        print("   再按下面的步骤做一次真断网测试。")
        print()
    print(" 注意：以上都不能证明“需要认证时真的会自动恢复”。最直接的真实验证是重启：")
    print("   1) 确认已连上校园网（CUCC 的 SSID）")
    print("   2) 重启电脑（开了“随机 MAC”的话，每次开机都要重新认证）")
    print("   3) 登录后什么都别做，等它自己认证（最多约 90 秒）")
    print("   4) 回来看 autologin.log 应出现“登录成功，网络已恢复”，")
    print("      state.json 的 last_result 变成 login-ok、login_count 加 1")
    print("=" * 62)
    return 1 if BAD in results else 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
