"""portal/captcha.py

门户协议层：AILK 门户探测、RSA 加密、验证码 OCR、登录提交。

由 src/autologin.py 机械搬移而来（2026-10-01 分层重构），
**函数体未做任何改写**；跨模块依赖由工具按 AST 引用自动生成。
"""

import json
import os
import re
import shutil
import sys
import time

from core.constants import (BASE_DIR, CAPTCHA_CODE_DIGITS, CAPTCHA_TIMEOUT,
                            OCR_RETRY_COOLDOWN, ROOT_DIR, _CREATE_NO_WINDOW)
from core.logio import log
from network.http import http


_ocr_engine = None
_ocr_failed_at = 0.0            # 上次"放弃识别"的时间戳（0 = 还没放弃过）；见 OCR_RETRY_COOLDOWN
def get_captcha_token(portal_base, jar, source_ip, referer):
    # P2-1③：取码单独用小超时（CAPTCHA_TIMEOUT），不要跟探测一样硬等 8 秒
    st, _, body = http("POST", "%s/generateVerifyCode.wlan" % portal_base,
                       data=b"", source_ip=source_ip, jar=jar,
                       timeout=CAPTCHA_TIMEOUT,
                       headers={"Referer": referer})
    if body:
        try:
            return json.loads(body.decode("utf-8", "ignore")).get("verifyCode", "")
        except Exception:
            return ""
    return ""
def get_captcha_image(portal_base, token, jar, source_ip, referer):
    # P2-1③：同上 —— 拿一张图而已，慢就该早点换下一轮，别把每轮拖到 8 秒
    st, _, data = http("GET", "%s/imgVerifyCode.wlan?code=%s" % (portal_base, token),
                       source_ip=source_ip, jar=jar, timeout=CAPTCHA_TIMEOUT,
                       headers={"Referer": referer})
    return data if (st == 200 and data) else None
#: 子进程里跑的识别片段。
#:
#: ⚠ 2026-10-04：这里内联了**与 `digits_only_decode()` 等价**的受限数字解码
#:   （子进程拿不到父进程的函数，只能复制一份）。**两处必须同步修改** ——
#:   改动其中一处时，请一并改另一处，否则"进程内"与"子进程"两条路径行为不一致。
#:   之所以要一起改：`_call_engine` 已经走了受限解码，若子进程还返回通用结果，
#:   同一个验证码在两种解释器环境下会给出不同的码。
#: 取不到 probability（老版本 ddddocr）时自动退回通用结果，能力不降级。
_OCR_SNIPPET = """\
import sys, ddddocr
o = ddddocr.DdddOcr(show_ad=False)
r = o.classification(open(sys.argv[1], 'rb').read(), probability=True)
DIG = '0123456789'
def _row(step):
    v = step
    if getattr(v, 'ndim', 1) > 1:
        return v[0]
    if isinstance(v, (list, tuple)) and v and isinstance(v[0], (list, tuple)):
        return v[0]
    return v
out = None
if isinstance(r, dict) and r.get('charset') and r.get('probabilities'):
    cs = r['charset']
    allow = [0] + [i for i in range(len(cs)) if cs[i] in DIG]
    seq = []
    for step in r['probabilities']:
        v = _row(step)
        bi, bv = 0, None
        for i in allow:
            try:
                val = v[i]
            except Exception:
                continue
            if bv is None or val > bv:
                bv, bi = val, i
        seq.append(bi)
    buf = []
    prev = -1
    for k in seq:
        if k != prev:
            if k:
                buf.append(str(cs[k]))
            prev = k
    out = ''.join(buf)
sys.stdout.write(out if out else (r.get('text', '') if isinstance(r, dict) else str(r)))
"""
_CODE_RE = re.compile(r"^[0-9A-Za-z]{1,8}$")
def _looks_like_code(s):
    return bool(s) and bool(_CODE_RE.match(s))
