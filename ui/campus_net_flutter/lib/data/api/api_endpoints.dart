/// 后端本地 API 的**地址发现**。
///
/// 顺序（与 `docs/RELEASE-BASELINE` / 契约一致，**不读日志猜端口**）：
/// 1. 环境变量 `CAMPUS_LINK_API_URL`（完整 URL，如 `http://127.0.0.1:14420/api/`）；
/// 2. 环境变量 `CAMPUS_AUTOLOGIN_ROOT` 指向后端的根目录 → 读它的 `data/api.json`；
/// 3. **同目录部署兜底**：应用目录下与上一级的 `data/api.json`
///    （后端与 UI 装在一起时的常见布局）。
///
/// 校验（缺一不可，失败即抛 [ApiDiscoveryError]）：
/// - `address` 必须是**回环**（`127.0.0.1` / `localhost` / `::1`）——
///   后端只绑回环，UI 也不该被指向别处；
/// - `port` 必须是合法端口；
/// - `prefix` 必须匹配 `/api/`。
///
/// ⚠ 端口一律**动态发现**，绝不硬编码（采样时看到的 14420 只是那一次的临时端口）。
library;

import 'dart:convert';
import 'dart:io';

import 'api_discovery_diagnosis.dart';
import 'api_errors.dart';

/// 一个可用的后端地址。
class ApiEndpoint {
  const ApiEndpoint({
    required this.address,
    required this.port,
    required this.prefix,
    this.pid,
    this.source = '',
  });

  final String address;
  final int port;

  /// 规范化后的前缀，恒为 `/api/`。
  final String prefix;

  /// 后端进程号（`data/api.json` 里记录；环境变量方式下为 null）。
  final int? pid;

  /// 这个地址是从哪来的（环境变量 / api.json 路径），用于排障。
  final String source;

  /// `http://127.0.0.1:PORT/api/`
  String get baseUrl => 'http://$address:$port$prefix';

  /// 拼一个请求 URI；[path] 用 `/api/logs` 这类**完整路径**（含 `/api` 前缀）。
  Uri uri(String path, [Map<String, String>? query]) {
    final normalized = path.startsWith('/') ? path : '/$path';
    return Uri.parse('http://$address:$port$normalized')
        .replace(queryParameters: (query == null || query.isEmpty) ? null : query);
  }

  @override
  String toString() => 'ApiEndpoint($baseUrl${pid == null ? '' : ', pid=$pid'})';
}

/// 生产默认的**后端根候选**：可执行文件所在目录 + 它的上一级。
///
/// 发布形态下 UI 是**绿色目录**（`campus_net.exe` + dll + `data/`），后端在
/// 另一个目录，而且没有人会替最终用户设环境变量 —— 没有这份候选，
/// [ApiEndpointLocator] 就只剩环境变量一条路。
///
/// ⚠ 历史缺陷（2026-10-05 发布审计发现）：生产一直是 `ApiClient()` **无参**构造，
/// 于是 `appDirectory`/`extraRoots` 恒为 null，"同目录 / 上一级兜底"**从未生效** ——
/// 交付出去的 exe 必须靠 `CAMPUS_AUTOLOGIN_ROOT` 才能发现后端（与代码注释声明相反）。
/// 这份候选与 `RealCredentialPurgeService` 的根候选**同源**，两处不再各写一套。
List<Directory> defaultBackendRootCandidates() {
  final exeDir = File(Platform.resolvedExecutable).parent;
  return <Directory>[exeDir, exeDir.parent];
}

/// 地址发现器。
class ApiEndpointLocator {
  const ApiEndpointLocator();

  static const String envApiUrl = 'CAMPUS_LINK_API_URL';
  static const String envRoot = 'CAMPUS_AUTOLOGIN_ROOT';
  static const String discoveryFileName = 'api.json';

  static const Set<String> _loopbackHosts = {
    '127.0.0.1',
    'localhost',
    '::1',
    '[::1]',
  };

