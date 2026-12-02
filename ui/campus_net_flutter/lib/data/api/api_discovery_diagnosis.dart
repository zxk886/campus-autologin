/// 后端发现的**故障细分**（D1..D8）—— 纯逻辑、零 IO、零依赖。
///
/// ## 为什么需要它（本轮修复的核心动机）
///
/// 本仓 UI 以前把所有发现问题都压成一句话：
///
/// ```text
/// Backend unavailable
/// 找不到后端地址……
/// ```
///
/// 但这几种情况的**处理方式完全不同**，用户看到的却是同一句话：
///
/// | 码 | 情况 | 该做什么 |
/// |---|---|---|
/// | D1 | 连后端根目录都没找到 | 装错了 / 路径不对 |
/// | D2 | 有根目录但没有 `data/api.json` | 后端没在跑 |
/// | D3 | 文件在但读不出来 | 权限 / 独占占用 |
/// | D4 | 文件在但内容不合法 | 版本不匹配 / 半截文件 |
/// | D5 | 文件指向的实例**早已不在** | 陈旧残留，等新实例写 |
/// | D6 | 端口连不上 | 后端刚死 / 换端口中 |
/// | D7 | 后端进程在启动，API 还没 ready | **等一下就好**，别报永久失败 |
/// | D8 | 发现 + 握手都成功 | 正常 |
///
/// ## 判定原则
///
/// - **只用本机安全、低成本的检查**：文件存在性 / 可读性 / mtime / 家目录里有没有
///   `src/autologin.py`。**不做** PID 存活探测（那要更高权限的 Windows API，
///   得不偿失）。
/// - D1/D2/D7 的区别靠"候选根目录**长什么样**"：
///   一个像后端安装目录的 root（有 `src/autologin.py` 或 `data/`）里**没有**
///   `data/api.json`，最可能是"正在启动"（D7）；一个都不像 → D1；像但没有
///   `data/` → D2。
library;

/// 发现阶段（细分码）。
enum DiscoveryStage {
  rootNotFound('D1', 'ROOT_NOT_FOUND', '没有找到合法的后端根目录'),
  discoveryFileMissing('D2', 'API_JSON_NOT_FOUND', '找到根目录，但没有 data/api.json'),
  discoveryFileReadFailed('D3', 'API_JSON_READ_FAILED', 'data/api.json 存在但读不出来'),
  discoveryFileInvalid('D4', 'API_JSON_INVALID', 'data/api.json 内容不合法'),
  staleDiscovery('D5', 'STALE_DISCOVERY', '发现文件指向的后端实例已不在（文件未被更新）'),
  endpointUnreachable('D6', 'ENDPOINT_UNREACHABLE', 'api.json 合法，但该端口连不上'),

  /// ⚠ 措辞边界：本仓**不做**进程存活探测（那要更高权限的 Windows API，
  /// 且 pid 会被复用，判活本就不可靠）。所以这里能确证的只有"**后端安装目录
  /// 在、但 api.json 还没发布**"，无法区分"正在启动"与"装了但从没起来"。
  /// 文案必须把两种可能都说出来，否则会把"后端根本没跑"误报成"再等等就好"。
  backendStarting('D7', 'BACKEND_STARTING',
      '找到了后端安装目录，但 api.json 尚未发布（可能正在启动，也可能没在运行）'),
  apiReady('D8', 'API_READY', '发现成功并通过 GET /api/ 握手');

  const DiscoveryStage(this.code, this.symbol, this.description);

  /// `D1`..`D8`（任务书的编号）。
  final String code;

  /// 稳定的英文符号（进日志 / 供排障脚本 grep，不随文案变）。
  final String symbol;

  /// 一句中文说明。
  final String description;

  /// 进横幅/日志的标记，如 `[D7 BACKEND_STARTING]`。
  String get tag => '[$code $symbol]';

  bool get isReady => this == DiscoveryStage.apiReady;

  /// 是否"值得很快再试一次"（后端在启动 / 刚换端口）。
  bool get isTransient =>
      this == DiscoveryStage.backendStarting ||
      this == DiscoveryStage.discoveryFileMissing ||
      this == DiscoveryStage.endpointUnreachable;
}

/// 一个候选根目录的**只读**探查结果。
class DiscoveryCandidate {
  const DiscoveryCandidate({
    required this.root,
    required this.apiJsonPath,
    required this.exists,
    required this.looksLikeBackend,
    this.readOk = false,
    this.parseOk = false,
    this.pid,
    this.port,
    this.detail = '',
  });

  final String root;
  final String apiJsonPath;
  final bool exists;

  /// 这个 root 是否"像"一个后端安装目录（有 `src/autologin.py` 或 `data/`）。
  final bool looksLikeBackend;
  final bool readOk;
  final bool parseOk;
  final int? pid;
  final int? port;
  final String detail;

  /// 一行可读描述（排障用）。
  String describe() {
    final parts = <String>[
      root,
      'api.json=${exists ? (readOk ? (parseOk ? 'ok' : '损坏') : '读失败') : '缺失'}',
      if (port != null && port! > 0) 'port=$port',
      if (pid != null && pid! > 0) 'pid=$pid',
      if (detail.isNotEmpty) detail,
    ];
    return parts.join(' · ');
  }

  Map<String, Object?> toJson() => <String, Object?>{
        'root': root,
        'api_json': apiJsonPath,
        'exists': exists,
        'looks_like_backend': looksLikeBackend,
        'read_ok': readOk,
        'parse_ok': parseOk,
        'pid': pid,
        'port': port,
        'detail': detail,
      };
}

/// 发现诊断结论。
///
/// ⚠ 与 [ApiEndpointLocator] 的分工：定位器负责"找到地址"，
/// 本结构负责"**解释为什么没找到 / 卡在哪一步**"。UI 把 [describe] 直接
/// 进日志或横幅，就能回答"到底哪一类"，而不是笼统一句 Backend unavailable。
class DiscoveryDiagnosis {
  const DiscoveryDiagnosis({
    required this.stage,
    required this.candidates,
    this.endpoint,
    this.pid,
    this.port,
    this.httpResult = '',
    this.detail = '',
  });

  final DiscoveryStage stage;
  final List<DiscoveryCandidate> candidates;

  /// 成功时的 `http://127.0.0.1:port/api/`。
  final String? endpoint;
  final int? pid;
  final int? port;

  /// 握手结果（`200` / `连接被拒` / `超时` / `非本后端`）。
  final String httpResult;
  final String detail;

  /// 一行可诊断文案。
  String describe() {
    final buf = StringBuffer('${stage.tag} ${stage.description}');
    if (endpoint != null) buf.write('；endpoint=$endpoint');
    if (port != null && port! > 0) buf.write('；port=$port');
    if (pid != null && pid! > 0) buf.write('；pid=$pid');
    if (httpResult.isNotEmpty) buf.write('；GET /api/=$httpResult');
    if (detail.isNotEmpty) buf.write('；$detail');
    if (candidates.isNotEmpty) {
      buf.write('；候选=[${candidates.map((c) => c.describe()).join(' | ')}]');
    }
    return buf.toString();
  }

  Map<String, Object?> toJson() => <String, Object?>{
        'stage': stage.name,
        'code': stage.code,
        'symbol': stage.symbol,
        'endpoint': endpoint,
        'pid': pid,
        'port': port,
        'http_result': httpResult,
        'detail': detail,
        'candidates': candidates.map((c) => c.toJson()).toList(),
      };
}
