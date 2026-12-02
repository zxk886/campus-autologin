# -*- coding: utf-8 -*-
r"""Campus Link · Discovery Metrics 汇总（读 discovery_smoke 的产物）。

## 口径（很重要，别把"设计中的等待"算成"产品失败"）

同一批 attempt 里混着三种，**必须分开**：

1. **后端已就绪的尝试** —— 必须 `D8`。所有成功率的分母只用这一种。
2. **后端还没起来的尝试**（S4/S7 在 `t_ready` 之前的那些）—— 期望就是
   `D2`/`D7`，属于"UI 比后端早起"的正常等待，**不计入分母**，单独报。
3. **故意打向已死端口的探测**（S3 杀掉 A 之后那一次）—— 用来观察"陈旧
   api.json 会长什么样"，期望 `D6`，同样**不计入分母**。

这样 S4 与 S7 才能公平对比（它们唯一的差别是重试节奏）。

用法：
    python -B tests/discovery/metrics.py <evidence/discovery-stability-*>
"""
import json
import os
import sys

D_NAMES = {
    "D1_ROOT_NOT_FOUND": "根目录未找到",
    "D2_API_JSON_NOT_FOUND": "api.json 缺失",
    "D3_API_JSON_READ_FAILED": "api.json 读失败（被占用）",
    "D4_API_JSON_INVALID": "api.json 内容不合法",
    "D5_STALE_DISCOVERY": "陈旧发现文件",
    "D6_ENDPOINT_UNREACHABLE": "端点连不上",
    "D7_BACKEND_STARTING": "后端正在启动",
    "D8_API_READY": "发现+握手成功",
    "NONE": "（无尝试）",
    "NO_ATTEMPT": "（无尝试）",
    "READY_TIMEOUT": "（后端就绪超时）",
    "T1_ORDER_VIOLATION": "（时序违例）",
}

#: 这些场景里，**探测时后端一定已经就绪**（编排器先 wait_ready 再探）。
_READY_BEFORE_PROBE = ("S1", "S2", "S5", "S6")


