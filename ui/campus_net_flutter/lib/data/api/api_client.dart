/// 本地后端 HTTP 客户端（**职责刻意很薄**）。
///
/// 只负责：地址发现 · 发请求 · 超时 · 读响应体 · JSON decode · 错误分类。
/// **不负责**：业务状态判断、retry 策略、watchdog、OCR、认证策略、backoff
/// —— 那些全部属于后端（UI 只调五个只读/触发端点，认证是其中一个 `POST /api/login`，
/// 自 Phase 1B 起已接通）。
///
/// 实现要点：
/// - 用 `dart:io` 的 [HttpClient]（**不引入 http / dio / retrofit**）；
/// - **不发** `Origin` / `Sec-Fetch-Site`：后端的安全边界是"浏览器跨站请求拒绝、
///   原生客户端放行"，这两个头是浏览器的东西，原生客户端本来就不带；
/// - 超时按契约分两档：浅探测/日志/配置 10 s，深探测与 `POST /api/login` 120 s；
/// - 地址缓存，但**失败后下次重新发现** —— 后端重启会换端口（端口是内核分配的）。
///
/// 2026-10-06 discovery 加固（见 `tool/discovery_probe.dart` 与
/// `tests/discovery/discovery_smoke.py` 的复现证据）：
/// - **DISCOVERED ≠ CONNECTED**：读到 `api.json` 只算"发现"，还要 `GET /api/`
///   握手确认"这就是本后端、且它现在真的在答" —— 见 [ensureConnected]；
/// - 失败按 D1..D8 细分（[DiscoveryStage]），不再一律"找不到后端地址"。
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'api_discovery_diagnosis.dart';
import 'api_endpoints.dart';
import 'api_errors.dart';

class ApiClient {
  ApiClient({
    ApiEndpointLocator locator = const ApiEndpointLocator(),
    HttpClient? httpClient,
    Directory? appDirectory,
    Map<String, String>? environment,
    List<Directory>? extraRoots,
  })  : _locator = locator,
        _appDirectory = appDirectory,
        _environment = environment,
        _extraRoots = extraRoots,
        _http = httpClient ??
            (HttpClient()
              ..connectionTimeout = defaultTimeout
              // 后端是本地服务，别跟着系统代理走（`Connection: close` 由后端控制）
              ..findProxy = (_) => 'DIRECT');

  /// 契约：浅探测 / 日志 / 配置。
  static const Duration defaultTimeout = Duration(seconds: 10);

  /// 契约：深探测与 `POST /api/login`（内部最坏等 90 s 网络就绪）。
  static const Duration longTimeout = Duration(seconds: 120);

  final ApiEndpointLocator _locator;
  final HttpClient _http;
  final Directory? _appDirectory;
  final Map<String, String>? _environment;
  final List<Directory>? _extraRoots;

  ApiEndpoint? _endpoint;

  /// 本次客户端实例的创建时刻。用于 D5（陈旧发现文件）判定：
  /// 发现文件的 mtime **早于本实例启动**、且这个实例从未成功过 ⇒ 它多半是
  /// 上一个已退出实例留下的残留。纯本机文件检查，不用任何进程/权限 API。
  final DateTime _sessionStart = DateTime.now();

  /// 是否已经**握手通过**（DISCOVERED → CONNECTED）。
  bool _connected = false;

  /// 这个实例是否曾经成功连上过后端（用来区分 D5 与 D6）。
  bool _everConnected = false;

  /// 已完成发现的地址（未发现时为 null）。
  ApiEndpoint? get endpointOrNull => _endpoint;

  /// 是否处于"已连接"（发现 + 握手都过了）。
  bool get isConnected => _connected;

  /// 丢弃缓存的地址（下次请求重新发现）—— 后端重启/换端口时靠它恢复。
  void invalidateEndpoint() {
    _endpoint = null;
    _connected = false;               // 握手结论随地址一起作废
  }

