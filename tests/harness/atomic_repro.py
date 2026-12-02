# -*- coding: utf-8 -*-
"""复现并定性：两线程并发 save_state 时，读取端到底撞见什么异常。

用法：.venv\\Scripts\\python.exe -B 验收证据\\harness\\atomic_repro.py
"""
import json
import os
import sys
import threading
import time

HARNESS = os.path.dirname(os.path.abspath(__file__))
PROD = os.path.dirname(os.path.dirname(HARNESS))
sys.path.insert(0, os.path.join(PROD, "src"))
sys.path.insert(0, os.path.join(PROD, "tests", "harness"))
import sandbox_util as SB                                        # noqa: E402

SB.prepare()
sys.path.insert(0, SB.APP)
import autologin as A                                            # noqa: E402

stop = threading.Event()
errs = {"writer": [], "count": [0, 0]}


def writer(idx):
    n = 0
    while not stop.is_set():
        n += 1
        errs["count"][idx] = n
        try:
            A.save_state({"tag": idx, "n": n, "pad": "x" * 2000,
                          "history": [{"r": "online", "i": i} for i in range(20)]})
        except Exception as e:                                   # noqa: BLE001
            errs["writer"].append("%s: %s" % (type(e).__name__, e))


ths = [threading.Thread(target=writer, args=(i,), daemon=True) for i in range(2)]
for t in ths:
    t.start()
bad = {}
reads, transient = 0, 0
t_end = time.time() + 2.0
while time.time() < t_end:
    reads += 1
    raw = None
    try:
        with open(A.STATE_PATH, encoding="utf-8") as fh:
            raw = fh.read()
    except (PermissionError, FileNotFoundError) as e:             # 瞬时占用/替换窗口 → 重试一次
        transient += 1
        try:
            time.sleep(0.01)
            with open(A.STATE_PATH, encoding="utf-8") as fh:
                raw = fh.read()
        except Exception as e2:                                  # noqa: BLE001
            bad.setdefault("重试仍失败-" + type(e2).__name__, []).append(str(e2)[:60])
            continue
    except Exception as e:                                       # noqa: BLE001
        bad.setdefault(type(e).__name__, []).append(str(e)[:60])
        continue
    if raw is not None:
        try:
            json.loads(raw)                                      # 只有解析失败 = 读到了半截内容
        except Exception as e:                                   # noqa: BLE001
            bad.setdefault("半截内容-" + type(e).__name__, []).append(
                "%s | 长度 %d | 尾部 %r" % (str(e)[:60], len(raw), raw[-40:]))
    time.sleep(0.001)
stop.set()
for t in ths:
    t.join(timeout=2)

print("读 %d 次；异常分类：" % reads)
for k, v in bad.items():
    print("  %-22s %d 次，例：%s" % (k, len(v), v[0]))
print("写者异常 %d 条：%s" % (len(errs["writer"]), errs["writer"][:3]))
print("写成功次数（两个写者）：%s" % errs["count"])
print("残留 .tmp：%s" % [p for p in os.listdir(SB.APP) if p.endswith(".tmp")])
print("最终文件前 80 字节：%r" % open(A.STATE_PATH, encoding="utf-8").read()[:80])
import shutil
shutil.rmtree(SB.SANDBOX_ROOT, ignore_errors=True)
