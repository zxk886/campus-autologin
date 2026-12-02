"""network/iface.py

网络底座：带源地址绑定的 HTTP、网卡与 SSID 查询。

由 src/autologin.py 机械搬移而来（2026-10-01 分层重构），
**函数体未做任何改写**；跨模块依赖由工具按 AST 引用自动生成。
"""

import ctypes
import ctypes.wintypes as wt
import json
import socket

# 2026-10-03 F4：Windows 子进程输出的统一解码入口（多编码 + latin-1 兜底）
from core.proc import run_windows_text


def local_ip():
    """取默认出口网卡 IP（校园网未认证时即为 wlanuserip）。"""
    for target in ("223.5.5.5", "114.114.114.114", "8.8.8.8"):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect((target, 80))
            return s.getsockname()[0]
        except Exception:
            continue
        finally:
            s.close()
    try:
        return socket.gethostbyname(socket.gethostname())
    except Exception:
        return None
def wlan_interfaces_text():
    """跑一次 `netsh wlan show interfaces` 并解码，返回文本（失败返回 None）。

    抽出来的理由（2026-10-01 网络健康诊断）：`current_ssid()` 要 SSID、诊断要
    「网卡状态」，两者都在**同一条 netsh 输出**里。以前各起一个子进程的话，
    每轮体检就多出一次 ~131 ms 的进程创建 —— 而"不要增加高频请求/开销"是硬要求。
    现在统一走这里，**一次调用同时喂两边**。

    ⚠ 2026-10-03 F4：解码统一到 `core.proc.decode_console_output`（多编码 +
    latin-1 兜底）。原来这里是本文件里**第一份**容错解码拷贝，与下面
    `_gateway_via_route_print` 的那份是复制粘贴（一个 `return` 一个 `break`）⇒
    同一套容错逻辑有两份实现、两处会各自漂移。
    """
    r = run_windows_text(["netsh", "wlan", "show", "interfaces"], timeout=10)
    return r.stdout or None
def current_ssid():
    """当前关联的无线 SSID（取不到返回 None）。"""
    text = wlan_interfaces_text()
    if not text:
        return None
    try:
        for line in text.splitlines():
            s = line.strip()
            if s.startswith("SSID") and "BSSID" not in s:
                return s.split(":", 1)[1].strip()
    except Exception:                                        # noqa: BLE001
        pass
    return None
def net_identity(source_ip=None, ssid=None):
    """网络身份 = (SSID, 出口IP)。

    用来判断"认证过程中有没有换过网络"。这一点很关键：本机经常在校园网和
    别的有外网的路由器（如手机热点/宿舍路由）之间来回切，如果登录前后网络身份变了，
    那"能上外网"是那个网络给的，**不能算作校园网认证成功**。

    `ssid` 传值就直接复用（`main()` 本轮已经读过一次，省一次 netsh 子进程，P2-2）；
    不传才自己去读。
    """
    return ((ssid if ssid else current_ssid()), source_ip or local_ip())
def _ident_str(ident):
    """把 (SSID, IP) 打成一句人看得懂的描述，用于日志。"""
    try:
        ssid, ip = ident
    except Exception:
        return "?"
    return "%s @ %s" % (ssid or "未知SSID", ip or "未知IP")
class _MIB_IPFORWARDROW(ctypes.Structure):
    """iphlpapi 的 `MIB_IPFORWARDROW`：**14 个 DWORD，顺序不能动**。

    `GetBestRoute()` 靠这个结构回填下一跳（默认路由时即网关）。
    字段少写一个后面全错位；这里的个数与 `netioapi.h` 一致。
    """

    _fields_ = [("dwForwardDest", wt.DWORD), ("dwForwardMask", wt.DWORD),
                ("dwForwardPolicy", wt.DWORD), ("dwForwardNextHop", wt.DWORD),
                ("dwForwardIfIndex", wt.DWORD), ("dwForwardType", wt.DWORD),
                ("dwForwardProto", wt.DWORD), ("dwForwardAge", wt.DWORD),
                ("dwForwardNextHopAS", wt.DWORD), ("dwForwardMetric1", wt.DWORD),
                ("dwForwardMetric2", wt.DWORD), ("dwForwardMetric3", wt.DWORD),
                ("dwForwardMetric4", wt.DWORD), ("dwForwardMetric5", wt.DWORD)]