def load(evdir):
    rows = []
    with open(os.path.join(evdir, "rows.jsonl"), encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    summary = {}
    sj = os.path.join(evdir, "discovery-smoke.json")
    if os.path.isfile(sj):
        with open(sj, encoding="utf-8") as fh:
            summary = json.load(fh)
    return rows, summary


def classify_attempts(rows):
    """把每个 attempt 归到 ready / pre_ready / dead_port 三类。"""
    ready, pre_ready, dead_port = [], [], []
    for r in rows:
        sid = r.get("sid")
        if sid in _READY_BEFORE_PROBE:
            if r.get("attempt"):
                ready.append(r["attempt"])
        elif sid == "S3":
            if r.get("a_attempt"):
                ready.append(r["a_attempt"])
            if r.get("stale_attempt"):
                dead_port.append(r["stale_attempt"])
            ready.extend(r.get("b_attempts") or [])
        elif sid in ("S4", "S7"):
            atts = r.get("attempts") or []
            rec = r.get("recovery_ms_after_backend_ready")
            fi = r.get("first_success_index", -1)
            t_ready = None
            if rec is not None and fi is not None and fi >= 0 and fi < len(atts):
                # rec = t_success - t_ready  ⇒  t_ready = t_success - rec
                t_ready = atts[fi].get("t_wall_ms", 0) - rec
            for a in atts:
                if t_ready is None or a.get("t_wall_ms", 0) >= t_ready:
                    ready.append(a)
                else:
                    pre_ready.append(a)
    return ready, pre_ready, dead_port


def first_connect(rows):
    """每个"探测前后端已就绪"的迭代，其**第一次**尝试必须 D8。"""
    seen, codes = set(), {}
    for r in rows:
        sid, i = r.get("sid"), r.get("i")
        if sid in _READY_BEFORE_PROBE and (sid, i) not in seen:
            seen.add((sid, i))
            codes[(sid, i)] = r.get("d_code")
        elif sid == "S3" and (sid, i) not in seen:
            seen.add((sid, i))
            codes[(sid, i)] = (r.get("a_attempt") or {}).get("d_code")
    return codes


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    evdir = sys.argv[1]
    rows, summary = load(evdir)
    ready, pre_ready, dead_port = classify_attempts(rows)

    hist = {}
    for a in ready:
        hist[a.get("d_code", "?")] = hist.get(a.get("d_code", "?"), 0) + 1
    ok = sum(1 for a in ready if a.get("ok"))

    fc = first_connect(rows)
    fc_ok = sum(1 for v in fc.values() if v == "D8_API_READY")

    s3 = [r for r in rows if r.get("sid") == "S3"]
    s3_ok = sum(1 for r in s3 if r.get("probe_b_ok"))
    s3_lat = [r["reconnect_ms"] for r in s3 if r.get("reconnect_ms") is not None]

    s4 = [r for r in rows if r.get("sid") == "S4"]
    s4_ok = sum(1 for r in s4 if r.get("recovered"))
    s4_lat = [r["recovery_ms_after_backend_ready"] for r in s4
              if r.get("recovery_ms_after_backend_ready") is not None]

    s7 = [r for r in rows if r.get("sid") == "S7"]
    s7_ok = sum(1 for r in s7 if r.get("recovered"))
    s7_lat = [r["recovery_ms_after_backend_ready"] for r in s7
              if r.get("recovery_ms_after_backend_ready") is not None]

    order_bad = summary.get("summary", {}).get("T1 Ordering", {}).get("violations", 0)
    # ⚠ 取**最后**一条：夹具修正后重测过 T2，追加的行才是当前口径。
    t2 = next((r for r in reversed(rows) if r.get("sid") == "T2"), {})
    t3 = next((r for r in reversed(rows) if r.get("sid") == "T3"), {})
    t4_by_part = {}
    for r in rows:
        if r.get("sid") != "T4":
            continue
        d = t4_by_part.setdefault(r.get("part"), {"n": 0, "ok": 0})
        d["n"] += 1
        d["ok"] += 1 if r.get("ok") else 0

    def rate(a, b):
        return "%.1f%% (%d/%d)" % (100.0 * a / b, a, b) if b else "n/a"

    def pct(a, b):
        return (a / b) if b else None

    print("=" * 78)
    print("DISCOVERY METRICS  ::  %s" % evdir)
    print("=" * 78)
    print("—— 分母口径：只算「尝试时后端已就绪」的 attempt ——")
    print("后端已就绪 attempts            : %d" % len(ready))
    print("  · 其中成功（D8，含握手）     : %d" % ok)
    print("后端未就绪 attempts（设计内）  : %d  ← S4/S7 在 t_ready 之前的等待"
          % len(pre_ready))
    print("故意打向已死端口的探测         : %d  ← S3 杀 A 之后那一次（期望 D6）"
          % len(dead_port))
    if pre_ready:
        print("后端未就绪的码分布             : %s"
              % json.dumps({c: sum(1 for a in pre_ready if a.get("d_code") == c)
                            for c in sorted({a.get("d_code") for a in pre_ready})},
                           ensure_ascii=False))
    print("-" * 78)
    print("就绪态尝试码直方图：")
    for k in sorted(hist):
        print("   %-26s %5d   %s" % (k, hist[k], D_NAMES.get(k, "")))
    print("-" * 78)
    print("Discovery success rate          : %s" % rate(ok, len(ready)))
    print("First-connect success rate      : %s   ← 后端就绪后的首连"
          % rate(fc_ok, len(fc)))
    print("Restart reconnect success rate  : %s   ← S3：A 被杀 → B 换端口"
          % rate(s3_ok, len(s3)))
    print("UI-first recovery success rate  : %s   ← S4：真退避 0/15/30/60 s"
          % rate(s4_ok, len(s4)))
    if s7:
        print("UI-first 短窗口成功率           : %s   ← S7：修复的启动窗口形态"
              % rate(s7_ok, len(s7)))
    print("-" * 78)
    if s3_lat:
        print("Restart reconnect latency  min/avg/max : %d/%d/%d ms"
              % (min(s3_lat), sum(s3_lat) // len(s3_lat), max(s3_lat)))
    if s4_lat:
        print("UI-first latency（旧退避）min/avg/max  : %d/%d/%d ms"
              % (min(s4_lat), sum(s4_lat) // len(s4_lat), max(s4_lat)))
    if s7_lat:
        print("UI-first latency（启动窗口）min/avg/max: %d/%d/%d ms"
              % (min(s7_lat), sum(s7_lat) // len(s7_lat), max(s7_lat)))
    print("时序违例（bind 必须早于 api.json 发布）: %s" % order_bad)
    print("T2 原子读：read %s / 撕裂 %s / 裸读被拒 %s（OS 行为，仅报）/ "
          "重试读失败 %s / 写失败 %s"
          % (t2.get("reads"), t2.get("torn_reads"),
             t2.get("raw_read_rejections", t2.get("parse_errors")),
             t2.get("retry_read_failures"), t2.get("write_failures")))
    print("T3 只读 data/：api.json 生成=%s 后端退出=%s rc=%s UI 看到=%s"
          % (t3.get("api_json_created"), t3.get("runner_exited"),
             t3.get("runner_rc"), t3.get("probe_d_code")))
    for p in sorted(t4_by_part, key=lambda x: str(x)):
        print("T4 Duplicate %-4s          : %s"
              % (p, rate(t4_by_part[p]["ok"], t4_by_part[p]["n"])))

    metrics = {
        "attempts_ready": len(ready),
        "attempts_pre_ready_expected": len(pre_ready),
        "attempts_dead_port_observation": len(dead_port),
        "successful_discovery": ok,
        "successful_handshake": ok,
        "d_codes_ready": hist,
        "d_codes_pre_ready": {c: sum(1 for a in pre_ready if a.get("d_code") == c)
                              for c in sorted({a.get("d_code") for a in pre_ready})},
        "discovery_success_rate": pct(ok, len(ready)),
        "first_connect_success_rate": pct(fc_ok, len(fc)),
        "restart_reconnect_success_rate": pct(s3_ok, len(s3)),
        "ui_first_recovery_success_rate": pct(s4_ok, len(s4)),
        "ui_first_short_window_success_rate": pct(s7_ok, len(s7)) if s7 else None,
        "restart_reconnect_latency_ms": {
            "min": min(s3_lat) if s3_lat else None,
            "avg": (sum(s3_lat) // len(s3_lat)) if s3_lat else None,
            "max": max(s3_lat) if s3_lat else None},
        "ui_first_recovery_latency_ms": {
            "min": min(s4_lat) if s4_lat else None,
            "avg": (sum(s4_lat) // len(s4_lat)) if s4_lat else None,
            "max": max(s4_lat) if s4_lat else None},
        "ui_first_short_window_latency_ms": {
            "min": min(s7_lat) if s7_lat else None,
            "avg": (sum(s7_lat) // len(s7_lat)) if s7_lat else None,
            "max": max(s7_lat) if s7_lat else None},
        "t1_order_violations": order_bad,
        "t2": {"reads": t2.get("reads"), "torn_reads": t2.get("torn_reads"),
               "raw_read_rejections": t2.get("raw_read_rejections",
                                             t2.get("parse_errors")),
               "retry_read_failures": t2.get("retry_read_failures"),
               "write_failures": t2.get("write_failures")},
        "t3": {"api_json_created": t3.get("api_json_created"),
               "runner_exited": t3.get("runner_exited"),
               "runner_rc": t3.get("runner_rc"),
               "probe_d_code": t3.get("probe_d_code")},
        "t4_duplicate": {str(p): {"n": d["n"], "ok": d["ok"]}
                         for p, d in t4_by_part.items()},
    }
    out = os.path.join(evdir, "metrics.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(metrics, fh, ensure_ascii=False, indent=2)
    print("\n指标已写：%s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
