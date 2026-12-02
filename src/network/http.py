"""network/http.py

网络底座：带源地址绑定的 HTTP、网卡与 SSID 查询。

由 src/autologin.py 机械搬移而来（2026-10-01 分层重构），
**函数体未做任何改写**；跨模块依赖由工具按 AST 引用自动生成。
"""

import http.client as _httpclient
import threading
import urllib.error
import urllib.parse
import urllib.request

from core.constants import UA


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None
class _SourceHTTPHandler(urllib.request.HTTPHandler):
    """允许把请求绑定到指定本机 IP（多网卡 / VPN 环境下的保险措施）。"""

    def __init__(self, source_ip=None):
        self.source_ip = source_ip
        super().__init__()

    def http_open(self, req):
        args = {"source_address": (self.source_ip, 0)} if self.source_ip else {}
        return self.do_open(_httpclient.HTTPConnection, req, **args)
_OPENER_CACHE = {}           # source_ip → opener（只缓存"无 cookie jar"的探测路径）
_OPENER_LOCK = threading.Lock()
def _opener(source_ip=None, jar=None):
    """取一个 urllib opener。

    性能：不带 cookie jar 的（**探测路径**）**复用**同一个 opener。
    以前每次请求都 `build_opener()` —— 那会重建 `OpenerDirector` + 十来个 handler，
    实测（tracemalloc）是程序长跑内存增长的最大来源，也是纯粹的分配抖动。
    带 jar 的（登录会话）仍每次新建，避免不同会话之间串 cookie。
    """
    if jar is None:
        key = source_ip or ""
        op = _OPENER_CACHE.get(key)
        if op is not None:
            return op
        with _OPENER_LOCK:
            op = _OPENER_CACHE.get(key)          # 双重检查，避免并发时建两份
            if op is None:
                op = urllib.request.build_opener(
                    _NoRedirect, _SourceHTTPHandler(source_ip),
                    urllib.request.ProxyHandler({}))
                _OPENER_CACHE[key] = op
            return op
    return urllib.request.build_opener(
        _NoRedirect, _SourceHTTPHandler(source_ip),
        urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(jar))
def http(method, url, data=None, source_ip=None, jar=None, timeout=8, headers=None):
    if isinstance(data, dict):
        data = urllib.parse.urlencode(data).encode("utf-8")
    h = {"User-Agent": UA, "Accept": "*/*", "Connection": "close"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with _opener(source_ip, jar).open(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()
    except Exception as e:
        return None, {}, str(e).encode("utf-8", "ignore")
