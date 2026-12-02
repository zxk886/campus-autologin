# -*- coding: utf-8 -*-
"""api/server.py — **localhost HTTP 服务**（Phase 4）。

## 安全设计（这是本模块存在的全部理由）

一个能触���校园网认证、能读日志的 HTTP 服务，安全边界必须先想清楚，
否则"绑 127.0.0.1 就安全了"这个想当然会在第一次浏览器测试时被打脸。
本模块的四条硬性约束：

1. **只监听 `127.0.0.1`，不接受任何外部地址。**
   不用 `0.0.0.0`、不读 `host` 参数、不做"局域网访问"开关。
   绑到 `0.0.0.0` 等于把认证接口暴露给同网段所有人 —— 本机 API 没有认证机制
   （见下），暴露出去就是"任何人都能让你重新认证"。

2. **端口自动选择（0 → 内核分配）。**
   固定端口会有两类问题：① 撞端口起不来；② 固定端口可被**预测**，
   恶意脚本能直接找到它。自动分配配合下面第 3 条，让"猜到端口"这一步也不是免费的。
   实际端口写在 `data/api.json`（见 F8），界面/外部工具从那里读，**不要解析日志**。

3. **不设访问口令 —— 改用来源校验。**
   教科书式的做法是加个 API key，但本机程序读自己的密钥文件和恶意程序读它是
   同一件事（同一用户权限），**防不住真正的攻击者，只增加使用负担**。
   真正能区分"本机界面"和"网页里的恶意脚本"的是 **Origin / Host 头**：

   · 浏览器发起的跨站请求必然带 `Origin`，非本机来源 → **403 拒掉**；
   · 浏览器对 `127.0.0.1` 的简单请求可能不带 `Origin`，此时看 `Sec-Fetch-Site`；
   · 两者都没有（`curl` / Python 脚本 / 本机进程）才放行。

   代价是**同机任意进程仍可调用** —— 但那类调用方能做的事，本来就有
   `autologin.py` 的等价命令行入口，API 没给它任何新能力。

4. **响应体永远不出现凭据。**
   `/api/config` 只回"配没配"（布尔 + 一句说明），
   不回用户名、不回口令、不回 DPAPI 密文。见 `routes/config.py` docstring。

另外三条工程约束：

- **无第三方依赖**（`http.server` + `socketserver` 都是标准库），
  与本项目"后端纯标准库"的定位一致。
- **每个请求一个线程**（`ThreadingHTTPServer`）：`/api/login` 认证最坏要 90 秒，
  单线程会把 `/api/status` 一起堵住。
- **日志脱敏照旧**：`log()` 走 `core/logio` 的统一入口，
  手机号掩码是后加的兜底，这里不重复实现。

## 与 CLI 的关系

`--api` 启动后**独立进程**运行（不进守望循环、不抢 `WATCH_MUTEX`），
所以它可以和一个正在跑的守望并存。绑定动作放在 `finally` 里，
Ctrl+C 一定解得干净。

2026-10-05 启动链修复：`--watch` 也会以**后台线程**承载同一个 server
（`cli/main.py::_start_embedded_api`）—— 生产形态（ONLOGON 任务只跑 `--watch`）
从此自带 API，界面才有 `data/api.json` 可发现。本文件的代码与语义未改：
`--api` 仍是独立进程入口，防重复仍由 `claim_discovery` 把守。
"""

import json
import os
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from api import router
from core import constants as _C
from core.atomic import read_json, write_json_atomic
from core.logio import log
#: 2026-10-06 Phase 1（契约可观测性）：版本号**取自契约声明**，不在这里另写一份
#: 字面量 —— 两处真源必然漂移，而"版本号对不上"是客户端最不该靠猜的事。
#: `ui/` 是纯声明包（零 import、零 IO），不引入环，也不越层（见
#: `static_audit.api_no_low_level_import`：黑名单只有 portal/database/network）。
from ui.contract import API_CONTRACT_VERSION

__all__ = ["LOOPBACK", "API_PREFIX", "API_SELF_NAME", "build_server",
           "serve_forever", "ApiServer", "check_origin", "is_loopback_peer",
           "pick_port", "api_discovery_path", "claim_discovery",
           "clear_discovery", "probe_api_identity"]