#: 本门户验证码的形态：**N 位纯数字**（`CAPTCHA_CODE_DIGITS`，实测 4/4 例都是 4 位）。
#:
#: 与上面 `_looks_like_code` 的**分工要说清**，两者别互相替代：
#:   · `_looks_like_code` 是**反垃圾**：ddddocr 出错时会把帮助信息打到 stdout，
#:     它只负责把"报错文本"挡掉，所以故意宽松（`aB3x`、`0`、`12345678` 都算通过）。
#:   · `_looks_like_portal_code` 是**形态校验**：用来在提交前认出"这次识别明显没认对"
#:     （实测出现过 `06z`：3 位、还带字母）—— 那就别提交，换一张图重识别。
_CODE_DIGITS_RE = re.compile(r"^[0-9]{%d}$" % int(CAPTCHA_CODE_DIGITS))
def _looks_like_portal_code(s):
    """像不像**本门户**的验证码（N 位纯数字）。只作"要不要先提交"的软判据。"""
    return bool(s) and bool(_CODE_DIGITS_RE.match(s))


#: 本门户验证码的字符集（2026-10-04 实测 30/30 张都是 4 位纯数字）。
_DIGITS = "0123456789"


def _prob_row(step):
    """把某个时间步的概率取成**一维**（兼容 list / numpy、`[[...]]` 与 `[...]`）。

    ⚠ 刻意 **不 import numpy**：只用 `ndim` 属性判断（numpy 有、list 没有），
    这样既不引入依赖，又能吃下不同版本 ddddocr 返回的嵌套形态。
    """
    v = step
    if getattr(v, "ndim", 1) > 1:
        return v[0]
    if isinstance(v, (list, tuple)) and v and isinstance(v[0], (list, tuple)):
        return v[0]
    return v


def digits_only_decode(result):
    """把 `classification(img, probability=True)` 的结果按「blank ∪ 0-9」做**受限 CTC 解码**。

    返回解码出的字符串；**拿不到概率信息时返回 None**（调用方回退通用解码）。

    ⚠⚠ **这不是 `set_ranges("0123456789")`** —— 两者常被混为一谈，机制完全不同：
      · `set_ranges(0)` 限制的是**模型的输出字符集**。本数据上实测**有害**：
        模型把"被判为非数字"的那一位**直接丢掉** ⇒ `6Q77` → `677`（**少一位**，
        形态校验必挂）。
      · 本函数只在**解码阶段收窄搜索空间**：模型输出一个字都没变，只是把
        "在全部 8210 个字符类里取 argmax"改成"在 blank 与 10 个数字里取 argmax"。
        同一张图 `6Q77` → `6077`（正确）。
    📊 实测收益：整串准确率 **86.7% → 93.3%**（30 张真实样本，人工判读做真值）。

    ⚠ 它**不做任何猜测**：解出几位就是几位，不会为了凑 4 位而编字符。
    对"模型完全认错"或"漏字符"的样本救不了（那不属于字形混淆）。
    """
    if not isinstance(result, dict):
        return None            # 该版本不支持 probability ⇒ 交给调用方回退
    charset = result.get("charset")
    probs = result.get("probabilities")
    if not charset or not probs:
        return None
    # 候选索引：blank（charset[0]）+ 所有数字字符
    allow = [0]
    try:
        n = len(charset)
    except TypeError:
        return None
    for i in range(n):
        try:
            if charset[i] in _DIGITS:
                allow.append(i)
        except (TypeError, IndexError):
            break
    out = []
    prev = -1
    for step in probs:
        v = _prob_row(step)
        best_i, best_v = 0, None
        for i in allow:
            try:
                val = v[i]
            except (IndexError, TypeError):
                continue
            if best_v is None or val > best_v:
                best_v, best_i = val, i
        k = best_i                      # 0 = blank（本身也在 allow 里参与比较）
        if k != prev:
            if k != 0:
                try:
                    out.append(str(charset[k]))
                except (TypeError, IndexError):
                    pass
            prev = k
    return "".join(out)


def _normalize_python_exe(path):
    """把解释器路径按方案 §25 归一化成 `python.exe`（`pythonw.exe` → `python.exe`）。

    为什么要归一化：① `python_path.txt` 里存的正是 **pythonw.exe**（安装.bat 写的）；
    ② OCR 子进程靠 **stdout** 回传识别结果，而 pythonw 在无控制台/某些启动方式下
    拿不到 stdout。归一化后目标不存在就退回原路径（由调用方用 os.path.isfile 过滤）。
    """
    if not path:
        return None
    p = str(path).strip().strip('"')
    if not p:
        return None
    low = p.lower()
    if low.endswith("pythonw.exe"):
        cand = p[: -len("pythonw.exe")] + "python.exe"
        if os.path.isfile(cand):
            return cand
    return p
