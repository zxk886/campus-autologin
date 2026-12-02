# -*- coding: utf-8 -*-
"""application/login_manager.py — **登录编排**（Phase 1 新增的应用层）。

## 职责（用户规格）

- 登录流程编排：验证网络状态 → 调用 portal 登录 → 保存状态 → 生成事件；
- 对外**只暴露两个入口**：`login()`（强制提交一次）与 `ensure_login()`（确保在线）。

## 为什么要有这一层（Phase 1 架构裁定）

Phase 0 之前，登录编排住在 `cli/main.py` 的 `main()` 里，守望 worker 靠
`from cli.main import main`（watch.py:180，延迟导入）反向调用**入口层** ——
service 层依赖 cli 层是分层倒挂；UI/serve 接入后还会出现第三个调 main() 的客户端。
本模块把这段编排提炼成**与表现层无关的内部 API**：cli、watch、未来的 serve/UI
都只认 `login()/ensure_login()`。

## 打桩兼容（验收网约定，改前必读）

本模块对下层函数**一律模块级 import**（check_online / do_login / resolve_portal /
net_identity / local_ip / current_ssid / finish …）。验收沙箱靠门面广播
（`A.check_online = 桩` 会写进**所有**拥有该名字的项目模块）打桩 —— 只要名字在本
模块 `__dict__` 里，桩就可达。**不要**改成 `import portal.probe as pp; pp.check_online()`
的调用形态，那会让广播失效（B6.x 全部用例会静默跑真网络）。

## 自举语义

`ensure_login()` 开头做一次 `sweep_stale_tmp()` + `ensure_ready()`（与原 main()
前奏等价）：守望 worker / 未来的 serve 直呼本函数时不再经过 main()，DB 初始化与
残留 tmp 清理必须自包含。两条都幂等，CLI 路径重复执行一次无副作用。
"""

import time

from core.campus import campus_ip_hint, campus_ssid_state
from core.constants import (CAMPUS_OFF, CAMPUS_ON, CAMPUS_SSID_PREFIXES,
                            CAMPUS_UNKNOWN, DETERMINISTIC_FAIL_HINTS, LOGIN_MUTEX,
                            OFFLINE_CONFIRM_BUDGET, OFFLINE_CONFIRM_STEP,
                            OFFLINE_CONFIRM_TRIES, PROBE_TIMEOUT, 
                            RC_NO_CREDENTIAL, RESULT_FAILED, RESULT_LOGIN_OK,
                            RESULT_ONLINE, RESULT_SKIPPED, RESULT_TAKEOVER_NEED,
                            RESULT_UNCONFIRMED, WAIT_NET_MAX, WAIT_NET_PROBE_TIMEOUT,
                            WAIT_NET_STEP)
from core.logio import log
from core.mask import mask_account
from database.config import get_credentials, load_conf
# Phase 2：状态读写 + 残留清理 + 库初始化一律经唯一数据网关 repository。
# `sqlite_store` 不再被直接 import：`ensure_ready()` 由 repository 提供。
from database.repository import (_NamedMutex, ensure_ready, finish, load_state,
                                 next_backoff, sweep_stale_tmp)
from network.iface import _ident_str, current_ssid, local_ip, net_identity
from portal.login import do_login, prompt_manual_login
from portal.probe import check_online, portal_index_url, resolve_portal

__all__ = ["login", "ensure_login"]


def login(conf=None, src=None):
    """**提交一次认证**（强制语义）：忽略"已在线"短路，完整走一遍编排。

    界面「立即登录」/ `--force` 的内部入口。返回退出码（0=成功 / 3=失败·需接管 /
    1=环境没就绪 / 4=本轮跳过）。
    """
    return ensure_login(conf=conf, force=True, src=src)