def _gateway_via_iphlpapi(source_ip=None):
    """`GetBestRoute(0.0.0.0, 源地址)` 取默认路由下一跳；失败返回 None。

    为什么不用 `route print` / `ipconfig` 解析：状态面板会被**反复刷新**，
    每刷一次多起一个子进程太浪费；而且那两个命令的输出字段名随系统语言变
    （中英文字段名两套正则），解析很脆。Win32 API 一次调用、几微秒、没有副作用。

    ⚠ ctypes 一律先声明 argtypes/restype（本项目栽过两次 64 位句柄截断的亏）。
    `dwForwardNextHop` 是 **in_addr**（网络字节序的 DWORD），用 `<I` 还原字节序。
    """
    try:
        iphlp = ctypes.WinDLL("iphlpapi", use_last_error=True)
        iphlp.GetBestRoute.argtypes = [wt.DWORD, wt.DWORD,
                                       ctypes.POINTER(_MIB_IPFORWARDROW)]
        iphlp.GetBestRoute.restype = wt.DWORD            # 0 = NO_ERROR
        srcs = []
        if source_ip:
            try:
                srcs.append(int.from_bytes(socket.inet_aton(source_ip), "little"))
            except OSError:
                pass
        srcs.append(0)                                   # 0 = 未指定源地址
        for src in srcs:
            row = _MIB_IPFORWARDROW()
            if iphlp.GetBestRoute(0, src, ctypes.byref(row)) != 0:
                continue                                 # 换个源地址再试
            hop = int(row.dwForwardNextHop or 0)
            if hop in (0, 0xFFFFFFFF):
                continue                                 # 0.0.0.0 / 广播 → 没有默认路由
            return socket.inet_ntoa(hop.to_bytes(4, "little"))
    except Exception:                                    # noqa: BLE001
        pass
    return None
def _gateway_via_route_print():
    """`route print -4` 的兜底解析；只在上面那条 API 失败时才会走到。

    取「目的 = 0.0.0.0 且掩码 = 0.0.0.0」那一行的第 3 列（Gateway）。

    ⚠ 2026-10-03 F4：解码统一到 `core.proc.decode_console_output`（原来是本文件
    里**第二份**容错解码拷贝，与 `wlan_interfaces_text()` 那份是复制粘贴）。
    行为等价性：原来"两种编码都失败"→ `text` 留空 → 循环不执行 → 落到函数末尾的
    `return None`；现在 latin-1 兜底保证解出**非空**串 → 循环会执行 ——
    而要找的那行 `0.0.0.0  0.0.0.0  <网关>` 是**纯 ASCII**，latin-1 与 ASCII
    逐字节等价 ⇒ 结果相同。
    """
    r = run_windows_text(["route", "print", "-4"], timeout=10)
    if r is not None:
        for line in (r.stdout or "").splitlines():
            parts = line.split()
            if len(parts) >= 3 and parts[0] == "0.0.0.0" and parts[1] == "0.0.0.0":
                return parts[2]
    return None
def default_gateway(source_ip=None):
    """本机默认网关（IPv4）；读不到返回**空串**（不抛异常）。

    状态面板「网络 · 网关」用。顺序：iphlpapi（无子进程）→ `route print -4` 兜底。
    校园网未认证时网关通常还在（BRAS 只是不放行），所以它是"网卡到网关"这一段
    是否正常的有效信号 —— 与 DNS/HTTPS 合起来才能区分"没连上"和"连上了没认证"。
    """
    gw = _gateway_via_iphlpapi(source_ip)
    if not gw:
        gw = _gateway_via_route_print()
    return gw or ""
def _ssid_for_record(ident=None, params=None):
    """`state.json` 流水里 `ssid` 该写什么：**本机实际连的 Wi-Fi 名**。

    2026-10-01 复盘：以前写的是**门户参数**里的 ssid（`index.wlan` 重定向 URL 带的值，
    取不到就用兜底常量 `CUCC-SXXY`）。于是流水里会出现
    "网络明明是 `太谷农大-cucc-19343-2.4G`、却记成 `CUCC-SXXY`" 的怪事 ——
    门户那个值只说明"门户按哪个区域发参数"，跟本机连的是哪张 AP 无关，
    事后翻流水容易被它带偏（判断"认证中有没有换网"走的是 `net_identity()`，一直是真实 SSID）。

    `ident` 传认证结束时的网络身份 `(SSID, IP)`：那是刚核对过换网用的同一份值，
    直接复用即可，不再多跑一次 netsh。真读不到 SSID（个别驱动 / 网卡被禁用）
    才退回门户值，保证字段不为空。
    """
    try:
        real = ident[0] if ident else None
    except Exception:           # noqa: BLE001
        real = None
    if real:
        return str(real)
    try:
        return str((params or {}).get("ssid") or "")
    except Exception:           # noqa: BLE001
        return ""