#: 唯一允许绑定的地址。**不是默认值，是唯一值。**
LOOPBACK = "127.0.0.1"

#: 端口自动选择的**发现文件**（F8）：`{"pid","port","started_at","address","prefix","auto_picked"}`。
#: 写它是为了让界面/外部工具能可靠找到 API —— 日志是全局追加流（已 46 KB），
#: "第一行日志就是地址"这种说法只在"刚启动完还没别的输出"时成立。
#: ⚠ 这只做**发现**，不改变端口怎么挑（见 `pick_port`）。
API_DISCOVERY_FILE = "api.json"

#: 所有 API 路径的共同前缀。路由表里每条路径都必须以它开头。
API_PREFIX = "/api/"

#: 服务的**自述标识**（`GET /api/` 的 `name`）。
#: 它是"这一坨是不是本后端"的**唯一凭据** —— 界面侧的握手校验同一个值
#: （`api_client.dart::_handshakeFor`），这里的身份确认也用它，两边不许分叉。
API_SELF_NAME = "campus-autologin-local-api"

#: 请求体大小上限（`/api/login` 的 JSON 只有一个字段，1KB 绰绰有余）。
#: 不限大小的 body 会被一条 `{}` 塞满内存 —— 这是本地服务也该有的防线。
MAX_BODY = 4096

#: 允许**不带** Origin / Sec-Fetch-Site 头就放行的情形：命令行客户端。
#: 浏览器发起的请求必带其中之一（fetch/XHR 必带 Origin），
#: 所以"两个头都没有"等价于"不是浏览器发起的"。
_ALLOWED_FETCH_SITES = ("none", "same-origin", "loopback")


def is_loopback_peer(client_address):
    """对端是不是回环地址。**双栈都要认**：`::1`（IPv6 回环）同样是本机。"""
    if not client_address:
        return False
    host = str(client_address[0] if isinstance(client_address, (tuple, list))
               else client_address)
    return host in ("127.0.0.1", "::1", "localhost", "::ffff:127.0.0.1")


def check_origin(headers):
    """浏览器来源校验。返回 `None`（放行）或 `(403, 原因)`。

    判据按可靠性排序（详见模块注释约束③）：

    1. `Sec-Fetch-Site` 存在 → 直接看它（现代浏览器的强制头，伪造不了）；
    2. 有 `Origin` → 必须等于本机的 loopback origin；
    3. 两者都没有 → 当作命令行客户端放行。
    """
    get = lambda k: (headers.get(k) or "").strip()      # noqa: E731
    site = get("Sec-Fetch-Site").lower()
    if site:
        if site in _ALLOWED_FETCH_SITES:
            return None
        return 403, ("Sec-Fetch-Site=%s 是跨站访问，已拒绝"
                     "（本 API 只允许本机界面调用）" % site)
    origin = get("Origin")
    if not origin:
        return None                                   # 命令行客户端
    low = origin.lower()
    if low in ("null",) or low.startswith("http://127.0.0.1") \
            or low.startswith("http://localhost") or low.startswith("http://[::1]"):
        return None
    return 403, "Origin=%s 不是本机来源，已拒绝（不允许网页跨域调用）" % origin


def pick_port(preferred=0, host=LOOPBACK):
    """挑一个可用端口。返回 `(端口, 是否自动挑选)`。

    `preferred > 0` → 尝试该端口，被占就**报错**（用户明确指定的端口被占，
    静默换一个会让"我明明指定了 8788 却连不上"变成玄学）。
    `preferred == 0` → 让内核挑（bind 端口 0）。

    两种方式都用**真实 bind 试探**，而不是"检查一下端口是否被占用" ——
    后者有 TOCTOU 竞态（查完到用之间端口可能被别人抢走），实测中经常发生。

    ⚠ 2026-10-03 F8 删掉了原来的 `PORT_RANGE` 回退分支：那个 `for` 循环写在
    上面这个 `return` 之后（`try` 的 `finally` 之后不可达），**是死代码**，
    于是 `PORT_RANGE` 从来没被真正使用过，而模块 docstring 却宣称
    "默认从 8765 起试探"。内核分配失败本来就该直接失败（换端口等于
    悄悄改了用户要的语义），所以是**删死代码 + 改注释**，不是补活逻辑。
    """
    if preferred and preferred > 0:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind((host, int(preferred)))
            return int(preferred), False
        except OSError:
            raise OSError("指定的端口 %d 已被占用，请换一个（--api-port）"
                          % int(preferred))
        finally:
            s.close()
    # 让内核挑（操作系统保证这一瞬间是独占的）
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind((host, 0))
        return s.getsockname()[1], True
    finally:
        s.close()
    # 2026-10-03 F8：这里原来还有一段"落到 PORT_RANGE 逐个试"的回退分支，
    #   它写在上面这个 `return` 之后 ⇒ **永不可达**（死代码），已随 `PORT_RANGE` 一并删除。