  /// 发现可用地址；全都不行 → 抛 [ApiDiscoveryError]（带 D1..D7 细分码）。
  ///
  /// 候选顺序：`CAMPUS_LINK_API_URL` → `CAMPUS_AUTOLOGIN_ROOT` →
  /// [appDirectory] 及其上一级 → [extraRoots]（生产用
  /// [defaultBackendRootCandidates]，即 exe 所在目录及其上一级）。
  /// [environment] 仅为测试可注入；不给就用进程环境变量。
  ///
  /// 2026-10-06 discovery 加固：
  /// - **逐个候选都要留痕**（[DiscoveryCandidate]）：以前只把 `tried` 路径拼进
  ///   错误文案，无法回答"到底卡在哪一步"；
  /// - **一个候选坏了不再立刻终止**：继续看后面的候选（同目录坏了、上一级是好的
  ///   这种情况要能救回来）；
  /// - 全部失败时给出 D1/D2/D7 的细分（靠候选目录"像不像后端安装目录"判定）。
  Future<ApiEndpoint> locate({
    Directory? appDirectory,
    Map<String, String>? environment,
    List<Directory>? extraRoots,
  }) async {
    final env = environment ?? Platform.environment;

    // ---- 1. 完整 URL ----
    final url = (env[envApiUrl] ?? '').trim();
    if (url.isNotEmpty) {
      return _fromUrl(url, source: 'env:$envApiUrl');
    }

    // ---- 2/3. 找 data/api.json ----
    final roots = <Directory>[];
    final rootEnv = (env[envRoot] ?? '').trim();
    if (rootEnv.isNotEmpty) {
      roots.add(Directory(rootEnv));
    }
    if (appDirectory != null) {
      roots.add(appDirectory);
      roots.add(appDirectory.parent);
    }
    if (extraRoots != null) roots.addAll(extraRoots);

    final tried = <String>[];
    final candidates = <DiscoveryCandidate>[];
    ApiDiscoveryError? lastError;

    for (final root in roots) {
      final sep = Platform.pathSeparator;
      final dataDir = Directory('${root.path}${sep}data');
      final file = File('${dataDir.path}$sep$discoveryFileName');
      final rootExists = root.existsSync();
      // "像不像一个后端安装目录"：决定"没有 api.json"是 D2（后端没跑）
      // 还是 D7（后端在启动）。只用文件存在性判断，零成本、零权限。
      final looksLikeBackend = rootExists &&
          (File('${root.path}${sep}src${sep}autologin.py').existsSync() ||
              dataDir.existsSync());
      tried.add(file.path);

      final fileExists = await file.exists();
      if (!fileExists) {
        candidates.add(DiscoveryCandidate(
          root: root.path,
          apiJsonPath: file.path,
          exists: false,
          looksLikeBackend: looksLikeBackend,
        ));
        continue;
      }
      try {
        // 用带重试的异步版：吸收 Windows 上 `os.replace` 与读并发的瞬时共享冲突
        final ep = await parseDiscoveryFileAsync(file);
        candidates.add(DiscoveryCandidate(
          root: root.path,
          apiJsonPath: file.path,
          exists: true,
          looksLikeBackend: looksLikeBackend,
          readOk: true,
          parseOk: true,
          pid: ep.pid,
          port: ep.port,
        ));
        return ep;                       // DISCOVERED（握手由 ApiClient 负责）
      } on ApiDiscoveryError catch (e) {
        // 这个候选坏了 → 留痕并继续试下一个（原实现直接抛，会漏掉后面好的候选）
        lastError = e;
        candidates.add(DiscoveryCandidate(
          root: root.path,
          apiJsonPath: file.path,
          exists: true,
          looksLikeBackend: looksLikeBackend,
          readOk: e.stage == DiscoveryStage.discoveryFileInvalid,
          parseOk: false,
          detail: e.message,
        ));
      }
    }

    if (lastError != null) {
      // 有文件但读不了/不合法：保住更精确的 D3/D4
      throw ApiDiscoveryError(
        lastError.message,
        cause: lastError.cause,
        stage: lastError.stage,
        candidates: candidates,
        pid: lastError.pid,
        port: lastError.port,
      );
    }

    final anyRootExists = roots.any((r) => r.existsSync());
    final anyLooksLike = candidates.any((c) => c.looksLikeBackend);
    final stage = (roots.isEmpty || !anyRootExists)
        ? DiscoveryStage.rootNotFound
        : (anyLooksLike
            ? DiscoveryStage.backendStarting
            : DiscoveryStage.discoveryFileMissing);
    throw ApiDiscoveryError(
      '找不到后端地址：设置了 $envApiUrl / $envRoot 也没命中，'
      '且在应用目录与上一级都没找到 data/$discoveryFileName'
      '（尝试过：${tried.isEmpty ? '无候选目录' : tried.join('、')}）',
      stage: stage,
      candidates: candidates,
    );
  }

