# -*- coding: utf-8 -*-
"""验证码人工标注器：普通模式 + 盲读终检模式（--blind）。

盲读终检模式（任务书 §六/§七，消除锚定偏差）：
  · 输入阶段【只显示】验证码图片 + 文件名 + 空输入框；
    历史GT / 模型预测 / 置信度 全部隐藏。
  · 输满 4 位按 Enter ⇒ 揭底：显示 历史 GT / 模型 0-9 / 模型 0-8 / 三方一致性。
    · 三方一致 ⇒ 自动 verified（reviewer=human），Enter 下一张；
    · 有冲突 ⇒ 再按 Enter = 坚持人工读数（记入 annotation_history，changed=True），
      或继续修改数字后 Enter 采纳。
  · U=uncertain，S=skip，←/→ 导航，断点续标（启动跳到第一个未 verified 的样本）。
  · labels.csv 增加 status 列：verified / uncertain / pending。

普通模式（不带 --blind/--review）行为与历史版本一致。
"""
import argparse
import csv
import datetime
import glob
import io
import os
import sys
import tkinter as tk
from tkinter import messagebox

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))


def load_labels(path):
    """读 labels.csv（兼容无 status 列的旧文件）。"""
    out = {}
    if os.path.isfile(path):
        with open(path, encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                f = (r.get("file") or "").strip()
                if not f:
                    continue
                out[f] = {"label": (r.get("label") or r.get("gt") or "").strip(),
                          "reviewer": (r.get("reviewer") or "").strip(),
                          "status": (r.get("status") or "").strip()}
    return out


def save_labels(path, labels, order):
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["file", "label", "reviewer", "status"])
        for f in order:
            e = labels.get(f, {})
            w.writerow([f, e.get("label", ""), e.get("reviewer", ""),
                        e.get("status", "")])


