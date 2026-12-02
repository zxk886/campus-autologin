"""portal/login.py

门户协议层：AILK 门户探测、RSA 加密、验证码 OCR、登录提交。

由 src/autologin.py 机械搬移而来（2026-10-01 分层重构），
**函数体未做任何改写**；跨模块依赖由工具按 AST 引用自动生成。
"""

import http.cookiejar as _cookiejar
import json
import os
import threading
import time

from core.constants import BASE_DIR, CAPTCHA_CODE_DIGITS, MANUAL_PROMPT_COOLDOWN
from core.crypto import encrypt_password
from core.logio import log
from database.repository import update_state
from network.http import http
# 2026-10-02 阶段 1：回执判定规则（extract_msg / needs_takeover）已搬去
# `domain/policy.py`，这里只做再导出 —— 之前它们和真正发 HTTP 的 `_submit_login()`
# 住在同一个模块，"规则"和"IO"搅在一起，想单独验规则就得先把 HTTP 栈搬进测试。
from domain.policy import _MSG_RE, _TAG_RE, _TAKEOVER_MARKERS, extract_msg, needs_takeover  # noqa: F401
from portal.captcha import (get_captcha_image, get_captcha_token,
                            _looks_like_portal_code, ocr_captcha)
from portal.probe import portal_index_url


def _submit_login(portal_base, params, username, enc_pwd, verify_code, token,
                  jar, source_ip, referer):
    payload = {
        "loginmode": "static",
        "passType": "1",
        "wlanAcName": params.get("wlanacname", ""),
        "wlanAcIp": params.get("wlanacip", ""),
        "wlanUserIp": params.get("wlanuserip", ""),
        "ssid": params.get("ssid", ""),
        "userName": username,
        "userPwd": enc_pwd,
        "verifyCode": verify_code,
        "verifyHidden": token,
    }
    st, _, body = http("POST", "%s/portalLogin.wlan" % portal_base, data=payload,
                       source_ip=source_ip, jar=jar, headers={"Referer": referer})
    html = (body or b"").decode("utf-8", "ignore")
    return extract_msg(html), html
#: `do_login` 的调用轮次（2026-10-03 新增）。
#:
#: 为什么需要它：外层 `login_manager.ensure_login` 也有一个 `for attempt in 1..3`，
#: 两层都用 `"第 %d 次"` 的措辞打日志 ⇒ 日志里会出现**两行"第 1 次验证码识别结果"**
#: （实测2026-10-03 19:34），让人误以为计数器有 bug。
#: 真实原因：内层 `do_login` 在收到"不含验证码字样"的回执（如 `Errorcode: 20`）时
#: **首轮就 return**（见下方 `if "验证码" not in msg`），外层随即重试 ⇒ 内层归零。
#: 现在日志读成 `第2轮#1` —— 外层轮次 + 内层轮次，一眼可辨。
_do_login_seq = 0


#: 被门户拒掉的验证码图存到哪（2026-10-03 新增，纯诊断用）。
#: 名字带 `_last_` 前缀 ⇒ 每次覆盖只留最新一张，不堆积。
#: ⚠ 刻意**不在模块级拼死**：`BASE_DIR` 是验收沙箱重定向的把手
#:   （`A.BASE_DIR = <沙箱>`），模块级求值会把它**钉死在生产 data/**。
#:   同 `portal/captcha.py:97` 的做法：函数内读模块属性。
REJECTED_CAPTCHA_NAME = "last_rejected_captcha.jpg"


def _save_rejected_captcha(img):
    """把被拒那一轮的验证码图落盘，**只作诊断物证**。

    为什么值得落盘：门户回「验证码错误」时，日志无法区分三种原因
    （OCR 认错 / token 空或过期 / 图取错），而**看一眼图**就能一次性定案
    （判据见调用处注释）。这是唯一能 100% 确认的办法。

    落盘方式照 `core/atomic.py` 的模式：独占临时名 + `os.replace` 原子替换。
    ⚠ 这里**不能**直接复用 `write_json_atomic`——它是 JSON 专用（`json.dump`），
    二进制得自己写一份；模式（临时名带 pid/tid、失败抛）保持一致。
    ⚠ 整段包try：存图是**纯诊断**，绝不能因为写不动文件而让登录失败。
    """
    # ⚠ 运行期再读 `BASE_DIR`（模块属性），这样沙箱重定向才生效。
    path = os.path.join(BASE_DIR, REJECTED_CAPTCHA_NAME)
    tmp = "%s.%d.%d.tmp" % (path, os.getpid(), threading.get_ident())
    try:
        with open(tmp, "wb") as f:
            f.write(img)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass                      # fsync 失败无所谓：反正是诊断产物
        os.replace(tmp, path)
        return True
    except Exception:                # noqa: BLE001 —— 诊断产物，失败就放弃
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False