  Future<ApiEndpoint> endpoint() async {
    final cached = _endpoint;
    if (cached != null) return cached;
    final found = await _locator.locate(
      appDirectory: _appDirectory,
      environment: _environment,
      extraRoots: _extraRoots,
    );
    _endpoint = found;
    return found;
  }

  /// **发现 → 连接**：先定位 endpoint（DISCOVERED），再用 `GET /api/` 握手
  /// 校验它确实响应且是 campus-autologin 本地 API（CONNECTED）。
  ///
  /// 为什么必须有这一步：`data/api.json` 存在，**不等于**后端已经可用 ——
  /// 文件可能是上一个实例的残留（D5），也可能刚好写在 socket 就绪之前的
  /// 那几毫秒里（D7）。握手是唯一的"可用"证据。
  ///
  /// 握手只在**每次（重新）发现之后**做一次（`_connected` 缓存），
  /// 成功后同一个 endpoint 上的后续请求不再重复握手 —— 不会放大轮询成本。
  Future<ApiEndpoint> ensureConnected({Duration? timeout}) async {
    final ep = await endpoint();
    if (_connected) return ep;
    await _handshakeFor(ep, timeout ?? defaultTimeout);
    _connected = true;
    _everConnected = true;
    return ep;
  }

  /// 对一个已知 endpoint 做握手：`GET /api/` + 校验 `name` / `prefix`。
  Future<void> _handshakeFor(ApiEndpoint ep, Duration timeout) async {
    final json = await _request('GET', ep.uri('/api/'), null, timeout,
        endpoint: ep);
    final name = json['name'];
    if (name != 'campus-autologin-local-api') {
      throw ApiDiscoveryError(
        '目标不是 campus-autologin 本地 API（name=$name）',
        stage: DiscoveryStage.discoveryFileInvalid,
        pid: ep.pid,
        port: ep.port,
      );
    }
    final prefix = json['prefix'];
    if (prefix != '/api/') {
      throw ApiDiscoveryError(
        '后端 prefix 与契约不符（$prefix）',
        stage: DiscoveryStage.discoveryFileInvalid,
        pid: ep.pid,
        port: ep.port,
      );
    }
  }

  /// 握手探活（等价 [ensureConnected]；保留旧名字，避免调用方分叉出第二条握手路径）。
  Future<ApiEndpoint> handshake({Duration? timeout}) =>
      ensureConnected(timeout: timeout);

  /// `GET` 并解析顶层 JSON 对象。
  Future<Map<String, dynamic>> getJson(
    String path, {
    Map<String, String>? query,
    Duration? timeout,
    bool forceRediscover = false,
  }) async {
    if (forceRediscover) invalidateEndpoint();
    final ep = await endpoint();
    return _request('GET', ep.uri(path, query), null, timeout ?? defaultTimeout,
        endpoint: ep);
  }

  /// `POST` JSON 并解析顶层 JSON 对象。
  Future<Map<String, dynamic>> postJson(
    String path,
    Map<String, dynamic> body, {
    Map<String, String>? query,
    Duration? timeout,
  }) async {
    final ep = await endpoint();
    final uri = ep.uri(path, query);
    return _request('POST', uri, jsonEncode(body), timeout ?? longTimeout,
        endpoint: ep);
  }

  /// 客户端实测一次往返耗时（Dashboard 的 `Latency` 就靠它 ——
  /// **这是客户端测量值，不是后端上报的延迟**）。
  Future<Duration> measureRoundTrip(String path, {Duration? timeout}) async {
    final ep = await endpoint();
    final uri = ep.uri(path, const {'deep': 'false'});
    final sw = Stopwatch()..start();
    await _request('GET', uri, null, timeout ?? defaultTimeout, endpoint: ep);
    sw.stop();
    return sw.elapsed;
  }