  /// 解析一个 `data/api.json`（字段：pid / port / started_at / address / prefix /
  /// auto_picked）。
  ///
  /// ⚠ **同步版，不做重试**。后端是原子发布的，但 Windows 的
  /// `MoveFileEx(REPLACE_EXISTING)` 在替换期间会让读方拿到 `ERROR_ACCESS_DENIED`；
  /// 生产路径请用 [parseDiscoveryFileAsync]（带瞬时共享冲突重试）。
  static ApiEndpoint parseDiscoveryFile(File file) =>
      _parseRaw(_readSync(file), file.path);

  /// 解析 `data/api.json`，**对 Windows 的瞬时共享冲突做有界重试**。
  ///
  /// ## 为什么必须有这个重试（2026-10-06 隔离实测的直接结论）
  ///
  /// 后端用 `<tmp> + os.replace` 原子发布发现文件；`tests/discovery` 的 T2
  /// 场景在 842 次"读 × 写并发"里实测撞到 **3 次 `PermissionError(13)`**：
  /// 替换进行的瞬间，读方 open 会被系统拒绝。调用点过去**一次重试都没有**，
  /// 于是：
  ///
  /// ```text
  /// 亚毫秒级的读写撞车 → FileSystemException → ApiDiscoveryError(D3)
  ///   → kind=backendUnavailable → 界面 "Backend unavailable"
  ///   → 进入 15 秒退避（失败再 30 / 60）
  /// ```
  ///
  /// 这就是"**有时候经常找不到 Backend**"的真身：窗口极短、概率不高、
  /// 症状却像后端没装。重试是安全的 —— 写方原子，重试只会读到**完整的旧文件
  /// 或完整的新文件**，永远不会读到半截。
  static Future<ApiEndpoint> parseDiscoveryFileAsync(File file) async =>
      _parseRaw(await _readWithRetry(file), file.path);

  /// 同步读（无重试）—— 仅供 [parseDiscoveryFile]。
  static String _readSync(File file) {
    try {
      return file.readAsStringSync();
    } on FileSystemException catch (e) {
      throw ApiDiscoveryError('读不到 ${file.path}', cause: e,
          stage: DiscoveryStage.discoveryFileReadFailed);
    }
  }

  /// 带重试的异步读。总退避 ≈ 300 ms（0/15/35/70/120 + 每次读耗时），
  /// 远小于界面已有的 15 秒退避 —— 它只是把"亚毫秒撞车"吸收掉，不是改重连策略。
  static Future<String> _readWithRetry(File file) async {
    const delaysMs = <int>[0, 15, 35, 70, 120];
    FileSystemException? last;
    for (final ms in delaysMs) {
      if (ms > 0) await Future<void>.delayed(Duration(milliseconds: ms));
      try {
        return await file.readAsString();
      } on FileSystemException catch (e) {
        last = e;                       // 被占用 / 正在被替换 → 退避后再读
      }
    }
    throw ApiDiscoveryError(
      '读不到 ${file.path}（已重试 ${delaysMs.length} 次，均被拒绝/占用）',
      cause: last,
      stage: DiscoveryStage.discoveryFileReadFailed,
    );
  }

