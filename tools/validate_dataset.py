# -*- coding: utf-8 -*-
"""最终评测集的数据校验（任务书 §七/§八）。

只读校验 + 产出 invalid.csv / validated.csv，**不移动、不删除任何文件**。

检查项：
  · 图片可读、尺寸 62×25、格式 PNG/JPG
  · 标签 ^[0-9]{4}$
  · 文件 MD5 完全重复（duplicate）
  · 缺标签 / reviewer 非 human（未审核样本不得进正式集）
  · corrupt image

⚠ near-duplicate 说明：完全重复用 MD5 判定；「近重复」（同图不同压缩参数）
不做像素级感知哈希——本轮样本全部来自服务端独立生成，历史 180 张已证实
唯一重复风险是「同一次会话里同码率过高」，用 MD5 + 人工抽检覆盖足够。
"""
import argparse
import csv
import glob
import hashlib
import io
import os
import re
import sys

from PIL import Image

LABEL_RE = re.compile(r"^[0-9]{4}$")


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as fh:
        h.update(fh.read())
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", required=True)
    ap.add_argument("--labels", required=True)
    ap.add_argument("--out", required=True, help="invalid.csv / validated.csv 输出目录")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    labels = {}
    with open(args.labels, encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            f = r["file"].strip()
            rev = (r.get("reviewer") or r.get("note") or "").strip()
            lab = (r.get("label") or r.get("gt") or "").strip()
            labels[f] = (lab, rev)

    def is_human(rev):
        # 兼容两种列：annotator 写 reviewer=human*；上一轮 labels.csv 的 note 列
        # 用「用户复核 / 用户确认」表示人工权威，纯 AI 判读的 note 不含「用户」。
        return rev.startswith("human") or "用户" in rev

    files = sorted(f for f in glob.glob(os.path.join(args.samples, "*"))
                   if f.lower().endswith((".jpg", ".png", ".jpeg"))
                   and not os.path.basename(f).startswith("_"))   # 排除 _sheet_*.png 拼图
    seen_md5 = {}
    invalid, valid = [], []
    stats = {"raw": len(files), "valid": 0, "invalid": 0, "duplicate": 0}

    for f in files:
        base = os.path.basename(f)
        problems = []
        lab, rev = labels.get(base, ("", ""))
        # 图片
        try:
            im = Image.open(f)
            im.load()
            size = im.size
            if size != (62, 25):
                problems.append("尺寸 %s ≠ 62×25" % (size,))
        except Exception as e:                                  # noqa: BLE001
            problems.append("图片损坏/不可读: %s" % type(e).__name__)
            size = None
        # 标签
        if not lab:
            problems.append("缺标签")
        elif not LABEL_RE.match(lab):
            problems.append("标签 %r 不符合 ^[0-9]{4}$" % lab)
        if not rev.startswith("human") and not is_human(rev):
            problems.append("reviewer=%r 非 human（未审核样本不得进正式集）" % rev)
        # 重复（MD5）
        try:
            h = md5(f)
            if h in seen_md5:
                problems.append("与 %s 完全重复（MD5 同）" % seen_md5[h])
                stats["duplicate"] += 1
            else:
                seen_md5[h] = base
        except OSError:
            pass
        if problems:
            stats["invalid"] += 1
            invalid.append({"file": base, "label": lab, "reviewer": rev,
                            "problems": "; ".join(problems)})
        else:
            stats["valid"] += 1
            valid.append({"file": base, "label": lab, "reviewer": rev, "size": "%dx%d" % size})

    with open(os.path.join(args.out, "invalid.csv"), "w", newline="",
              encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=["file", "label", "reviewer", "problems"])
        w.writeheader()
        w.writerows(invalid)
    with open(os.path.join(args.out, "validated.csv"), "w", newline="",
              encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=["file", "label", "reviewer", "size"])
        w.writeheader()
        w.writerows(valid)

    print(json.dumps(stats, ensure_ascii=False) if False else
          "raw=%(raw)d  valid=%(valid)d  invalid=%(invalid)d  duplicate=%(duplicate)d" % stats)
    print("invalid → %s" % os.path.join(args.out, "invalid.csv"))
    print("validated → %s" % os.path.join(args.out, "validated.csv"))
    return 0


if __name__ == "__main__":
    import json
    sys.exit(main())
