#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""验证码识别 benchmark（**非门禁工具**，独立于 gate.py 的 11 步）。

用途：对一批真实验证码样本，跑「模型 × 预处理 × 解码方式」组合并量化结果。
**门户改版后重跑一次，即可知道识别能力有没有退化。**

⚠ 为什么放在 `tools/` 而不是 `src/`：
  `tests/harness/static_audit.py` 的扫描范围只有
  `src/<PKG_DIRS>/**/*.py` + `src/autologin.py` + `src/selftest.py` + `scripts/*.bat|vbs`，
  `tools/` 不在其中 ⇒ 本文件**不进任何门禁扫描**，也不需要登记
  `PKG_DIRS` / `_PROJECT_PKGS` / `COPY_TREES` / 打包脚本的 `--hidden-import`。
  它同样**不在** `gate.py` 的 STEPS 里 —— 那是刻意的：gate 要保持"离线、零重依赖"，
  而本工具依赖 ddddocr + 样本。

⚠ 关键实现约束：受限数字解码**必须调用生产代码** `portal.captcha.digits_only_decode`，
  否则"测的不是生产行为"，benchmark 就失去意义。

用法示例：
    .venv\\Scripts\\python.exe -B tools\\ocr_benchmark.py --save-errors
    .venv\\Scripts\\python.exe -B tools\\ocr_benchmark.py --models default,beta --decode general,digits
    .venv\\Scripts\\python.exe -B tools\\ocr_benchmark.py --baseline evidence/.../metrics.json