def api_discovery_path():
    """端口发现文件的绝对路径。

    ⚠ **调用时**才取 `BASE_DIR`（`core/constants.py` 的值）—— 验收沙箱靠给模块属性
    赋值来重定向数据目录，若在 import 期把路径算死，测试就会写到生产 `data/`。
    """
    return os.path.join(_C.BASE_DIR, API_DISCOVERY_FILE)


def _port_is_free(port, host=LOOPBACK):
    """真实 bind 试探：这个端口**现在**能不能拿到（= 有没有实例在监听）。"""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind((host, int(port)))
        return True
    except OSError:
        return False
    finally:
        s.close()


def probe_api_identity(port, host=LOOPBACK, timeout=1.5):
    """问一问"这个端口上听着的到底是谁"。

    返回三态（**故意不是布尔** —— "不确定"必须能和"确定是别人"分开）：

    * `"ours"`    —— `GET /api/` 回了本后端的自述标识（[API_SELF_NAME]）；
    * `"other"`   —— 回了**合法 HTTP JSON，但标识不是本后端** ⇒ 确定性证据：
                    这是个无关服务，占着发现文件里的旧端口；
    * `"unknown"` —— 连不上 / 超时 / 答的不是 JSON / 状态码异常。

    调用方只在 `"other"` 时才放行启动；`"unknown"` 一律按"保守拒绝"处理，
    宁可不起，也不冒"出现第二个本 API"的风险。
    """
    try:
        from urllib.request import urlopen
        with urlopen("http://%s:%d/api/" % (host, int(port)),
                     timeout=timeout) as r:
            if int(getattr(r, "status", 0) or 0) != 200:
                return "unknown"
            data = json.loads(r.read().decode("utf-8", "replace"))
    except Exception:                                   # noqa: BLE001
        return "unknown"
    if isinstance(data, dict) and data.get("name") == API_SELF_NAME:
        return "ours"
    return "other"


