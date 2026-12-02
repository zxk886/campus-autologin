# -*- coding: utf-8 -*-
"""domain/guard.py —— 校园网护栏：**只认 SSID 前缀**（纯判定，零依赖）。

## 唯一判据（方案 §7）

只有 SSID 前缀命中 `CAMPUS_SSID_PREFIXES` 才算校园网。**出口 IP 不参与放行**，
只用来说明日志（`campus_ip_hint`）。

为什么把 IP 排除在判据之外：校园网段（`10.184.`）**别的网络也可能用**，
反过来校园网也有 IP 池调整的时候。更要紧的是"读不到 SSID"必须判成
`CAMPUS_UNKNOWN` 而**不是**校园网 —— 一旦"未知"被当成校园网，脚本就会在
酒店 / 家里 / 手机热点上拿着学号密码去打别人的门户，那是最坏的结果。
所以宁可少认证一次（漏），也不多认证一次（错）。

## 严格判定的两处落地

* `campus_ssid_state` 返回三态，`CAMPUS_UNKNOWN` 是一个**独立**的态，不并入任何一个；
* `campus_ssid_ok` 只在 `CAMPUS_ON` 时返回 True —— 调用方拿到的布尔量不会
  把"未知"悄悄当"是"。

前缀比较前统一 `strip().lower()`：`netsh` 输出的 SSID 大小写与首尾空白不稳定
（实测同一 AP 在不同驱动下 "CUCC-SXXY" / "cucc-sxxy " 都出现过）。
"""

CAMPUS_SSID_PREFIXES = ("太谷农大-cucc",)
CAMPUS_IP_HINTS = ("10.184.",)
CAMPUS_ON, CAMPUS_OFF, CAMPUS_UNKNOWN = "campus", "not-campus", "unknown"


def campus_ssid_state(ssid):
    """当前 SSID 属于哪一类：`CAMPUS_ON` / `CAMPUS_OFF` / `CAMPUS_UNKNOWN`。

    **唯一判据**（方案 §7）：只有前缀命中 `CAMPUS_SSID_PREFIXES` 才算校园网；
    读不到 SSID（None / 空串 / netsh 拿不到）→ UNKNOWN，**不猜它是校园网**。
    出口 IP 只用于日志诊断（`campus_ip_hint`），不参与放行。
    """
    s = str(ssid or "").strip().lower()
    if not s:
        return CAMPUS_UNKNOWN
    for prefix in CAMPUS_SSID_PREFIXES:
        if s.startswith(str(prefix).lower()):
            return CAMPUS_ON
    return CAMPUS_OFF


def campus_ssid_ok(ssid):
    """是不是校园网（严格判定；UNKNOWN 视为"不是" —— 别拿未知网络当校园网用）。"""
    return campus_ssid_state(ssid) == CAMPUS_ON


def campus_ip_hint(ip):
    """出口 IP 是否落在校园网段（**只作诊断**：日志与自检的提示用）。"""
    return bool(ip and str(ip).startswith(CAMPUS_IP_HINTS[0]))