def append_history(path, file, old_gt, human_gt, reviewer):
    """任务书 §九：保留修正历史，不覆盖原 AI GT。"""
    new = not os.path.isfile(path)
    with open(path, "a", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["filename", "old_gt", "human_gt", "changed",
                        "reviewer", "timestamp"])
        w.writerow([file, old_gt, human_gt,
                    int(old_gt != human_gt), reviewer,
                    datetime.datetime.now().isoformat(timespec="seconds")])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", required=True)
    ap.add_argument("--labels", default=None)
    ap.add_argument("--history", default=None,
                    help="annotation_history.csv 路径（--blind 模式必填）")
    ap.add_argument("--zoom", type=int, default=8)
    ap.add_argument("--blind", action="store_true",
                    help="盲读终检模式：输入阶段隐藏一切参考值，Enter 后揭底比对")
    ap.add_argument("--review", action="store_true",
                    help="对照终检模式：预填当前 label，Y=确认")
    args = ap.parse_args()
    BLIND, REVIEW = [bool(args.blind)], [bool(args.review)]

    files = sorted((f for f in glob.glob(os.path.join(args.samples, "*"))
                    if f.lower().endswith((".jpg", ".png", ".jpeg"))
                    and not os.path.basename(f).startswith("_")),
                   key=lambda p: int(os.path.basename(p)[1:4]) if
                   os.path.basename(p)[1:4].isdigit() else 999)
    if not files:
        print("样本目录为空：%s" % args.samples)
        return 2
    lp = args.labels or os.path.join(args.samples, "labels.csv")
    hp = args.history or os.path.join(os.path.dirname(lp), "annotation_history.csv")
    labels = load_labels(lp)

    # ---------- 模型预测（本轮 final 优先，expanded 兜底）----------
    MODEL_PRED = {}
    per = os.path.join(ROOT, "evidence", "ocr-benchmark-final-2026-10-04",
                       "annotation", "model_predictions.csv")
    if os.path.isfile(per):
        with open(per, encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                MODEL_PRED[r["file"]] = (r.get("model_0_9", ""),
                                         r.get("model_0_8", ""))
    else:
        per = os.path.join(ROOT, "evidence", "ocr-benchmark-2026-10-04-expanded",
                           "per_sample.csv")
        if os.path.isfile(per):
            with open(per, encoding="utf-8-sig", newline="") as fh:
                for r in csv.DictReader(fh):
                    if r["combo"] == "default|orig|digits":
                        MODEL_PRED[r["file"]] = (r.get("best_pred", ""),
                                                 r.get("best_pred", ""))

    import tkinter.font as tkfont
    from PIL import Image, ImageTk

    # ---------- 断点续标：跳到第一个未 verified 的样本 ----------
    idx = [0]
    for i, f in enumerate(files):
        e = labels.get(os.path.basename(f), {})
        if e.get("status") != "verified":
            idx[0] = i
            break

    phase = ["input"]          # blind: input → reveal
    buf = [""]
    photo = [None]
    done = sum(1 for f in files
               if labels.get(os.path.basename(f), {}).get("status") == "verified")

    def names():
        return os.path.basename(files[idx[0]])

    def save_all():
        save_labels(lp, labels, [os.path.basename(x) for x in files])

    def set_status(msg, color):
        status_var.set(msg)
        status_lbl.config(fg=color)

    def render():
        f = files[idx[0]]
        im = Image.open(f).convert("RGB")
        im = im.resize((im.width * args.zoom, im.height * args.zoom),
                       Image.LANCZOS)
        photo[0] = ImageTk.PhotoImage(im)
        canvas.itemconfig(img_id, image=photo[0])
        e = labels.get(names(), {})
        lab_var.set("%d / %d   %s   （已完成 verified: %d）"
                    % (idx[0] + 1, len(files), names(), done))
        pre = e.get("label", "")
        if BLIND[0] and phase[0] == "input":
            buf[0] = ""
            entry_var.set("")
            # ⚠ 任务书 §七：盲读输入阶段隐藏一切参考值（含历史 GT 与模型预测）
            model_var.set("盲读模式：只看图，输入你看到的 4 位数字（Enter 揭底）")
            state_var.set("历史GT/模型预测已隐藏 —— 防止锚定偏差")
            set_status("", "#666666")
        elif REVIEW[0] and pre:
            buf[0] = pre
            entry_var.set(pre)
            model_var.set("Model prediction: %s   (NOT GROUND TRUTH)"
                          % MODEL_PRED.get(names(), ("-","-"))[0])
            state_var.set("终检模式 — 当前标注: %s (%s)   Y/Enter=正确  数字=重打"
                          % (pre, e.get("reviewer", "-")))
            set_status("", "#666666")
        else:
            buf[0] = pre if e.get("reviewer", "").startswith("human") else ""
            entry_var.set(buf[0])
            m9, m8 = MODEL_PRED.get(names(), ("-", "-"))
            model_var.set("Model 0-9: %s   Model 0-8: %s   (NOT GROUND TRUTH)"
                          % (m9, m8))
            state_var.set("已有标注: %s (%s / %s)"
                          % (pre or "（无）", e.get("reviewer", "-"),
                             e.get("status", "-")))
            set_status("", "#666666")

    def reveal_and_confirm():
        """盲读揭底：比对 历史 GT / 模型，写 verified，冲突记 history。"""
        f = names()
        human = buf[0].strip()
        old = labels.get(f, {}).get("label", "")
        m9, m8 = MODEL_PRED.get(f, ("-", "-"))
        eq_old = human == old
        eq_m = human == m9
        labels[f] = {"label": human, "reviewer": "human", "status": "verified"}
        append_history(hp, f, old, human, "human")
        conflicts = []
        if not eq_old:
            conflicts.append("历史GT=%s" % (old or "空"))
        if not eq_m:
            conflicts.append("模型0-9=%s" % m9)
        save_all()
        if conflicts:
            set_status("⚠ 冲突已按你的读数记录（%s）" % "；".join(conflicts), "#cc0000")
        else:
            set_status("✓ 与历史 GT、模型预测全部一致", "#008800")
        if idx[0] < len(files) - 1:
            idx[0] += 1
        render()

    def commit(next_=True, reviewer="human", status="verified"):
        f = names()
        v = buf[0].strip()
        if len(v) == 4 and v.isdigit():
            labels[f] = {"label": v, "reviewer": reviewer, "status": status}
            if BLIND[0]:
                old = labels.get(f, {}).get("label", "")
                append_history(hp, f, old, v, reviewer)
        elif v == "":
            labels[f] = {"label": "", "reviewer": reviewer, "status": "pending"}
        else:
            set_status("✗ 标签必须正好 4 位数字（当前 %r）" % v, "#cc0000")
            return
        save_all()
        if next_ and idx[0] < len(files) - 1:
            idx[0] += 1
        render()

    def key(ev):
        ch = ev.char
        if BLIND[0] and phase[0] == "input":
            if ch.isdigit() and len(buf[0]) < 4:
                buf[0] += ch
                entry_var.set(buf[0])
            elif ev.keysym == "BackSpace":
                buf[0] = buf[0][:-1]
                entry_var.set(buf[0])
            elif ev.keysym == "Return" and len(buf[0]) == 4:
                phase[0] = "reveal"                       # 揭底（不前进）
                f = names()
                old = labels.get(f, {}).get("label", "")
                m9, m8 = MODEL_PRED.get(f, ("-", "-"))
                same = []
                if buf[0] == old:
                    same.append("历史GT")
                if buf[0] == m9:
                    same.append("模型0-9")
                if buf[0] == m8:
                    same.append("模型0-8")
                if len(same) == 3:
                    set_status("三方一致 ✓  Enter=确认并下一张", "#008800")
                else:
                    set_status("⚠ 有分歧（一致：%s）  Enter=坚持你的读数并下一张"
                               % ("、".join(same) or "无"), "#cc0000")
                state_var.set("揭底 — 历史GT=%s  模型0-9=%s  模型0-8=%s"
                              % (old or "空", m9, m8))
            elif ch in ("u", "U"):
                labels[names()] = {"label": "", "reviewer": "human",
                                   "status": "uncertain"}
                save_all()
                set_status("已标 uncertain")
                if idx[0] < len(files) - 1:
                    idx[0] += 1
                render()
            elif ch in ("s", "S"):
                labels[names()] = {"label": "", "reviewer": "human",
                                   "status": "skipped"}
                save_all()
                if idx[0] < len(files) - 1:
                    idx[0] += 1
                render()
            elif ev.keysym == "Right":
                if idx[0] < len(files) - 1:
                    idx[0] += 1
                render()
            elif ev.keysym == "Left":
                if idx[0] > 0:
                    idx[0] -= 1
                phase[0] = "input"
                render()
            return
        # ---- blind reveal 阶段 ----
        if BLIND[0] and phase[0] == "reveal":
            if ev.keysym == "Return":
                human = buf[0].strip()
                old = labels.get(names(), {}).get("label", "")
                labels[names()] = {"label": human, "reviewer": "human",
                                   "status": "verified"}
                append_history(hp, names(), old, human, "human")
                save_all()
                phase[0] = "input"
                if idx[0] < len(files) - 1:
                    idx[0] += 1
                render()
            elif ev.keysym == "BackSpace":
                phase[0] = "input"                        # 回去改数字
                buf[0] = buf[0][:-1]
                entry_var.set(buf[0])
                render()
            elif ch in ("u", "U"):
                labels[names()] = {"label": "", "reviewer": "human",
                                   "status": "uncertain"}
                save_all()
                phase[0] = "input"
                if idx[0] < len(files) - 1:
                    idx[0] += 1
                render()
            return
        # ---- review / 普通模式 ----
        if REVIEW[0] and (ch in ("y", "Y") or ev.keysym == "Return") \
                and len(buf[0]) == 4:
            labels[names()] = {"label": buf[0].strip(), "reviewer": "human-final",
                               "status": "verified"}
            save_all()
            if idx[0] < len(files) - 1:
                idx[0] += 1
            render()
            return
        if REVIEW[0] and ch.isdigit() and len(buf[0]) < 4:
            buf[0] = ch
            entry_var.set(buf[0])
            return
        if ch.isdigit() and len(buf[0]) < 4:
            buf[0] += ch
            entry_var.set(buf[0])
        elif ev.keysym == "BackSpace":
            buf[0] = buf[0][:-1]
            entry_var.set(buf[0])
        elif ev.keysym == "Return":
            commit(True)
        elif ev.keysym == "Left":
            if idx[0] > 0:
                idx[0] -= 1
            render()
        elif ev.keysym == "Right":
            if idx[0] < len(files) - 1:
                idx[0] += 1
            render()
        elif ch in ("s", "S"):
            labels[names()] = {"label": "", "reviewer": "human-skip",
                               "status": "skipped"}
            save_all()
            if idx[0] < len(files) - 1:
                idx[0] += 1
            render()
        elif ch in ("u", "U"):
            labels[names()] = {"label": "", "reviewer": "human-uncertain",
                               "status": "uncertain"}
            save_all()
            if idx[0] < len(files) - 1:
                idx[0] += 1
            render()

    root = tk.Tk()
    root.title("验证码人工标注器%s — 人工读数 = FINAL GROUND TRUTH"
               % ("（盲读终检）" if BLIND[0] else ""))
    big = tkfont.Font(size=28, weight="bold")

    canvas = tk.Canvas(root, width=62 * args.zoom, height=25 * args.zoom,
                       bg="#202020", highlightthickness=0)
    canvas.pack(padx=16, pady=(16, 4))
    img_id = canvas.create_image(0, 0, anchor="nw")

    lab_var = tk.StringVar()
    tk.Label(root, textvariable=lab_var, font=("Consolas", 11)).pack()
    model_var = tk.StringVar()
    tk.Label(root, textvariable=model_var, fg="#a0a0a0",
             justify="left").pack()
    entry_var = tk.StringVar()
    tk.Entry(root, textvariable=entry_var, font=big, width=8,
             justify="center", state="readonly").pack(pady=6)
    state_var = tk.StringVar()
    tk.Label(root, textvariable=state_var, fg="#0066cc",
             font=("Consolas", 11), justify="left").pack()
    status_var = tk.StringVar()
    status_lbl = tk.Label(root, textvariable=status_var, fg="#cc0000")
    status_lbl.pack()

    hint = ("0-9 输入 · Enter 揭底/确认 · Backspace 删除 · ←/→ 导航 · "
            "S 跳过 · U uncertain —— 你读到的数字就是 FINAL GROUND TRUTH")
    tk.Label(root, text=hint, fg="#666666").pack(pady=(0, 8))
    render()
    root.mainloop()
    save_all()
    print("标注已保存：%s\n修正历史：%s" % (lp, hp))
    return 0


if __name__ == "__main__":
    sys.exit(main())