def _read_python_path_hint():
    """读 `<脚本目录>\\python_path.txt`（安装.bat 写下的解释器路径）；读不到返回 None。

    容错优先（D20）：文件缺失 / 编码坏 / 全是空行 / 内容不是路径 —— 一律返回 None，
    绝不抛。返回**第一条非空行**（去掉可能的引号），是否存在由调用方判断。
    """
    try:
        with open(os.path.join(BASE_DIR, "python_path.txt"), encoding="utf-8") as fh:
            for line in fh:
                s = line.strip().strip('"')
                if s:
                    return s
    except Exception:               # noqa: BLE001 —— 缺文件/坏编码都只是"没有提示"
        return None
    return None
def _ocr_interpreter_candidates():
    """可用于跑 ddddocr 子进程的解释器候选（方案 §25 的三级链，D20）。

    顺序即优先级，返回 `[(级别说明, python.exe 路径)]`：
      ① 项目 `.venv\\Scripts\\python.exe`（安装验证码识别.bat 建的环境）
      ② `python_path.txt` 里记的解释器（用户可能装在**别的**解释器里，含系统 Python）
      ③ 系统 `python`（`shutil.which` 选得到才用）
    过滤规则：归一化后为空 / 路径不存在 / 与前面重复（同文件不同写法）→ 跳过；
    Windows 商店的 `WindowsApps\\python.exe` 是"启动就弹商店"的占位程序，不算可用解释器。
    """
    raw = (
        ("项目 .venv", os.path.join(ROOT_DIR, ".venv", "Scripts", "python.exe")),
        ("python_path.txt 记的解释器", _read_python_path_hint()),
        ("系统 python", shutil.which("python")),
    )
    out = []
    seen = set()
    for level, p in raw:
        p = _normalize_python_exe(p)
        if not p:
            continue
        p = p.strip()
        low = os.path.normcase(p)
        if "\\windowsapps\\" in low:      # 商店占位程序：选了也会弹商店，直接不算
            continue
        try:
            key = os.path.normcase(os.path.abspath(p))
        except Exception:                 # noqa: BLE001 —— 畸形路径（含 NUL 之类）
            continue
        if key in seen or not os.path.isfile(p):
            continue
        seen.add(key)
        out.append((level, p))
    return out
def _ocr_with_bundled_venv(image_bytes):
    """按解释器候选链跑一次 OCR 子进程；全部失败返回 None（**不抛**）。

    为什么改成链（D20 / 方案 §25）：以前只认 `<脚本目录>\\.venv\\Scripts\\python.exe`，
    用户若在**别的**解释器里装过 ddddocr（`python_path.txt` 记的那个、或系统 Python），
    这里直接 `return None` → 明明能识别却白降级成"弹浏览器手动登录"。
    现在按 `_ocr_interpreter_candidates()` 的顺序逐个试：候选不存在/跑不起来/
    输出不是验证码形态 → 试下一个；全不行才返回 None（调用方行为不变）。
    路径一律 **list 传参**（含空格 / 中文的路径不能拼字符串）。

    注意：函数名是历史遗留（`_with_bundled_venv` 来自"只认 .venv"的年代），
    现在它跑的是整条候选链；改名会牵动按名字包桩的量测脚本，故保留。
    """
    cands = _ocr_interpreter_candidates()
    if not cands:
        log("验证码识别：没有可用解释器（.venv / python_path.txt / 系统 python 都没有）")
        return None
    tmp = None
    try:
        import subprocess
        import tempfile
        fd, tmp = tempfile.mkstemp(suffix=".jpg", prefix="cap_")
        with os.fdopen(fd, "wb") as f:
            f.write(image_bytes)
        last_err = ""
        for level, exe in cands:
            try:
                r = subprocess.run([exe, "-c", _OCR_SNIPPET, tmp],
                                   capture_output=True, timeout=90,
                                   creationflags=_CREATE_NO_WINDOW)
            except Exception as e:        # noqa: BLE001 —— 起不来就换下一个候选
                last_err = "%s 起动失败：%s" % (exe, e)
                log("验证码识别：%s（换下一个解释器）" % last_err)
                continue
            out = (r.stdout or b"").decode("utf-8", "ignore").strip()
            if _looks_like_code(out):
                # 日志带上**实际用了哪个解释器**（级别 + 路径），方便排障（D20-4）
                log("验证码由 %s 识别（%s）：%s" % (level, exe, out))
                return out
            # 注意：ddddocr 出错时会把**帮助信息打到 stdout**（不是 stderr），
            # 所以不能拿 stdout 非空就当识别成功，必须校验形态，否则会把报错文本当验证码提交。
            if out:
                log("验证码识别返回了非验证码内容，已忽略（%s）：%s"
                    % (exe, out[:160].replace("\n", " ")))
            # 子进程带堆栈退出时，把末尾两行也记下来便于定位
            err = (r.stderr or b"").decode("utf-8", "ignore")
            tail = [ln for ln in err.splitlines() if ln.strip()][-2:]
            if tail:
                last_err = " / ".join(t.strip()[:160] for t in tail)
                log("验证码识别子进程报错（%s）：%s" % (exe, last_err))
        log("验证码识别：%d 个候选解释器都试过了，都不行%s"
            % (len(cands), ("（最后一条：%s）" % last_err) if last_err else ""))
        return None
    except Exception:
        return None
    finally:
        if tmp:
            try:
                os.remove(tmp)
            except Exception:
                pass