def claim_discovery(srv):
    """把 `srv` 的实际端口写进发现文件。返回 False = **拒绝绕**（已有实例在跑）。

    ## 拒绕判据为什么是"真实 bind 试探"而不是"信文件里的 pid"

    ① **pid 会被复用** —— 陈旧文件里的 pid 可能早被别的进程占了，
    用它判活会永远拒绕，API 就再也起不来；
    ② **bind 不上就是真的有人在听**，不存在 TOCTOU（探完到用之间那个端口
    仍被那个实例占着）。这与 `pick_port` 的试探思路一致。

    ## 2026-10-06 补一条：**"端口被占" ≠ "已有本后端"**

    原判据有个会**永久卡死**的缺口（发现链复现套件 T4 实测）：陈旧的
    `api.json` 里记着端口 P，而 P 事后被**无关进程**（端口复用、别的软件）
    占了 ⇒ 本后端每次启动都读到"P 有人在听" → 拒绝启动 → **发现文件永远
    停在 P，界面永远 Backend unavailable**，而且看不出原因。

    所以这里加一次**正向身份确认**：用契约里的自述端点 `GET /api/` 看
    `name` 是不是本后端。只有**明确证明那是别人**时才照常启动；超时/拒连/
    答非本 API 的 JSON 一律按原逻辑保守拒绝（绝不因此多起一个本 API）。

    ## 为什么不加单实例互斥

    `--api` **刻意不抢** `WATCH_MUTEX`（`cmd_api` 的 docstring 与 `api_unit` 的
    A5.1 都把这条钉成了断言："可与守望并存"）。而且多起一个 API 是用户自己的
    选择，抢占式清理会杀掉他没打算停的那个。所以这里**只拒绝、不抢**。

    ⚠ 必须在 `ApiServer.start()` **之后**调用：`pick_port` 只是探测并已把 socket
    关掉，真正 bind 的是 `start()` 里的 `ThreadingHTTPServer` ⇒ 只有它知道最终端口。
    """
    path = api_discovery_path()
    old = read_json(path) or {}
    old_port = int(old.get("port") or 0)
    if old_port and not _port_is_free(old_port, srv.host):
        ident = probe_api_identity(old_port, srv.host)
        if ident == "other":
            log("发现文件里的端口 %d 被**别的服务**占用（不是 campus-autologin "
                "本地 API，自述 name 不符）—— 本实例照常启动并改写发现文件 %s"
                % (old_port, path), level="warn")
        else:
            log("本地 API 已有实例在 %s:%d 上跑（发现文件 %s，身份=%s），本次不启动"
                % (srv.host, old_port, path, ident))
            return False
    payload = {
        "pid": os.getpid(),
        "port": int(srv.port),
        "started_at": int(time.time()),
        "address": srv.host,
        "prefix": API_PREFIX,
        "auto_picked": bool(srv.auto_picked),
    }
    # 2026-10-06 发现链加固：**这张纸是界面发现自己后端的唯一通道**，
    # 比通用原子写更值得多扛几次瞬时占用。Windows 上杀软 / 索引器 / 正在读它的
    # 界面都会让 `os.replace` 报 PermissionError，`write_json_atomic` 已经重试
    # 6 次；这里再包一层"退避重试 + 明确记日志"，因为**写不出去 = 界面永远
    # Backend unavailable**，而原先这条路径**静默**（嵌入形态里只留一行
    # "本地 API 未随守望启动：<OSError>"，看不出是权限还是占用）。
    last = None
    for attempt in range(3):
        try:
            write_json_atomic(path, payload, ensure_ascii=False, indent=2)
            last = None
            break
        except OSError as e:                    # PermissionError 是 OSError 子类
            last = e
            log("发现文件写入失败（第 %d/3 次）：%s —— %r。"
                "界面此期间发现不了本后端；正在退避重试。"
                % (attempt + 1, path, e), level="warn")
            time.sleep(0.15 * (attempt + 1))
    if last is not None:
        raise OSError(
            "无法写入端口发现文件 %s（%r）。界面将发现不了本后端（Backend "
            "unavailable）。常见原因：① data 目录不可写 —— 手动拷进 "
            "Program Files 而没跑安装程序时 data 未授予 Users 修改权限；"
            "② 该文件被杀软/索引器持续占用。" % (path, last))
    return True


def clear_discovery(pid=None):
    """退出时清掉发现文件。**只清自己的**（pid 对不上就不动）。

    `pid` 省略时用本进程 pid。返回是否真的删了。
    """
    path = api_discovery_path()
    want = os.getpid() if pid is None else int(pid)
    cur = read_json(path) or {}
    if int(cur.get("pid") or 0) != want:
        return False                      # 别人的文件，别删
    try:
        os.remove(path)
        return True
    except OSError:
        return False