  /// 连接层失败的细分：D5（陈旧发现文件）还是 D6（端点连不上）。
  ///
  /// 判据只用本机文件元数据，**不探测进程存活**（那需要更高权限的 API，
  /// 且 pid 会被复用，判活本就不可靠）：
  /// 发现文件的 mtime 明显早于本实例启动、且本实例从没成功过 ⇒ D5。
  ///
  /// ⚠ 必须有 [staleGrace] 容差：Windows 的**文件时间戳更新有系统时钟粒度**
  /// （实测同一进程内"先建客户端、后写文件"，读回来的 mtime 仍可能早于
  /// 客户端创建时刻，粒度可达十几毫秒）—— 不留容差会把"刚写的新文件"
  /// 误判成陈旧。真正的陈旧残留来自上一次运行，差着秒/分钟量级。
  static const Duration staleGrace = Duration(seconds: 2);

  DiscoveryStage _stageForConnectionFailure(ApiEndpoint? ep) {
    if (_everConnected || ep == null || ep.source.isEmpty) {
      return DiscoveryStage.endpointUnreachable;
    }
    try {
      final f = File(ep.source);
      if (!f.existsSync()) return DiscoveryStage.endpointUnreachable;
      final cutoff = _sessionStart.subtract(staleGrace);
      if (f.lastModifiedSync().isBefore(cutoff)) {
        return DiscoveryStage.staleDiscovery;
      }
    } on FileSystemException {
      // 读不到元数据 → 保守判 D6，不猜
    }
    return DiscoveryStage.endpointUnreachable;
  }