def ensure_login(conf=None, force=False, src=None):
    """**确保在线**：已在线就什么都不做，否则编排一次认证。返回退出码。

    这是原 `main()` 默认路径（开机认证 / 守望 worker / 未来 serve）的唯一编排入口。
    参数：`conf` 已加载的配置（None 则自取）；`force` 跳过护栏/在线短路/退避
    （--force 语义）；`src` 多网卡出口 IP。
    """
    if conf is None:
        conf = load_conf()
    # 自举（与原 main() 前奏等价；两条都幂等，见模块 docstring）：
    sweep_stale_tmp()
    ensure_ready()

    online_before, portal_before = check_online(src)

    # 校园网护栏（判据唯一来源：campus_ssid_state，方案 §7）。
    # 本机会在宿舍路由 / 手机热点之间切，切过去之后如果照发认证，既白提交又可能
    # 触发门户风控；端口探测那几秒的误判也一并挡掉。
    # 先判"明确不是校园网"→ 立刻跳过（不白等 WAIT_NET）；
    # "读不到 SSID"（UNKNOWN）留到网络就绪之后再判，见下面（那时多半已经能读到）。
    # --force 跳过整套护栏（界面「立即登录」的语义是"我说了算，强制提交一次"）。
    cur_ssid = current_ssid()
    ssid_state = campus_ssid_state(cur_ssid)
    if (not force) and ssid_state == CAMPUS_OFF:
        log("当前 SSID 是 %s，不在校园网（%s…）范围，跳过本次认证"
            % (cur_ssid, " / ".join(CAMPUS_SSID_PREFIXES)))
        return finish(RESULT_SKIPPED, extra={"reason": "not-campus"}, ssid=cur_ssid)

    if online_before and not force:
        log("当前已在线，什么都不做（SSID %s）" % (cur_ssid or "读不到"))
        return finish(RESULT_ONLINE, ssid=cur_ssid)       # 正常情况：什么都不做

    user, pwd = get_credentials(conf)
    if not user or not pwd:
        log("尚未配置账号密码，请运行：python autologin.py --set-password")
        # D4：以前这里裸 `return RC_NO_CREDENTIAL`，绕过唯一收尾（方案 §5）——
        # 开机首轮若没配账号，state.json 里连"跑过一轮"都看不到。
        # 现在照落状态，退出码**仍是 rc=1**（与 D3 同一条裁定：1 = "环境没就绪"，
        # 界面 / README / 自检据此引导用户去 --set-password）。
        # 结果记 skipped 而不是 failed：不写退避、不递增 fail_streak。
        finish(RESULT_SKIPPED, extra={"reason": "no-credential"}, ssid=cur_ssid)
        return RC_NO_CREDENTIAL

    # 失败退避（方案 §4）：上一次认证失败之后的一段时间内不再自动提交。
    # --force 不受它限制 —— 用户主动点「立即登录」就照做。
    if not force:
        st_now = load_state()
        next_at = int(st_now.get("next_attempt_at") or 0)
        if next_at and time.time() < next_at:
            # 2026-10-03 F6：接管退避与失败退避分开说（判据与理由见
            # `watch_manager.py` 退避闸门处的注释）。⚠ 两种文案都含"退避"二字。
            if st_now.get("last_result") == RESULT_TAKEOVER_NEED:
                log("上次是「账号在别处在线」，接管退避中（takeover backoff，还剩 %d 秒）"
                    "—— 本轮跳过；换了网络会立即重试" % int(next_at - time.time()))
            else:
                log("上次认证失败，失败退避中（还剩 %d 秒）—— 本轮跳过，不重复提交"
                    % int(next_at - time.time()))
            return finish(RESULT_SKIPPED,
                          extra={"reason": "backoff", "next_attempt_at": next_at},
                          ssid=cur_ssid)

    # 开机/刚登录时 WiFi 往往还没关联上，先给网络一点时间再放弃。
    # 预算按**墙钟**算：以前只累加 sleep 的秒数，而每轮探测自己还要等超时，
    # 于是"最多等 90 秒"实际能拖到好几分钟（无网卡时每轮 5s + 探测）。
    # （2026-10-02 起探测改为并发 + deadline 收口，单轮最坏约 1.2 秒。）
    base, params = resolve_portal(src, probe=(online_before, portal_before))
    deadline = time.time() + WAIT_NET_MAX
    while not params.get("wlanuserip") and time.time() < deadline:
        log("还没拿到网络参数（WiFi 可能尚未关联），%d 秒后重试…" % WAIT_NET_STEP)
        time.sleep(WAIT_NET_STEP)
        # 这一轮只是"等等看"，探测用短超时：能不能拿到 wlanuserip 主要看
        # 网卡起来后 local_ip() 有没有值，不必每轮都等满
        base, params = resolve_portal(
            src, probe=check_online(src, timeout=WAIT_NET_PROBE_TIMEOUT))
        if ssid_state == CAMPUS_UNKNOWN:
            # 刚才读不到 SSID（多半网卡还没就绪）：趁等待的空隙再读一次。
            # 未知网络**不猜**（方案 §7），这里只是"给它一次机会"。
            cur_ssid = current_ssid()
            ssid_state = campus_ssid_state(cur_ssid)
    if not params.get("wlanuserip"):
        log("无法确定 wlanuserip，请确认已连接校园网 WiFi")
        # D3（裁定见《批次B-D-决策记录》D-D2）：这里**故意**让 result=skipped 而 rc=1。
        # rc=1 的语义是"环境没就绪"（README / RC_TEXT[1] / 界面文案都这么定义），
        # 真实原因由 state 里的 reason="no-portal-params" 区分；不为它新增 rc=5
        # （方案 §23.1 只定义 0–4）。用例 B6.13 同时断言 rc 与 result/reason，
        # 免得以后有人"顺手统一"成 rc=4 却没人发现。
        finish(RESULT_SKIPPED, extra={"reason": "no-portal-params"}, ssid=cur_ssid)
        return RC_NO_CREDENTIAL

    # 未知网络（读不到 SSID）且已经给过网络就绪的时间 → 按策略不自动提交（方案 §7）。
    # 放在这里而不是入口最前面：开机时网卡常常还没就绪，太早判会把正常场景挡掉。
    if (not force) and ssid_state != CAMPUS_ON:
        if ssid_state == CAMPUS_OFF:
            log("当前 SSID 是 %s，不在校园网范围，跳过本次认证" % cur_ssid)
            reason = "not-campus"
        else:
            log("读不到当前 SSID（未知网络）：按策略不自动提交认证。"
                "若确认在校园网，可点界面「立即登录」或跑 --force 强制一次")
            if campus_ip_hint(local_ip()):
                log("（出口 IP 看起来像校园网段，但那只作诊断，不作为放行依据）")
            reason = "unknown-network"
        return finish(RESULT_SKIPPED, extra={"reason": reason}, ssid=cur_ssid)

    # 本机经常在校园网和别的有外网的网络（手机热点/宿舍路由）之间来回切，
    # 切换的那几秒探测会失败。先复查几次，别把"正在漫游"当成"校园网掉线"就发认证。
    #
    # 注意 --force：它的语义是"忽略在线状态，强制重新认证一次"（界面「立即登录」按钮
    # 走的就是它）。所以强制模式下必须跳过这道复查闸门，否则已在线时会在这里直接
    # 返回 online，do_login 一次都不会被调用 —— 用户以为认证过了，其实什么都没发生。
    confirm_deadline = time.time() + OFFLINE_CONFIRM_BUDGET
    for i in range(OFFLINE_CONFIRM_TRIES if not force else 0):
        if i:
            left = confirm_deadline - time.time()
            if left <= 0:                       # 预算用完：就按"仍然离线"往下走
                break
            # 指数回退 4 → 8 → …，但绝不越过总预算
            time.sleep(min(OFFLINE_CONFIRM_STEP * (2 ** (i - 1)), left))
        left = confirm_deadline - time.time()
        if left <= 0:
            break
        # 探测单轮最坏 = `PROBE_TOTAL_DEADLINE`（并发后与探针个数**解耦**）：
        # 按剩余预算把它压住。⚠ 2026-10-02 之前这里还除以 `len(PROBE_URLS)` ——
        # 那是**为串行分时**写的（一次探测最坏要串行跑完 3 个地址）。并发之后
        # 再除就等于把每轮预算压成 1/3，复查块会**过早认输**、行为被悄悄改掉。
        tmo = max(1, min(PROBE_TIMEOUT, int(left)))
        ev = check_online(src, timeout=tmo, with_evidence=True)
        if ev.as_pair()[0]:
            log("复查后网络已经通了（刚才是切换网络的短暂中断），本次不登录")
            return finish(RESULT_ONLINE, ssid=cur_ssid)
        if not ev.has_response:
            # 三个探针**一个真实响应都没有** ⇒ 再等下去也不会有。
            # ⚠ 这恰恰是**未认证的典型形态**（包被静默丢弃）—— 本项目的三个探针
            #   全是外网地址，见 `ProbeEvidence` 类 docstring 与 `probe.py:208-219`
            #   里同款判据 `has_response = any(k != "none" …)` 的注释。
            #   · 它**不是**"切网络中"那种情况 —— 切到别的网络时能上外网、会拿到 200；
            #   · 也不是"弱证据"（404 / 非门户 3xx）—— 那也算真实响应，仍值得等。
            # 所以提前收口是安全的：等到点也不会变成在线，只会白睡 4s + 8s。
            # ⚠ 已认证的分支在上面已 return，本路径**完全不影响"已在线"**。
            log("复查探针无响应（未认证的常见形态：三址全黑洞），不再等待，转入认证")
            break

    # ---- 全局认证互斥（方案 §6）：守望 / 界面 / CLI 三路，同一时刻只能有一个在认证 ----
    # 拿不到就**本轮跳过**（退出码 4），不排队、不重复提交：
    # 用户点「立即登录」正好撞上守望在认证时，界面会提示"已有认证在跑"。
    login_lock = _NamedMutex(LOGIN_MUTEX, timeout=0)
    with login_lock:
        if not login_lock.acquired and not login_lock.degraded:
            log("已有另一个认证在跑（%s），本轮跳过（不重复提交）" % LOGIN_MUTEX)
            return finish(RESULT_SKIPPED, extra={"reason": "login-busy"},
                          ssid=cur_ssid)

        # 记下动手前的网络身份，认证完要核对没换过网络（见下面的成功判定）。
        # SSID 直接用本轮已经读到的那份，不再多起一次 netsh（P2-2）。
        ident_before = net_identity(src, ssid=cur_ssid)

        if online_before:
            log("强制模式：当前在线仍重新提交认证（账号 %s，门户 %s）"
                % (mask_account(user), base))
        else:
            log("检测到未认证，开始登录（账号 %s，门户 %s）"
                % (mask_account(user), base))
        last_msg, stuck, takeover = "", False, False
        for attempt in range(1, 4):
            last_msg, stuck, takeover = do_login(base, params, user, pwd, src)
            # 2026-04：已确定终止的状态**不再等**那 2.5 秒。
            #   `stuck`（验证码过不去）与 `takeover`（账号在别处在线）由 `do_login`
            #   直接给出，下面 `if takeover or stuck: break` 一定会退出本轮 ——
            #   等下去拿不到任何新信息，纯属无效等待（实测每次 2.5 秒）。
            # ⚠ **`check_online` 仍要跑**（见下）：它承担「其实已经联网了」的兜底判定
            #   —— 标称 stuck/takeover 但实际已联网时，必须走 `RESULT_LOGIN_OK`
            #   那条分支。所以这里只跳过 sleep，不动任何检查的顺序与调用。
            if not (stuck or takeover):
                time.sleep(2.5)
            # P2-1①：这次探测的结果**留着给重试用**。以前重试前又调一次
            # `resolve_portal(src)`（不带 probe），它内部还要再探一遍 ——
            # 真离线时那就是 3 次纯白等的探测（重试只有 3 次，第 3 次后面
            # 那次解析更是完全没人用）。
            probe_after = check_online(src)
            if probe_after[0]:
                ident_after = net_identity(src)
                if ident_after != ident_before:
                    # "能上外网"是另一个网络给的，不能算作校园网认证成功
                    log("认证过程中网络变了：%s → %s —— 现在的网络不是刚才那个，"
                        "无法确认是校园网认证成功（很可能只是切到了另一个本身能上网的网络）"
                        % (_ident_str(ident_before), _ident_str(ident_after)))
                    return finish(RESULT_UNCONFIRMED, ident=ident_after,
                                  extra={"was": _ident_str(ident_before),
                                         "now": _ident_str(ident_after)})
                if online_before and force:
                    log("已重新提交认证（原本在线，本次为强制模式）")
                else:
                    log("登录成功，网络已恢复 ✓")
                # 流水的 ssid 记**本机实际连的 Wi-Fi 名**（ident_after 就是刚核对过换网
                # 的那份身份），不再用门户参数里的 ssid 冒充（见 _ssid_for_record）
                return finish(RESULT_LOGIN_OK, ident=ident_after, params=params)
            if takeover or stuck:
                break
            if any(k in (last_msg or "") for k in DETERMINISTIC_FAIL_HINTS):
                log("门户回的是「%s」——确定性失败，不再重试（先核对账号密码）"
                    % (last_msg or "").strip()[:60])
                break
            if attempt >= 3:
                # 2026-04：这是**最后一次**尝试，下面那两步是为「准备下一次重试」服务的
                #   （sleep 2 秒 + 重新解析门户参数），而循环马上就要结束 ——
                #   没有下一次。⚠ 顺带说明 `resolve_portal` 在这里**纯内存解析、不联网**，
                #   它的结果 `base/params` 在循环外只被 `takeover`/`stuck` 分支的
                #   `prompt_manual_login` 用到，而那两个分支都在上面的 break 处离开了，
                #   所以这一次的解析结果确定无人使用。
                break
            log("第 %d 次后仍未联网，重试…" % attempt)
            time.sleep(2)
            base, params = resolve_portal(src, probe=probe_after)

        if takeover:
            log("账号已在别处在线（例如手机也连着），门户在等你确认「是否继续操作」。"
                "确认会踢掉那台设备，脚本不擅自替你决定 —— 已打开门户，点一次“确认”即可")
            prompt_manual_login(portal_index_url(base, params))
        elif stuck:
            prompt_manual_login(portal_index_url(base, params))
        elif any(k in (last_msg or "") for k in DETERMINISTIC_FAIL_HINTS):
            log("提示：门户认为账号或密码不对。可用 --set-password 重新录入；"
                "或先打开门户确认能正常登录（例如密码改过、账号被停用）")
        # 2026-04：`last_msg` 为空 ⇒ 门户根本没给回执，最常见原因是**网络未通**
        #   （探针三址全黑洞），其次才是账号密码。以前笼统说"请检查账号密码"，
        #   会把排障引向错误方向（P2 #2，发布审计）。
        log("登录未成功：%s" % (last_msg or
            "未拿到门户明确回执（最常见：网络未通/门户未响应；若反复出现再核对账号密码）"))
        result = RESULT_TAKEOVER_NEED if takeover else RESULT_FAILED
        if result == RESULT_FAILED:
            st_prev = load_state()
            streak = int(st_prev.get("fail_streak") or 0) + 1
            log("已进入失败退避：%d 秒后才会再次自动尝试（第 %d 次连续失败）"
                % (next_backoff(streak), streak))
        elif takeover:
            # 2026-10-03 F6：接管这条路原先**一句日志都没有**（只有失败路径有）——
            # 用户看到"半小时没动静"却不知道在等什么。具体秒数由 store 落库时
            # 按网络身份决定，这里只说清"在等什么、什么时候能重试"。
            # ⚠ 措辞注意：`account_masked_at_log_points` 门禁是**按文本扫描**的，
            #   本行刻意不含它扫描的那个字面组合（同 B9.6 的坑：注释里写"不要写 X"
            #   也会被扫成 X）。
            log("已进入接管退避：门户说该账号已在别处在线，本轮不重复提交"
                "（反复提交会把别处的会话踢来踢去）；换了网络身份会立即再试")
        return finish(result, message=last_msg, ssid=cur_ssid, ip=None)