def _call_engine(engine, image_bytes):
    """调一次识别并校验形态；不是"像验证码"的字符串一律当失败。

    2026-10-04：改为**优先走受限数字解码**（`digits_only_decode`）——
    能拿到 probability 就用它，拿不到（老版本 / 抛异常）就退回通用解码。
    两条路都必须过 `_looks_like_code`（反垃圾），原有的行为约束一个字不变。
    """
    raw = ""
    code = ""
    try:
        r = engine.classification(image_bytes, probability=True)
    except Exception:                                        # noqa: BLE001
        r = None
    if isinstance(r, dict):
        raw = str(r.get("text") or "").strip()
        decoded = digits_only_decode(r)
        code = raw if decoded is None else decoded
        if code and code != raw:
            # ⚠ "改码"发生的**唯一**证据。B4.44 的封印（识别= 与 提交= 恒等）
            #   靠这一行保持可追溯：真要查"码为什么和识别结果不一样"，看这条日志。
            log("验证码解码：通用=%r → 受限数字解码=%r" % (raw, code))
    if not code:
        # 概率路径不可用（旧版本 / 异常 / 解出空串）⇒ 退回通用解码，保持能力不降级
        try:
            code = (engine.classification(image_bytes) or "").strip()
        except Exception:                                    # noqa: BLE001
            return None
    return code if _looks_like_code(code) else None
def ocr_captcha(image_bytes):
    """识别验证码：优先用当前解释器里的 ddddocr，其次用子进程（解释器候选链，D20）。

    第二条路按方案 §25 试 `.venv` → `python_path.txt` → 系统 python（见
    `_ocr_interpreter_candidates`）；哪一级命中、用的是哪个解释器，由
    `_ocr_with_bundled_venv` 自己写进日志。
    两条路都不通时返回 None（不抛异常），调用方会回退到“弹浏览器手动登录”。

    ⚠ 失败不是"永远不再试"（方案 §21，P1-11）：放弃后进入 `OCR_RETRY_COOLDOWN`
    冷却，到点自动再给一次机会 —— 以前是一个 `_ocr_failed` 布尔量一票否决到进程
    重启，用户中途把识别组件装好了、或当时只是一次临时失败，都只能重启程序才恢复。
    """
    global _ocr_engine, _ocr_failed_at
    if _ocr_failed_at:
        waited = time.time() - _ocr_failed_at
        if waited < OCR_RETRY_COOLDOWN:
            return None                # 冷却期内直接放弃：不再白跑一遍子进程
        log("验证码识别冷却结束（%.0f 分钟前放弃过），再试一次"
            % (OCR_RETRY_COOLDOWN / 60.0))
        _ocr_failed_at = 0.0

    # 1) 当前解释器已装 ddddocr（复用已加载的模型，最快）
    if _ocr_engine is not None:
        return _call_engine(_ocr_engine, image_bytes)
    try:
        import ddddocr
        _ocr_engine = ddddocr.DdddOcr(show_ad=False)
        return _call_engine(_ocr_engine, image_bytes)
    except ImportError:
        pass                       # 没装 → 走下面的 .venv
    except Exception:
        pass

    # 2) 子进程：解释器候选链（.venv → python_path.txt → 系统 python，D20）。
    #    命中的级别与解释器路径由 _ocr_with_bundled_venv 记日志（这里不再写死 .venv）。
    code = _ocr_with_bundled_venv(image_bytes)
    if code:
        return code

    _ocr_failed_at = time.time()       # 进冷却：OCR_RETRY_COOLDOWN 秒后再试
    return None