def _round_tag():
    """本轮 `do_login` 是第几次被调用（用于日志，跨线程不敏感：只是给人读的）。"""
    return "第%d轮" % _do_login_seq


def do_login(portal_base, params, username, password, source_ip=None):
    """返回 (门户消息, 是否卡住需人工处理, 是否属于「账号已在别处在线」)。

    第三种情况单列，是因为它**不是密码问题**：服务端已经认了这个账号密码，
    只是在等一句「要不要踢掉原来的会话」。自动踢会断掉用户另一台设备，
    所以脚本只提示、不擅自操作。

    ## 行为变化（2026-10-03）：**token 为空时不再往下走**

    `get_captcha_token` 任何异常都返回 `""`（`captcha.py:41-46`），而
    `get_captcha_image` 只看 `st == 200`。所以 token 为空时会发生这一条错路：
    取一张 `?code=`（空 code）的图 → OCR 照样吐出 4 位数字 → 带**空 `verifyHidden`**
    提交 → 门户必回 `Errorcode: 0001`「验证码错误」。
    ⚠ 这个回执与"OCR 认错"在日志上**完全一样**，事后无法区分（见下方诊断日志）。

    现在多一道校验：token 为空 ⇒ 本轮**直接跳过、不提交**，换下一轮重新取。
    这是纯改进：省一次白跑的往返，也省一次门户的失败/风控计数。
    """
    global _do_login_seq
    _do_login_seq += 1
    referer = portal_index_url(portal_base, params)
    jar = _cookiejar.CookieJar()
    http("GET", referer, source_ip=source_ip, jar=jar)          # 建立会话
    enc_pwd = encrypt_password(password)

    # 本门户的登录页**始终带验证码**（实测 index.wlan 内嵌 generateVerifyCode，
    # 且 generateVerifyCode.wlan 无需任何失败提交即可取到码）：
    # 正常路径直接「取码 → 识别 → 带码提交」，不再先发一次必然失败的空码请求——
    # 既省一次往返，也避免无谓地累加门户的失败/风控计数。
    # 仅当取不到验证码图（或本机没装识别组件）时，才退回空码提交一次，
    # 兼容极少数“本次不需要验证码”的情况。
    msg = ""
    submitted = False          # 至少提交过一次吗（见循环末尾的兜底提交）
    pending = None             # 形态不像验证码的识别结果，留作最后兜底
    for i in range(1, 4):
        token = get_captcha_token(portal_base, jar, source_ip, referer)
        # ⚠ token 为空 ⇒ 后面那张图是 `?code=` 的无效图，带空 verifyHidden 提交
        #   必被门户回「验证码错误」，且与"OCR 认错"在日志上无法区分。
        #   ⇒ 本轮直接跳过、换下一轮重新取（省一次白跑往返 + 一次风控计数）。
        if not token:
            log("验证码[%s#%d]：取码失败（token 为空），本轮不提交，换一张重试"
                % (_round_tag(), i))
            time.sleep(1)
            continue
        img = get_captcha_image(portal_base, token, jar, source_ip, referer)
        code = ocr_captcha(img) if img else None

        if not code:
            if i == 1:                       # 没码可用：空码探一次，确认门户是否要验证码
                msg, _ = _submit_login(portal_base, params, username, enc_pwd, "",
                                       token, jar, source_ip, referer)
                submitted = True
                log("门户返回：%s" % (msg or "（无消息）"))
                if needs_takeover(msg):
                    return msg, True, True
                if "验证码" not in msg:
                    return msg, False, False
                log("服务端要求验证码，但本机没有识别组件 —— "
                    "双击“安装验证码识别.bat”装一次即可自动过验证码")
            return msg, True, False

        # 形态不像本门户的验证码（实测出现过 06z：3 位还带字母）⇒ **不提交**，
        # 换一张图重新识别。为什么要这么做：提交一次错的码，门户会记一次失败、
        # 还会回一句"验证码错误"，等于白烧一次机会与一次风控计数。
        # ⚠ 最后一轮（i==3）不再拦 —— 否则守卫会变成"永远不提交"，那比多提交一次糟得多。
        if i < 3 and not _looks_like_portal_code(code):
            # ⚠ 连 token 一起留着 —— 验证码是**与会话 token 配对**的，拿旧码配新 token
            #   必然被门户拒（那等于白提交，正是这里要避免的事）。
            pending = (code, token)
            log("验证码[%s#%d]：识别=%s 形态不像本门户的验证码（应为 %d 位数字），"
                "本次不提交，换一张重识别"
                % (_round_tag(), i, code, CAPTCHA_CODE_DIGITS))
            time.sleep(0.5)
            continue

        # ⚠ 2026-10-03 诊断增强：一次把「层号 / 码值 / token 指纹 / 图字节数」打全。
        #   `提交=` 与 `识别=` **故意是两个字**——它们当前恒等（同一个 `code` 变量，
        #   下面 `:152` 传的就是它）。并排打出来是为了**锁死这个不变式**：
        #   将来若有人加"二次识别 / 取整 / 改码"，两字段一旦分叉即刻暴露。
        #   `token=` 只打**前 8 位**：足以判断"是不是空 token"与"两轮是否同一个
        #   token"（配对错乱的直接证据），又不至于把整个会话凭据写进日志。
        log("验证码[%s#%d]：识别=%s 提交=%s token=%s 图=%dB"
            % (_round_tag(), i, code, code,
               (str(token)[:8] if token else "空"), len(img or b"")))
        submitted = True
        msg, _ = _submit_login(portal_base, params, username, enc_pwd, code, token,
                               jar, source_ip, referer)
        log("门户返回：%s" % (msg or "（无消息）"))
        # 门户说"验证码错误"时，本轮的图就是**唯一物证**：人工看一眼即可区分
        #   · 图上写的**就是**提交的码 ⇒ 码是对的，被拒因token 空/过期/不配对
        #   · 图上写的**不是**提交的码 ⇒ **OCR 认错**
        #   · 图是空白/花屏 ⇒ 图取错了（token 空时拿到了兜底图）
        # 只在真被拒时写一次，且走临时名 + os.replace（原子），避免半截文件。
        if img and "验证码" in (msg or "") and "错误" in (msg or ""):
            _save_rejected_captcha(img)
        if needs_takeover(msg):
            return msg, True, True
        if "验证码" not in msg:
            return msg, False, False
        time.sleep(1)
    if not submitted and pending is not None:
        # 三轮都没认出"像样"的码：与其空手而归，不如把最后一次识别结果**连同它那张图
        # 的 token** 试一次（配对不能错，否则必然被拒）。
        p_code, p_token = pending
        log("三轮都没识别出像样的验证码，最后用 %r 试一次" % p_code)
        msg, _ = _submit_login(portal_base, params, username, enc_pwd, p_code,
                               p_token, jar, source_ip, referer)
        log("门户返回：%s" % (msg or "（无消息）"))
        if needs_takeover(msg):
            return msg, True, True
    return msg, True, False