  /// 纯解析（不含 IO），同步版与异步版共用，保证两条路径判定完全一致。
  static ApiEndpoint _parseRaw(String raw, String path) {
    final Object? decoded;
    try {
      decoded = jsonDecode(raw);
    } on FormatException catch (e) {
      throw ApiDiscoveryError('$path 不是合法 JSON', cause: e,
          stage: DiscoveryStage.discoveryFileInvalid);
    }
    if (decoded is! Map) {
      throw ApiDiscoveryError('$path 的顶层不是 JSON 对象',
          stage: DiscoveryStage.discoveryFileInvalid);
    }
    final json = decoded.cast<String, dynamic>();

    final address = (json['address'] as Object?)?.toString().trim() ?? '';
    if (!isLoopbackHost(address)) {
      throw ApiDiscoveryError(
        '$path 里的 address 不是回环地址（$address）—— '
        '本后端只允许 127.0.0.1',
        stage: DiscoveryStage.discoveryFileInvalid,
      );
    }

    final pidRaw = json['pid'];
    final pid = pidRaw is num ? pidRaw.toInt() : int.tryParse('$pidRaw');

    final portRaw = json['port'];
    final port = portRaw is num ? portRaw.toInt() : int.tryParse('$portRaw') ?? 0;
    if (port < 1 || port > 65535) {
      throw ApiDiscoveryError('$path 里的 port 不合法（$portRaw）',
          stage: DiscoveryStage.discoveryFileInvalid, pid: pid);
    }

    final prefix = _normalizePrefix('${json['prefix'] ?? ''}');

    return ApiEndpoint(
      address: address,
      port: port,
      prefix: prefix,
      pid: pid,
      source: path,
    );
  }

  /// `CAMPUS_LINK_API_URL` 形式：完整 URL。
  static ApiEndpoint _fromUrl(String url, {required String source}) {
    final Uri uri;
    try {
      uri = Uri.parse(url);
    } on FormatException catch (e) {
      throw ApiDiscoveryError('$source 不是合法 URL（$url）', cause: e);
    }
    if (!isLoopbackHost(uri.host)) {
      throw ApiDiscoveryError(
        '$source 必须指向回环地址（当前 host=${uri.host}）—— 后端只绑 127.0.0.1',
      );
    }
    if (!uri.hasPort) {
      throw ApiDiscoveryError('$source 缺少端口（$url）');
    }
    return ApiEndpoint(
      address: uri.host,
      port: uri.port,
      prefix: _normalizePrefix(uri.path),
      source: source,
    );
  }

  /// 回环判定（与后端 `is_loopback_peer` 同一集合）。
  static bool isLoopbackHost(String host) {
    final h = host.trim().toLowerCase();
    if (h.isEmpty) return false;
    if (_loopbackHosts.contains(h)) return true;
    // 形如 127.x.x.x 的整段回环（后端绑定的是 127.0.0.1，这里放宽读取端）
    return RegExp(r'^127\.\d{1,3}\.\d{1,3}\.\d{1,3}$').hasMatch(h);
  }

  /// 前缀规范化：只接受（并归一为）`/api/`。
  static String _normalizePrefix(String raw) {
    var p = raw.trim();
    if (p.isEmpty) return '/api/';
    if (!p.startsWith('/')) p = '/$p';
    if (!p.endsWith('/')) p = '$p/';
    if (p != '/api/') {
      throw ApiDiscoveryError('prefix 必须是 /api/（当前是 $raw）',
          stage: DiscoveryStage.discoveryFileInvalid);
    }
    return p;
  }
}