def _ddddocr_in_interpreter(python_exe):
    """某个解释器的 site-packages 里装没装 ddddocr。**只看文件，不跑子进程**。

    返回 True / False / None（连 site-packages 都找不到 → 无法判断）。

    为什么要认虚拟环境的 `Scripts` 目录：`.venv\\Scripts\\python.exe` 的上一级才是
    `<venv>`，包在 `<venv>\\Lib\\site-packages` 而非 `<venv>\\Scripts\\Lib\\...`。
    这一点写错了会得出"项目 .venv 没装 ddddocr"的错误结论 —— 而它明明装了。
    """
    if not python_exe:
        return None
    d = os.path.dirname(os.path.abspath(python_exe))
    if os.path.basename(d).lower() == "scripts":
        d = os.path.dirname(d)                       # <venv>\Scripts\python.exe → <venv>
    cands = [os.path.join(d, "Lib", "site-packages")]
    try:                                             # 非 Windows 布局，仅作兜底
        for sub in os.listdir(os.path.join(d, "lib")):
            cands.append(os.path.join(d, "lib", sub, "site-packages"))
    except OSError:
        pass
    seen = False
    for sp in cands:
        if not os.path.isdir(sp):
            continue
        seen = True
        if (os.path.isdir(os.path.join(sp, "ddddocr"))
                or os.path.isfile(os.path.join(sp, "ddddocr.py"))):
            return True
    return False if seen else None
def ocr_status():
    """OCR 可用性快照（**不跑子进程、不发任何网络请求**）。

    返回 dict：`ok` / `level` / `exe` / `engine` / `cooldown` / `detail`。

    判定顺序**必须与 `ocr_captcha()` 的实际执行顺序一致**，否则面板会撒谎：
    ① 引擎已在本进程加载 → ② 当前解释器装了 ddddocr →
    ③ 候选解释器链里第一个装了 ddddocr 的 → ④ 都没有（或还在失败冷却里）。

    最后一种情况要区分"没装"和"刚失败过"：后者是有救的（`OCR_RETRY_COOLDOWN`
    到了会自动重试），面板把剩余冷却秒数一并报出来，用户才知道不用去装东西。
    """
    global _ocr_engine, _ocr_failed_at
    out = {"ok": False, "level": "", "exe": "", "engine": "", "cooldown": 0,
           "detail": ""}
    if _ocr_engine is not None:
        out.update(ok=True, level="当前解释器", exe=sys.executable, engine="ddddocr",
                   detail="模型已加载，直接识别（最快）")
        return out
    if _ocr_failed_at:
        left = int(OCR_RETRY_COOLDOWN - (time.time() - _ocr_failed_at))
        if left > 0:
            out.update(cooldown=left,
                       detail="上次识别失败，冷却中（还剩 %d 秒）" % left)
            return out
    try:
        import importlib.util
        if importlib.util.find_spec("ddddocr") is not None:
            out.update(ok=True, level="当前解释器", exe=sys.executable,
                       engine="ddddocr", detail="当前解释器已装 ddddocr")
            return out
    except Exception:                                # noqa: BLE001 —— 父包缺失等
        pass
    tried = []
    mark = {True: "有", False: "无", None: "未知"}
    for level, exe in _ocr_interpreter_candidates():
        state = _ddddocr_in_interpreter(exe)
        tried.append("%s（%s）" % (level, mark.get(state)))
        if state:
            out.update(ok=True, level=level, exe=exe, engine="ddddocr(子进程)",
                       detail="由「%s」拉起 OCR 子进程" % level)
            return out
    if not tried:
        out["detail"] = "没有可用解释器（.venv / python_path.txt / 系统 python 都没有）"
    else:
        out["detail"] = ("候选解释器都没装 ddddocr（%s）—— 可运行「安装验证码识别.bat」"
                         % "、".join(tried))
    return out