def prompt_manual_login(url):
    """验证码过不去时，限频地弹出浏览器让用户手动登录一次。

    ⚠ 写盘必须走 `update_state()`（方案 §5 明令禁止业务函数里裸
    `load_state → 改 → save_state`）：这个函数就在 `main()` 里，而 `main()` 会被
    守望进程与界面（同进程）分别调用，裸读-改-写会互相覆盖。
    限频判断也搬进锁里做（原子 check-and-set）：否则两个写者可能同时通过闸门、
    连开两个浏览器窗口。
    """
    now = time.time()
    claimed = []

    def _claim(st):
        if now - float(st.get("last_manual_prompt") or 0) < MANUAL_PROMPT_COOLDOWN:
            return
        st["last_manual_prompt"] = now
        claimed.append(True)

    if update_state(_claim) is None:
        # 状态没写成功（抢不到锁/写盘失败）：仍把浏览器打开 —— 用户手动登录是兜底通路，
        # 不能因为记不住时间就不给他用；只是限频会失灵，日志里留个痕。
        log("（本次手动登录时间没记进 state.json，限频可能失灵）")
    elif not claimed:
        return False             # 还在冷却期内：不重复弹浏览器
    try:
        os.startfile(url)          # Windows：用默认浏览器打开门户
        log("已打开浏览器，请手动完成一次登录（含验证码），之后就能恢复自动")
        return True
    except Exception as e:
        log("打开浏览器失败：%s" % e)
        return False