"""
import argparse
import csv
import glob
import hashlib
import io
import json
import os
import re
import statistics
import sys
import time
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

DEFAULT_SAMPLES = os.path.join(ROOT, "evidence", "ocr-benchmark-2026-10-04", "samples")
DIGITS = "0123456789"


# ---------------------------------------------------------------- 预处理

def _pil():
    try:
        from PIL import Image, ImageOps
        return Image, ImageOps
    except Exception:
        return None, None


def _to_png(img):
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    return buf.getvalue()


def pre_orig(b):
    return b


def pre_gray(b):
    Image, _ = _pil()
    if Image is None:
        return None
    return _to_png(Image.open(io.BytesIO(b)).convert("L").convert("RGB"))


def pre_scale2(b):
    Image, _ = _pil()
    if Image is None:
        return None
    im = Image.open(io.BytesIO(b))
    return _to_png(im.resize((im.width * 2, im.height * 2), Image.LANCZOS))


def pre_pad2(b):
    Image, ImageOps = _pil()
    if Image is None:
        return None
    return _to_png(ImageOps.expand(Image.open(io.BytesIO(b)).convert("RGB"),
                                   border=2, fill=(255, 255, 255)))


# --- 按「字符是纯红 (255,0,0)」这个特性做通道选择（2026-10-04 新增，此前只试过亮度灰度）---

def pre_red(b):
    """❌ **反例，实测失效** —— 保留只为记住这个教训。

    直觉会说"字符是红色 ⇒ 取 R 通道"，但这是**错的**：
      字符 (255,0,0) 的 R = 255，白色背景 (255,255,255) 的 R **也是 255**
    ⇒ R 通道里字符与背景同亮度 ⇒ **字符完全消失**。
    实测：输出空字符串（模型把所有时间步都判成 blank），单字符 0.0%。
    """
    Image, _ = _pil()
    if Image is None:
        return None
    r, _, _ = Image.open(io.BytesIO(b)).convert("RGB").split()
    return _to_png(Image.merge("RGB", (r, r, r)))


def pre_invg(b):
    """**反相 G 通道（255 − G）** —— 这才是"红字符在白底上的可见化"。

    字符 (255,0,0) ⇒ G=0 ⇒ 反相后 255（最亮）；白底 (255,255,255) ⇒ G=255 ⇒ 0（最暗）。
    蓝/灰噪点的 G 也较高 ⇒ 一并被压暗。
    """
    Image, _ = _pil()
    if Image is None:
        return None
    from PIL import ImageChops
    _, g, _ = Image.open(io.BytesIO(b)).convert("RGB").split()
    inv = ImageChops.invert(g)
    return _to_png(Image.merge("RGB", (inv, inv, inv)))


def pre_rscore(b):
    """**RedScore = R - max(G,B)**（负值截断到 0，由 ImageChops.subtract 保证）。

    红字符核心接近 255、白底是 0、蓝/灰/褐噪点也被压到 0
    ⇒ 理论上是最"干净"的字符孪生图。⚠ 这是**连续值**不是二值化
    （二值化实测更差：会把笔画削掉）。
    """
    Image, _ = _pil()
    if Image is None:
        return None
    from PIL import ImageChops                       # ⚠ 它不在 _pil() 的返回值里，单独取
    r, g, b2 = Image.open(io.BytesIO(b)).convert("RGB").split()
    score = ImageChops.subtract(r, ImageChops.lighter(g, b2))
    return _to_png(Image.merge("RGB", (score, score, score)))


def pre_red_gray(b):
    """R 通道与亮度灰度**各取一半**（两者信息互补的折中）。"""
    Image, _ = _pil()
    if Image is None:
        return None
    im = Image.open(io.BytesIO(b)).convert("RGB")
    r, _, _ = im.split()
    mix = Image.blend(r, im.convert("L"), 0.5)
    return _to_png(Image.merge("RGB", (mix, mix, mix)))


PREPROCS = {"orig": pre_orig, "gray": pre_gray, "scale2": pre_scale2, "pad2": pre_pad2,
            "red": pre_red, "invg": pre_invg, "rscore": pre_rscore, "redgray": pre_red_gray}


# --- 受限解码的**实验性变体**（不进生产，仅用于对照）---

def digits_force_n(result, n=4):
    """受限解码 + **强制取满 n 位**：忽略 blank 的提前终止，每步都在数字集里取 argmax。

    动因：实测 `c30` 真值 `7742` 被解成 `774`（**3 位**）⇒ 形态校验必挂、必然错。
    强制 4 位至少**有机会猜中**末位。⚠ 代价：本来正确的 3 位会变成可能错的 4 位，
    所以它**未必是净收益** —— 必须实测，不能想当然。
    """
    if not isinstance(result, dict):
        return None
    charset = result.get("charset")
    probs = result.get("probabilities")
    if not charset or not probs:
        return None
    allow = [i for i in range(len(charset)) if charset[i] in DIGITS]
    if not allow:
        return None
    out = []
    prev = -1
    for step in probs:
        v = step
        if getattr(v, "ndim", 1) > 1:
            v = v[0]
        elif isinstance(v, (list, tuple)) and v and isinstance(v[0], (list, tuple)):
            v = v[0]
        bi, bv = -1, None
        for i in allow:                     # ⚠ 只在数字里选，blank 不参与
            try:
                val = v[i]
            except Exception:               # noqa: BLE001
                continue
            if bv is None or val > bv:
                bv, bi = val, i
        if bi != prev:
            out.append(str(charset[bi]))
            prev = bi
    return "".join(out[:n])


# ---------------------------------------------------------------- 统计工具

def wilson(k, n, z=1.96):
    """Wilson 95% 置信区间，返回 (下界%, 上界%)。纯标准库实现。

    ⚠ **用途限定**：它只回答"这个比例估计有多不确定"，**不是**"模型真实性能"的证明。
    小样本（n 只有几十上百）下，一个光秃秃的百分比会严重误导 —— 必须配区间看。
    """
    if n <= 0:
        return (0.0, 0.0)
    p = k / float(n)
    d = 1.0 + z * z / n
    c = p + z * z / (2.0 * n)
    r = z * ((p * (1.0 - p) / n + z * z / (4.0 * n * n)) ** 0.5)
    return ((c - r) / d * 100.0, (c + r) / d * 100.0)


def classify_error(gt, pred):
    """错误四分法（任务书 §十四）：漏字符 / 多字符 / 数字混淆 / 其他。"""
    if pred == gt:
        return "none"
    if len(pred) < len(gt):
        return "missing_chars"                 # A. 漏字符（如 7742 → 774）
    if len(pred) > len(gt):
        return "extra_chars"                   # C. 多字符
    if all(c.isdigit() for c in pred):
        return "digit_confusion"               # B. 数字混淆（等长、纯数字、但不同）
    return "other"                             # D. 其他（例如字母混入）


def write_coverage(samples, out_path):
    """位置 × 数字 覆盖矩阵 + 各数字/各位置总计 + 四位组合频次。"""
    pos = [[0] * 10 for _ in range(4)]
    combos = {}
    gts = []
    for _f, _raw, gt in samples:
        gts.append(gt)
        combos[gt] = combos.get(gt, 0) + 1
        for i, ch in enumerate(gt):
            if i < 4 and ch.isdigit():
                pos[i][int(ch)] += 1
    total_cells = 40
    empty = [(i + 1, d) for i in range(4) for d in range(10) if pos[i][d] == 0]
    with open(out_path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["position"] + [str(d) for d in range(10)] + ["row_total"])
        for i in range(4):
            w.writerow(["position%d" % (i + 1)] + [pos[i][d] for d in range(10)]
                       + [sum(pos[i])])
        w.writerow(["col_total"] + [sum(pos[i][d] for i in range(4)) for d in range(10)]
                   + [sum(sum(r) for r in pos)])
        w.writerow([])
        w.writerow(["metric", "value"])
        w.writerow(["samples", len(gts)])
        w.writerow(["unique_strings", len(combos)])
        w.writerow(["empty_cells", len(empty)])
        w.writerow(["empty_cell_list", ";".join("p%d-d%d" % e for e in empty)])
        w.writerow(["avg_per_cell", "%.3f" % (sum(sum(r) for r in pos) / float(total_cells))])
        w.writerow(["min_digit_total", "%d (digit %d)"
                    % (min(sum(pos[i][d] for i in range(4)) for d in range(10)),
                       min(range(10), key=lambda d: sum(pos[i][d] for i in range(4))))])
    return {"pos": pos, "empty": empty, "unique": len(combos),
            "avg_per_cell": sum(sum(r) for r in pos) / float(total_cells)}


# ---------------------------------------------------------------- 加载

def _natkey(path):
    """自然排序 key：把文件名里的**连续数字**按数值比较。

    ⚠ 为什么必须这样：`sorted()` 是**字符串序**，于是 `f100` 会排在 `f11` 前面
    （实测踩过：`ls | sed -n '28,30p'` 给出的是 `f116 f117 f118`）。
    这会让"拼图第 N 格"和"第 N 个文件"完全错位，判读出来的真值全部对不上号。
    治本办法是**等宽命名**（`f001`…`f150`），这里再兜一层自然排序防复发。
    """
    base = os.path.basename(path)
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", base)]


def load_samples(samples_dir, labels_file):
    """返回 [(file, bytes, gt)]；labels.csv 为 `file,gt[,note]`。"""
    truth = {}
    with open(labels_file, encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            truth[row["file"].strip()] = row["gt"].strip()
    out = []
    for f in sorted(glob.glob(os.path.join(samples_dir, "*")), key=_natkey):
        base = os.path.basename(f)
        if base.startswith("_") or base.lower().endswith((".csv", ".md", ".json")):
            continue
        if base not in truth:
            continue
        out.append((base, open(f, "rb").read(), truth[base]))
    return out


def make_engine(model, ranges=None):
    """返回 (engine, err)。model ∈ default/old/beta。"""
    import ddddocr
    kw = {}
    if model == "old":
        kw["old"] = True
    elif model == "beta":
        kw["beta"] = True
    try:
        eng = ddddocr.DdddOcr(show_ad=False, **kw)
    except Exception as e:                                   # noqa: BLE001
        return None, "%s: %s" % (type(e).__name__, str(e)[:70])
    if ranges is not None:
        try:
            eng.set_ranges(ranges)
        except Exception as e:                               # noqa: BLE001
            return None, "set_ranges: %s" % str(e)[:60]
    return eng, None


def env_info():
    """环境版本 + 默认模型 sha256（供跨机器/跨版本对比）。"""
    info = {"python": sys.version.split()[0]}
    try:
        from importlib.metadata import version
    except Exception:                                        # noqa: BLE001
        version = None
    # ⚠ 必须**先 import 成功、再报版本**。
    #   本机 .venv 的 METADATA 里记着 opencv-python 5.0.0.93，但 `import cv2` 实际会抛
    #   "cv2 is not included in this trimmed build" —— 只看 METADATA 会把「不可用」
    #   报成「5.0.0.93」，进而让「颜色过滤能不能用」的判断彻底跑偏。
    # ⚠⚠ 判「可用」不能只看 METADATA、也不能只看 `import` —— 两者都会骗人：
    #   · 本机 .venv 的 METADATA 记着 opencv-python 5.0.0.93，但 `import cv2` 后
    #     一访问 `__version__` 就抛 "cv2 is not included in this trimmed build"
    #     （是个**桩模块**：能 import，一用就废；ddddocr 的颜色过滤走的正是 cvtColor）。
    #   · 而 ddddocr 这个版本**根本没有 `__version__`**，拿它当探针会把正常的库误判成不可用。
    #   ⇒ 每个模块用一个**贴合用途**的探针，见下表。
    probes = (
        ("ddddocr", "ddddocr", "DdddOcr"),        # 探针：类在不在（该 build 无 __version__）
        ("onnxruntime", "onnxruntime", "__version__"),
        ("cv2", "opencv-python", "cvtColor"),     # 探针：真调一次（颜色过滤就靠它）
    )
    for mod, pkg, attr in probes:
        try:
            m = __import__(mod)
            getattr(m, attr)
            try:
                info[pkg] = version(pkg) if version else "(import 成功，版本未知)"
            except Exception:                                # noqa: BLE001
                info[pkg] = "(import 成功，METADATA 无版本)"
        except Exception as e:                               # noqa: BLE001
            info[pkg] = "**不可用** %s: %s" % (type(e).__name__, str(e)[:44])
    try:
        import ddddocr
        base = os.path.dirname(os.path.abspath(ddddocr.__file__))
        p = os.path.join(base, "common_old.onnx")
        if os.path.isfile(p):
            h = hashlib.sha256()
            with open(p, "rb") as fh:
                h.update(fh.read())
            info["common_old.onnx"] = "%s (%d B)" % (h.hexdigest()[:16], os.path.getsize(p))
    except Exception:                                        # noqa: BLE001
        pass
    return info


# ---------------------------------------------------------------- 单组合

def run_combo(eng, samples, pre_name, decode, repeat, save_errors, err_dir,
              charset_sink, merge):
    """跑一个组合，返回 (metrics, per_sample_rows, confusion_counter)。"""
    pre = PREPROCS[pre_name]
    ok = ch = 0
    per_pos = [0] * 4
    times = []
    rows = []
    confusions = {}
    errcats = {}
    for fname, raw, gt in samples:
        img = pre(raw)
        if img is None:
            continue
        last = None
        for _ in range(max(1, repeat)):
            t0 = time.perf_counter()
            try:
                r = eng.classification(img, probability=True)
            except TypeError:                                # 老版本无该参数
                r = eng.classification(img)
            except Exception as e:                           # noqa: BLE001
                return None, None, None, "分类失败: %s: %s" % (type(e).__name__, str(e)[:60])
            last = (r, (time.perf_counter() - t0) * 1000.0)
        r, ms = last
        times.append(ms)
        if isinstance(r, dict):
            gen = (r.get("text") or "").strip()
            conf = r.get("confidence")
            cs = r.get("charset") or []
            if charset_sink is not None and not charset_sink.get("charset"):
                charset_sink["charset"] = list(cs)
            cs_len, cs_sha = len(cs), hashlib.sha256(
                "".join(map(str, cs)).encode("utf-8")).hexdigest()[:16]
            digits = None
            if decode.startswith("digits"):
                if decode == "digits4":
                    digits = digits_force_n(r, 4)                # 实验变体（不进生产）
                else:
                    from portal.captcha import digits_only_decode  # 生产实现
                    digits = digits_only_decode(r)
        else:
            gen, digits, conf, cs_len, cs_sha = str(r or ""), None, None, 0, ""
        pred = (digits or gen) if decode.startswith("digits") else gen
        correct = (pred == gt)
        ok += correct
        c4 = (pred + "????")[:4]
        mask = [c4[k] == gt[k] for k in range(4)]
        per_pos = [per_pos[k] + mask[k] for k in range(4)]
        ch += sum(mask)
        # 错误四分法（任务书 §十四）：缺失 / 多余 / 数字混淆 / 其他
        errcat = "none"
        if not correct:
            errcat = classify_error(gt, pred)
            errcats[errcat] = errcats.get(errcat, 0) + 1
            if errcat == "digit_confusion":
                for k in range(len(gt)):          # 等长 ⇒ 可按位对齐
                    if pred[k] != gt[k]:
                        key = ("digit_confusion", gt[k], pred[k], k + 1)
                        confusions[key] = confusions.get(key, 0) + 1
            else:                                 # 不等长/含非数字 ⇒ 无法按位对齐
                key = (errcat, len(gt), len(pred), 0)
                confusions[key] = confusions.get(key, 0) + 1
            if save_errors and err_dir:
                _save_err(raw, fname, gt, pred, decode, err_dir)
        rows.append({
            "combo": "", "file": fname, "gt": gt, "pred_general": gen,
            "pred_digits": digits if digits is not None else "",
            "best_pred": pred, "correct": int(correct),
            "confidence": ("%.6f" % conf) if isinstance(conf, (int, float)) else "",
            "charset_len": cs_len, "charset_sha256": cs_sha,
            "latency_ms": "%.2f" % ms,
            "length_ok": int(len(pred) == len(gt)),
            "position1_correct": int(mask[0]), "position2_correct": int(mask[1]),
            "position3_correct": int(mask[2]), "position4_correct": int(mask[3]),
            "error_type": errcat,
        })
    n = len(rows)
    st = sorted(times)
    metrics = {
        "n": n, "exact": ok, "exact_pct": 100.0 * ok / n if n else 0.0,
        "char": ch, "char_pct": 100.0 * ch / (4 * n) if n else 0.0,
        "pos": [100.0 * per_pos[k] / n if n else 0.0 for k in range(4)],
        "avg_ms": statistics.mean(times) if times else 0.0,
        "p50_ms": st[len(st) // 2] if st else 0.0,
        "p95_ms": st[int(len(st) * 0.95)] if st else 0.0,
        "images_per_sec": (n / (sum(times) / 1000.0)) if times and sum(times) else 0.0,
        "wilson95": wilson(ok, n),
        "error_rates": {
            "exact_error_rate_pct": 100.0 * (n - ok) / n if n else 0.0,
            "character_error_rate_pct": 100.0 * (4 * n - ch) / (4 * n) if n else 0.0,
        },
        "error_types": errcats,
    }
    return metrics, rows, confusions, None


def _save_err(raw, fname, gt, pred, decode, err_dir):
    Image, _ = _pil()
    if Image is None:
        return
    try:
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        im = im.resize((im.width * 6, im.height * 6), Image.LANCZOS)
        im.save(os.path.join(err_dir, "%s_gt%s_pred%s_%s.png"
                             % (os.path.splitext(fname)[0], gt, pred or "EMPTY", decode)))
    except Exception:                                        # noqa: BLE001
        pass


# ---------------------------------------------------------------- fetch / sheet

def fetch_samples(n, samples_dir, src_ip, portal_base):
    """从门户**只读**抓 n 张新样本（只调取码接口，**绝不提交认证**）。"""
    import http.cookiejar as cj
    import autologin as A
    if not src_ip:
        print("!! --fetch 需要同时给 --src-ip（校园网网卡 IP），否则门户参数会错。")
        return 0
    os.makedirs(samples_dir, exist_ok=True)
    base = portal_base or "http://218.26.145.168:8090"
    jar = cj.CookieJar()
    got = 0
    for i in range(1, n + 1):
        try:
            _, _, body = A.http("POST", base + "/generateVerifyCode.wlan", data=b"",
                                source_ip=src_ip, timeout=10, jar=jar)
            tok = json.loads((body or b"").decode("utf-8", "ignore")).get("verifyCode", "")
        except Exception as e:                               # noqa: BLE001
            print("  取码失败：%s" % str(e)[:60])
            continue
        if not tok:
            continue
        try:
            st, _, img = A.http("GET", base + "/imgVerifyCode.wlan?code=" + tok,
                                source_ip=src_ip, timeout=10, jar=jar)
        except Exception:                                    # noqa: BLE001
            continue
        if st == 200 and img:
            name = "f%02d.jpg" % i
            with open(os.path.join(samples_dir, name), "wb") as fh:
                fh.write(img)
            got += 1
            print("  已取 %d/%d" % (got, n))
        time.sleep(1.5)                          # ⚠ 节流：避免连续快速取码
    print("已抓 %d/%d 张到 %s" % (got, n, samples_dir))
    print("⚠ 请人工判读后把这些图追加进 labels.csv（脚本不猜真值）。")
    return got


def make_sheet(samples_dir, out_prefix, per_page=30):
    """**分页**拼图，每张图上标注文件名 —— 供人工逐页判读真值。

    为什么必须标文件名：判读完要把 "f003=5821" 写进 labels.csv，
    图上没有标识就没法对应。⚠ 标注只用 ASCII（`f003`），因为 PIL 的默认字体
    画不了中文。

    每页 3 列 × 10 行 = 30 张；150 张 ⇒ 5 页，逐页读即可。
    输出 `<out_prefix>_p1.png`, `_p2.png` ...
    """
    Image, _ = _pil()
    if Image is None:
        print("!! 需要 PIL 才能拼图")
        return
    from PIL import ImageDraw
    fs = [f for f in sorted(glob.glob(os.path.join(samples_dir, "*")))
          if os.path.basename(f)[0] != "_" and not f.lower().endswith((".csv", ".json", ".md"))]
    if not fs:
        return
    Z, PAD, GAP, COLS, ROWS = 5, 62, 10, 3, 10
    pages = 0
    for start in range(0, len(fs), per_page):
        chunk = fs[start:start + per_page]
        ims = [(os.path.splitext(os.path.basename(f))[0], Image.open(f).convert("RGB"))
               for f in chunk]
        cw, chh = ims[0][1].width * Z, ims[0][1].height * Z
        rows = (len(ims) + COLS - 1) // COLS
        canvas = Image.new("RGB", (PAD + COLS * (cw + PAD), GAP + rows * (chh + GAP)),
                           (255, 255, 255))
        dr = ImageDraw.Draw(canvas)
        for n, (name, im) in enumerate(ims):
            x = PAD + (n % COLS) * (cw + PAD)
            y = GAP + (n // COLS) * (chh + GAP)
            canvas.paste(im.resize((cw, chh), Image.LANCZOS), (x, y))
            dr.text((x, y + chh + 1), name, fill=(0, 0, 0))       # 文件名标注
            dr.rectangle([x - 1, y - 1, x + cw, y + chh], outline=(200, 200, 200))
        out = "%s_p%d.png" % (out_prefix, start // per_page + 1)
        canvas.save(out)
        pages += 1
        print("  已生成 %s（%d 张）" % (out, len(ims)))
    print("拼图共 %d 页，保存在 %s_p*.png —— 请逐页判读后写进 labels.csv" % (pages, out_prefix))


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description="验证码识别 benchmark（非门禁工具）")
    ap.add_argument("--samples", default=DEFAULT_SAMPLES)
    ap.add_argument("--labels", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--models", default="default")
    ap.add_argument("--preprocess", default="orig")
    ap.add_argument("--decode", default="general,digits")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--save-errors", action="store_true")
    ap.add_argument("--baseline", default=None)
    ap.add_argument("--fail-under", type=float, default=None)
    ap.add_argument("--fetch", type=int, default=None)
    ap.add_argument("--src-ip", default=None)
    ap.add_argument("--portal-base", default=None)
    ap.add_argument("--make-sheet", action="store_true")
    args = ap.parse_args()

    samples_dir = os.path.abspath(args.samples)
    labels = args.labels or os.path.join(samples_dir, "labels.csv")
    out = os.path.abspath(args.out or os.path.join(
        ROOT, "evidence", "ocr-benchmark-" + date.today().isoformat()))
    err_dir = os.path.join(out, "error_samples")

    if args.make_sheet:
        make_sheet(samples_dir, os.path.join(samples_dir, "_sheet"))

    if args.fetch:
        fetch_samples(args.fetch, samples_dir, args.src_ip, args.portal_base)
        return 0

    if not os.path.isfile(labels):
        print("!! 找不到真值清单：%s" % labels)
        return 2
    samples = load_samples(samples_dir, labels)
    if not samples:
        print("!! 样本目录里没有与 labels.csv 对得上的图：%s" % samples_dir)
        return 2
    os.makedirs(out, exist_ok=True)
    if args.save_errors:
        os.makedirs(err_dir, exist_ok=True)

    models = [m.strip() for m in args.models.split(",") if m.strip()]
    pres = [p.strip() for p in args.preprocess.split(",") if p.strip()]
    decodes = [d.strip() for d in args.decode.split(",") if d.strip()]

    info = env_info()
    print("=" * 84)
    print("样本 %d 张 | 输出 %s" % (len(samples), out))
    for k, v in info.items():
        print("  %-18s %s" % (k, v))
    print("-" * 84)
    print("%-8s %-8s %-8s %-11s %-9s %-8s %-8s %-9s" %
          ("Model", "Preproc", "Decode", "Exact", "CharAcc", "AvgMs", "P95Ms", "img/s"))
    print("-" * 84)

    charset_sink = {"charset": None}
    summary, all_rows, all_conf, notes = [], [], [], []
    for model in models:
        eng, err = make_engine(model)
        if eng is None:
            print("%-8s %-8s %-8s N/A  (%s)" % (model, "-", "-", err))
            for pre_name in pres:
                for dec in decodes:
                    summary.append({"Model": model, "Preprocess": pre_name, "Decode": dec,
                                    "ExactMatch": "N/A", "ExactPct": "N/A", "CharAcc": "N/A",
                                    "Pos1": "N/A", "Pos2": "N/A", "Pos3": "N/A", "Pos4": "N/A",
                                    "AvgMs": "N/A", "P50Ms": "N/A", "P95Ms": "N/A",
                                    "ImagesPerSec": "N/A", "Note": err})
            continue
        for pre_name in pres:
            for dec in decodes:
                m, rows, conf, e = run_combo(eng, samples, pre_name, dec, args.repeat,
                                             args.save_errors, err_dir, charset_sink, None)
                if m is None:
                    print("%-8s %-8s %-8s N/A  (%s)" % (model, pre_name, dec, e))
                    notes.append("%s/%s/%s: %s" % (model, pre_name, dec, e))
                    continue
                print("%-8s %-8s %-8s %2d/%-3d=%-4.0f%% %-9.1f %-8.1f %-8.1f %-9.1f"
                      % (model, pre_name, dec, m["exact"], m["n"], m["exact_pct"],
                         m["char_pct"], m["avg_ms"], m["p95_ms"], m["images_per_sec"]))
                summary.append({
                    "Model": model, "Preprocess": pre_name, "Decode": dec,
                    "ExactMatch": "%d/%d" % (m["exact"], m["n"]),
                    "ExactPct": "%.1f%%" % m["exact_pct"],
                    "CharAcc": "%.1f%%" % m["char_pct"],
                    "Pos1": "%.1f%%" % m["pos"][0], "Pos2": "%.1f%%" % m["pos"][1],
                    "Pos3": "%.1f%%" % m["pos"][2], "Pos4": "%.1f%%" % m["pos"][3],
                    "AvgMs": "%.1f" % m["avg_ms"], "P50Ms": "%.1f" % m["p50_ms"],
                    "P95Ms": "%.1f" % m["p95_ms"],
                    "ImagesPerSec": "%.1f" % m["images_per_sec"], "Note": "",
                    # 供报告用（下划线前缀 = 不写进 CSV）
                    "_wilson": m["wilson95"], "_errtypes": m.get("error_types", {}),
                })
                for r in rows:
                    r["combo"] = "%s|%s|%s" % (model, pre_name, dec)
                    all_rows.append(r)
                for key, cnt in conf.items():
                    cls = key[0]
                    if cls == "digit_confusion":          # (cls, gt_ch, pred_ch, pos)
                        all_conf.append({"combo": "%s|%s|%s" % (model, pre_name, dec),
                                         "error_type": cls, "gt_char": key[1],
                                         "pred_char": key[2], "count": cnt,
                                         "detail": "pos=%d" % key[3]})
                    else:                                 # (cls, gt_len, pred_len, 0)
                        all_conf.append({"combo": "%s|%s|%s" % (model, pre_name, dec),
                                         "error_type": cls, "gt_char": "", "pred_char": "",
                                         "count": cnt,
                                         "detail": "gt_len=%d pred_len=%d" % (key[1], key[2])})
        eng = None

    _write_csv(os.path.join(out, "benchmark.csv"), summary,
               ["Model", "Preprocess", "Decode", "ExactMatch", "ExactPct", "CharAcc",
                "Pos1", "Pos2", "Pos3", "Pos4", "AvgMs", "P50Ms", "P95Ms",
                "ImagesPerSec", "Note"])
    _write_csv(os.path.join(out, "per_sample.csv"), all_rows,
               ["combo", "file", "gt", "pred_general", "pred_digits", "best_pred", "correct",
                "confidence", "charset_len", "charset_sha256", "latency_ms", "length_ok",
                "position1_correct", "position2_correct", "position3_correct",
                "position4_correct", "error_type"])
    _write_csv(os.path.join(out, "confusions.csv"), all_conf,
               ["combo", "error_type", "gt_char", "pred_char", "count", "detail"])
    cov = write_coverage(samples, os.path.join(out, "coverage.csv"))
    print("\n覆盖度：%d 张 · 唯一串 %d · 空格子 %d 个 · 每格均 %.2f 个字符实例"
          % (len(samples), cov["unique"], len(cov["empty"]), cov["avg_per_cell"]))
    if cov["empty"]:
        print("   ⚠ 完全没覆盖到的格子：%s"
              % ", ".join("(%d位,%d)" % e for e in cov["empty"]))
    if charset_sink["charset"]:
        with open(os.path.join(out, "charset.json"), "w", encoding="utf-8") as fh:
            json.dump(charset_sink["charset"], fh, ensure_ascii=False)
        print("\ncharset 已落盘（%d 项，只落 1 份；样本行里只存 len+sha256）"
              % len(charset_sink["charset"]))

    best = _pick_best(summary)
    metrics = {"env": info, "samples": len(samples), "results": summary, "best": best,
               "coverage": cov, "notes": notes}
    with open(os.path.join(out, "metrics.json"), "w", encoding="utf-8") as fh:
        json.dump(metrics, fh, ensure_ascii=False, indent=2)
    _write_report(os.path.join(out, "report.md"), metrics, args.baseline)

    print("-" * 84)
    if best:
        print("最佳：%s + %s + %s  ⇒ exact %s / avg %s ms / P95 %s ms"
              % (best["Model"], best["Preprocess"], best["Decode"],
                 best["ExactMatch"], best["AvgMs"], best["P95Ms"]))
    if args.baseline:
        _diff_baseline(args.baseline, best)
    print("产物已写入：%s" % out)

    if args.fail_under is not None and best:
        val = float(best["ExactPct"].rstrip("%"))
        if val < args.fail_under:
            print("!! 最佳 exact %.1f%% < 阈值 %.1f%% ⇒ 退出码 1" % (val, args.fail_under))
            return 1
    return 0


def _write_csv(path, rows, fields):
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def _pick_best(summary):
    """任务书 §十三 的排序：exact → P95 → 平均；并列取更简单（预处理更轻）的。"""
    ok = [r for r in summary if r["ExactPct"] != "N/A"]
    if not ok:
        return None
    order = {"orig": 0, "gray": 1, "pad2": 2, "scale2": 3}
    return sorted(ok, key=lambda r: (
        -float(r["ExactPct"].rstrip("%")), float(r["P95Ms"]), float(r["AvgMs"]),
        order.get(r["Preprocess"], 9), r["Model"] != "default", r["Decode"] != "digits"))[0]


def _write_report(path, metrics, baseline):
    """按任务书 §十七 的 8 节结构生成报告。"""
    b = metrics["best"]
    L = ["# 验证码识别 benchmark 报告", "",
         "> 由 `tools/ocr_benchmark.py` 自动生成（**非门禁工具**，不参与 gate 的 11 步）。", ""]

    # 1 Dataset
    L += ["## 1. Dataset", "", "```",
          "Samples : %d" % metrics["samples"],
          "Combos  : %d（Model × Preprocess × Decode）" % len(metrics["results"]),
          "```", "", "环境：", ""]
    L += ["| 项 | 值 |", "|---|---|"]
    for k, v in metrics["env"].items():
        L.append("| %s | %s |" % (k, v))

    # 2 Coverage（若调用方传了，会在文件里单独出 coverage.csv）
    cov = metrics.get("coverage")
    if cov:
        L += ["", "## 2. Coverage", "", "```",
              "唯一串      : %d" % cov["unique"],
              "空格子      : %d / 40（4 位置 × 10 数字）" % len(cov["empty"]),
              "空格子明细  : %s" % (", ".join("(%d位,%d)" % e for e in cov["empty"]) or "无"),
              "每格平均    : %.2f 个字符实例" % cov["avg_per_cell"], "```",
              "", "完整矩阵见同目录 `coverage.csv`。"]

    # 3 Accuracy
    L += ["", "## 3. Accuracy", "", "| Model | Preprocess | Decode | Exact | 字符准确率 | Pos1 | Pos2 | Pos3 | Pos4 |",
          "|---|---|---|---|---|---|---|---|---|"]
    for r in metrics["results"]:
        L.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s |"
                 % (r["Model"], r["Preprocess"], r["Decode"], r["ExactMatch"], r["CharAcc"],
                    r["Pos1"], r["Pos2"], r["Pos3"], r["Pos4"]))
    L += ["", "**Wilson 95% 置信区间**（仅说明小样本比例估计的不确定性，"
          "**不代表模型真实性能**）：", ""]
    L += ["", "| 组合 | k/n | Exact | 95% CI |", "|---|---|---|---|"]
    for r in metrics["results"]:
        w = r.get("_wilson")
        if w:
            L.append("| %s+%s+%s | %s | %s | [%.1f%%, %.1f%%] |"
                     % (r["Model"], r["Preprocess"], r["Decode"], r["ExactMatch"],
                        r["ExactPct"], w[0], w[1]))

    # 4 Performance
    L += ["", "## 4. Performance", "", "| 组合 | Average | P50 | P95 | Images/sec |",
          "|---|---|---|---|---|"]
    for r in metrics["results"]:
        L.append("| %s+%s+%s | %s ms | %s ms | %s ms | %s |"
                 % (r["Model"], r["Preprocess"], r["Decode"], r["AvgMs"], r["P50Ms"],
                    r["P95Ms"], r["ImagesPerSec"]))

    # 5 Confusions
    L += ["", "## 5. Confusions（Top 10）", "",
          "见同目录 `confusions.csv`（`error_type` 区分 digit_confusion / missing_chars / "
          "extra_chars / other）。", ""]

    # 6 Error Types
    et = b.get("_errtypes") if b else None
    if et:
        L += ["## 6. Error Types", "", "| 类型 | 数量 |", "|---|---|"]
        for k, v in sorted(et.items(), key=lambda x: -x[1]):
            L.append("| %s | %d |" % (k, v))

    # 7 Comparison
    if baseline:
        L += ["", "## 7. Comparison", "", "baseline: `%s`" % baseline,
              "", "⚠ 两个测试集**分开列示**，不合并称为同一指标。"]

    # 8 Decision
    L += ["", "## 8. Decision", "",
          "按任务书 §十五 的规则三选一（**下列判据是自动列出的，最终决定需人工判断**）：", "",
          "```",
          "KEEP_CURRENT_BASELINE  —— 扩展集表现稳定、足以满足当前合法测试需求",
          "EXPAND_EVALUATION      —— 扩展集明显低于旧的 93.3% ⇒ 先补数据，别急着训模型",
          "CONSIDER_CUSTOM_MODEL  —— 存在稳定且**有规律**的字体混淆（如 6↔0、3↔8 反复出现）",
          "```", "",
          "⚠ 本轮**不训练任何模型**。", "",
          "⚠ `confidence` 取自 ddddocr 的 `np.mean(np.max(probs, axis=-1))`，是**含 blank 步的"
          "粗粒度**指标，只能用于筛查/排序，**不是整串正确概率**。", ""]
    if metrics["notes"]:
        L += ["## 跳过的组合", ""] + ["- %s" % n for n in metrics["notes"]]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))


def _diff_baseline(path, best):
    try:
        with open(path, encoding="utf-8") as fh:
            old = json.load(fh)
    except Exception as e:                                   # noqa: BLE001
        print("!! baseline 读取失败：%s" % str(e)[:60])
        return
    ob = old.get("best")
    if not ob or not best:
        print("!! baseline 里没有 best，无法对比")
        return
    o, n = float(ob["ExactPct"].rstrip("%")), float(best["ExactPct"].rstrip("%"))
    print("对比 baseline：exact %.1f%% → %.1f%%  (delta %+.1f)" % (o, n, n - o))


if __name__ == "__main__":
    sys.exit(main())