class _Handler(BaseHTTPRequestHandler):
    """把 HTTP 协议翻译成 `router.dispatch()` 的一次调用。**不含业务**。"""

    server_version = "CampusAutoLoginAPI/1"
    sys_version = ""                                    # 不暴露 Python 版本
    protocol_version = "HTTP/1.1"                      # 支持 keep-alive，省连接开销

    # ---- 基础输出 ----
    def _send(self, status, headers, body):
        self.send_response(status)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            pass                                        # 客户端提前断开，正常的

    def _reject(self, status, code, message):
        st, hd, bd = router.error_response(status, code, message)
        self._send(st, hd, bd)

    # ---- 日志：走统一入口（手机号掩码的兜底在这里生效）----
    def log_message(self, fmt, *args):
        """覆盖默认实现：默认往 stderr 写，而本进程可能有 pythonw 没有控制台。"""
        log("api %s" % (fmt % args), echo=False, level="debug")

    # ---- 请求解析 ----
    def _parse(self):
        """拆出 `(path, query, body)`。成功返回三元组，失败抛 `ValueError`。

        ⚠ 失败一律用**异常**而不是"返回错误元组"：上一次这里返回的是
        `(None, None, (msg, code))`，而调用点按 `(path, query, err)` 解包 ——
        于是成功路径的第三位必须是 `(None, None)` 才能对齐，类型完全对不上，
        一有请求就 `TypeError`，表现为"连上就断"。异常把两种情况分得干干净净。
        """
        raw = self.path or "/"
        path, _, qs = raw.partition("?")
        query = {}
        if qs:
            from urllib.parse import unquote_plus
            for part in qs.split("&"):
                if not part:
                    continue
                k, _s, v = part.partition("=")
                try:
                    query[unquote_plus(k)] = unquote_plus(v)
                except Exception:                        # noqa: BLE001
                    query[k] = v
        body = {}
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            length = 0
        if length > MAX_BODY:
            raise ValueError((413, "请求体 %d 字节，超过上限 %d" % (length, MAX_BODY)))
        if length > 0:
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8", "replace"))
            except (ValueError, UnicodeDecodeError):
                raise ValueError((400, "请求体不是合法 JSON"))
            if not isinstance(body, dict):
                raise ValueError((400, "请求体必须是 JSON 对象"))
        return path, query, body

    # ---- 方法分发 ----
    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def do_OPTIONS(self):
        # 明确**不**支持 CORS 预检：返回 405 而不是回 CORS 头。
        # 回 CORS 头等于宣告"任何网页都能调我"，那正是要防的事。
        self._reject(405, "cors-not-allowed", "本 API 不允许跨域，不支持 OPTIONS")

    def do_PUT(self):
        self._reject(405, "method-not-allowed", "只支持 GET / POST")

    def do_DELETE(self):
        self._reject(405, "method-not-allowed", "只支持 GET / POST")

    def _handle(self, method):
        # ① 对端必须是回环（防御纵深：即使 bind 写错也拒）
        if not is_loopback_peer(self.client_address):
            self._reject(403, "non-loopback", "只接受来自 127.0.0.1 的请求")
            return
        # ② 来源校验（挡浏览器里的恶意脚本）
        bad = check_origin(self.headers)
        if bad is not None:
            self._reject(403, "origin-rejected", bad[1])
            return
        # ③ 解析
        try:
            path, query, body = self._parse()
        except ValueError as e:
            code, msg = e.args[0] if e.args and isinstance(e.args[0], tuple) \
                else (400, str(e))
            self._reject(code, "bad-request", msg)
            return
        # ④ 服务自述端点
        if path.rstrip("/") in ("/api", "") and method == "GET":
            st, hd, bd = router.json_response(200, {
                "ok": True, "name": API_SELF_NAME,
                "prefix": API_PREFIX, "endpoints": router.routes_view(),
                # 2026-10-06 Phase 1（ADR v1.1 §7.4）：**兑现**契约里那句既有声明
                # `ApiContract.contract_version()`。此前版本号只在 `ui/contract.py`
                # **声明**、HTTP 上拿不到 ⇒ 真要协商版本时，客户端连"对面是第几版"
                # 都问不出来（ADR v1.0 §1.2 G-5 的"唯一既有缺口"）。
                # ⚠ 纯追加：既有四个键的**键名 / 类型 / 语义**一字未改，
                #    因此对老 UI 无感（握手只取 name/prefix，见 api_client.dart）。
                "contract_version": API_CONTRACT_VERSION})
            self._send(st, hd, bd)
            return
        # ⑤ 交给路由表
        client = "%s:%s" % (self.client_address[0], self.client_address[1])
        st, hd, bd = router.dispatch(method, path, query, body, client)
        self._send(st, hd, bd)