  Future<Map<String, dynamic>> _request(
    String method,
    Uri uri,
    String? body,
    Duration timeout, {
    ApiEndpoint? endpoint,
  }) async {
    // 退出路径：客户端已关闭后仍可能有后台任务试图请求（认证后的深探测、
    // 轮询、日志刷新）。必须给它一个**已分类**的失败，而不是让
    // `dart:io` 的 `Bad state: Client is closed` 冒成未处理异常。
    if (_closed) {
      throw const ApiConnectionError('本地后端客户端已关闭（应用正在退出）');
    }

    HttpClientRequest? request;
    try {
      request = await (method == 'POST'
              ? _http.postUrl(uri)
              : _http.getUrl(uri))
          .timeout(timeout);

      // 明确带上 Accept 与（POST 时的）Content-Type；
      // **不设置** Origin / Sec-Fetch-Site —— 原生客户端的身份就是"两者都没有"。
      request.headers.set(HttpHeaders.acceptHeader, 'application/json');
      if (body != null) {
        request.headers.contentType =
            ContentType('application', 'json', charset: 'utf-8');
        // ⚠ 必须**显式定长**：dart:io 在未设 contentLength 时会改走
        // `Transfer-Encoding: chunked`，而后端（Python `http.server`）只按
        // `Content-Length` 读体、不认 chunked ⇒ body 一个字节都没被消费，
        // 残留在 keep-alive 连接上被当成"下一条请求行"（实测：14 字节的
        // `{"force":true}` 让后端日志出现 `Bad request syntax ('E')`，
        // E 就是其块长度行 0xE=14），协议从此错位 —— 客户端随后把错位响应
        // 喂给 dart:io 的解析器，抛 `HttpException("Invalid request method")`
        // （该文案是解析器对"响应流不以状态行开头"的措辞），界面于是挂
        // `Backend unavailable — 本地后端连接异常：Invalid request method`。
        final bytes = utf8.encode(body);
        request.contentLength = bytes.length;
        request.add(bytes);
      }

      final response = await request.close().timeout(timeout);
      final text = await response
          .transform(utf8.decoder)
          .join()
          .timeout(timeout);

      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw _asHttpError(response.statusCode, text);
      }

      final Object? decoded;
      try {
        decoded = jsonDecode(text);
      } on FormatException catch (e) {
        throw ApiDecodeError(
          '响应不是合法 JSON（HTTP ${response.statusCode}，'
          'Content-Type=${response.headers.contentType}）',
          cause: e,
        );
      }
      if (decoded is! Map) {
        throw ApiDecodeError('响应顶层不是 JSON 对象（${decoded.runtimeType}）');
      }
      final json = decoded.cast<String, dynamic>();

      // 后端约定：失败时一定带 ok=false（HTTP 层通常已是 4xx/5xx，这里兜一层）
      if (json['ok'] == false && response.statusCode >= 400) {
        throw _asHttpError(response.statusCode, text);
      }
      _everConnected = true;          // 这个实例确实和后端通过话（D5/D6 判据）
      return json;
    } on ApiException {
      rethrow;
    } on TimeoutException catch (e) {
      // 端点完全没在时限内应答：同样是"连不上"的一种表现（Windows 上对
      // 无监听的回环端口，拒绝有时表现为**静默不响应**）。细分码照挂，
      // 但 `kind` 保持 `timeout` —— 界面"后端可能在忙"的语义不变。
      final stage = _stageForConnectionFailure(endpoint);
      throw ApiTimeoutError(
        '请求超时（${timeout.inSeconds} 秒）：$method ${uri.path}',
        timeout: timeout,
        cause: e,
        stage: stage,
        endpoint: endpoint?.baseUrl,
      );
    } on SocketException catch (e) {
      // 后端没起 / 端口已换 / 连接被拒 —— 都是"后端不可用"。
      // 细分：发现文件是**本次会话之前**留下的残留 → D5；否则 D6。
      final stage = _stageForConnectionFailure(endpoint);
      final where = endpoint?.baseUrl ?? '${uri.host}:${uri.port}';
      invalidateEndpoint(); // 下次重新发现（端口是内核分配的，重启会变）
      throw ApiConnectionError(
        '连不上本地后端（$where）—— 后端可能没有运行'
        '${stage == DiscoveryStage.staleDiscovery ? '（发现文件是上次运行留下的，未被更新）' : ''}',
        cause: e,
        stage: stage,
        endpoint: where,
      );
    } on HttpException catch (e) {
      final stage = _stageForConnectionFailure(endpoint);
      final where = endpoint?.baseUrl ?? '${uri.host}:${uri.port}';
      invalidateEndpoint();
      throw ApiConnectionError('本地后端连接异常：${e.message}',
          cause: e, stage: stage, endpoint: where);
    } on HandshakeException catch (e) {
      throw ApiConnectionError('与本地后端握手失败', cause: e,
          stage: DiscoveryStage.endpointUnreachable, endpoint: endpoint?.baseUrl);
    } finally {
      // 兜底：异常路径上 `done` 可能带错误完成（真正的错误已在上面分类过），
      // 这里静默收掉，避免"未处理的异步错误"。
      try {
        await request?.done;
      } catch (_) {
        // 忽略：上面已经抛过对应的 ApiException
      }
    }
  }

  /// 把后端的标准错误体 `{ok:false, code, message}` 变成 [ApiHttpError]。
  ApiHttpError _asHttpError(int status, String text) {
    String? code;
    String? message;
    try {
      final decoded = jsonDecode(text);
      if (decoded is Map) {
        code = decoded['code']?.toString();
        message = decoded['message']?.toString();
      }
    } on FormatException {
      // 例如未注册方法落到框架默认分支返回的 501 HTML —— 不是本项目的 JSON 错误体
    }
    return ApiHttpError(
      message == null || message.isEmpty
          ? '后端返回 HTTP $status'
          : message,
      statusCode: status,
      code: code,
    );
  }

  /// 释放底层连接（退出时调用，避免句柄泄漏）。
  ///
  /// 之后任何请求都会立刻拿到 [ApiConnectionError]（已分类），
  /// 见 [_request] 开头的守卫。
  void close() {
    _closed = true;
    _http.close(force: true);
  }

  bool _closed = false;
}