class ApiServer(object):
    """把 server 装起来的一层薄壳。**只做 bind 与生命周期**，不含业务。"""

    def __init__(self, port=0, host=LOOPBACK):
        # ⚠ 不接受外部传入的 host —— 唯一合法值是 LOOPBACK。
        #   参数留着是为了让"以后也许要支持别的地址"这句话在代码里**显式可见**，
        #   而不是因为它方便。
        if host != LOOPBACK:
            raise ValueError("本 API 只允许监听 %s，不接受其它地址" % LOOPBACK)
        self.host = LOOPBACK
        self.port, self.auto_picked = pick_port(port, self.host)
        self._httpd = None

    @property
    def base_url(self):
        return "http://%s:%d" % (self.host, self.port)

    def start(self):
        """bind + listen。返回 self。"""
        if self._httpd is None:
            self._httpd = ThreadingHTTPServer((self.host, self.port), _Handler)
            # 端口 0 分配时，bind 之后要重新取真实端口
            self.port = self._httpd.server_address[1]
        return self

    def serve_forever(self, poll=0.5):
        if self._httpd is None:
            self.start()
        self._httpd.serve_forever(poll_interval=poll)

    def shutdown(self):
        """停 serve 循环并关 socket。⚠ 只能在 `serve_forever()` **正在运行**时调用，
        且必须来自**另一个**线程 —— `BaseServer.shutdown()` 会死等循环退出，
        对一个从未进入 serve 循环的实例调用 = 永久挂死（2026-10-05 修，
        拒绝路径改用 `close()`，见模块级 `serve_forever` 的 claim 分支）。
        """
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
            except Exception:                            # noqa: BLE001
                pass
            try:
                self._httpd.server_close()
            except Exception:                            # noqa: BLE001
                pass
            self._httpd = None

    def close(self):
        """只关监听 socket，**不等** serve 循环 —— 用于"bind 了但从未 serve"的场合
        （claim_discovery 拒绝路径）：那里没有任何循环可停，`shutdown()` 会挂死。
        """
        if self._httpd is not None:
            try:
                self._httpd.server_close()
            except Exception:                            # noqa: BLE001
                pass
            self._httpd = None

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.shutdown()
        return False


def build_server(port=0):
    """只 bind 不 serve —— 验收套件用它（起在后台线程里跑真请求）。"""
    return ApiServer(port=port).start()


def serve_forever(port=0, stop_event=None):
    """阻塞式服务。`stop_event` 给了就可中断（离线单测用）。

    返回实际监听的端口 —— 端口是自动挑的，调用方需要它来拼 URL。
    """
    srv = ApiServer(port=port).start()
    # ⚠ 必须**在 start() 之后**写发现文件：pick_port 只是探测并已关掉 socket，
    #   真正 bind 的是 start() 里的 ThreadingHTTPServer ⇒ 只有它知道最终端口。
    #   拒绕时抛 OSError —— cmd_api 的 `except OSError` 会打印「启动失败」并给 RC_FAILED；
    #   若只 return，cmd_api 会因为看不到异常而返回 RC_OK（= 骗人）。
    if not claim_discovery(srv):
        # ⚠ 必须 close() 而不是 shutdown()：此时尚未进入 serve 循环，
        #   shutdown() 会死等一个永远不会置位的退出事件 → 进程挂死
        #   （2026-10-05 修复；症状是"第二个 --api 永不退出"）。
        srv.close()
        raise OSError("端口 %d 上已有一个 API 实例在运行（发现文件 %s）；"
                      "要同时跑两个，请给其中一个加 --api-port=N"
                      % (srv.port, api_discovery_path()))
    log("本地 API 已启动：%s%s（%s，发现文件 %s）"
        % (srv.base_url, API_PREFIX,
           "端口自动分配" if srv.auto_picked else "使用指定端口 %d" % srv.port,
           api_discovery_path()))
    for route in router.routes_view():
        log("  · %-4s %s —— %s" % (route["method"], route["path"], route["doc"]))
    t = None
    try:
        if stop_event is None:
            srv.serve_forever()
        else:
            def _wait():
                stop_event.wait()
                threading.Thread(target=srv.shutdown, daemon=True).start()

            t = threading.Thread(target=_wait, daemon=True)
            t.start()
            srv.serve_forever()
    except KeyboardInterrupt:
        log("收到 Ctrl+C，正在关闭本地 API…")
    finally:
        srv.shutdown()
        # 只清自己那份（clear_discovery 内部会比对 pid）
        if clear_discovery():
            log("本地 API 已关闭（端口 %d），发现文件已清理" % srv.port)
        else:
            log("本地 API 已关闭（端口 %d）" % srv.port)
    return srv.port
