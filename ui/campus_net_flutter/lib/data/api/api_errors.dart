/// 本地后端 API 的错误分类（Phase 1 真实接入）。
///
/// 设计原则（与 `evidence/api-contract-2026-10-05/` 的契约一致）：
/// - **区分「后端没起」与「后端答了但答错了」**：前者要显示 `Backend Unavailable`
///   并进入有限重连；后者是明确故障，不该被当成"离线"混过去；
/// - **不吞结构错误**：字段缺失 / 类型不符一律抛 [ApiContractError]，
///   绝不用默认值把"契约变了"这件事掩盖掉（那等于假绿）；
/// - 面向 UI 的统一词汇在 `core/services/backend_failure.dart`
///   （[BackendFailureKind] / [BackendFailure]），本文件只负责把
///   HTTP / Socket / 解析层面的异常映射过去。
library;

import '../../core/services/backend_failure.dart';
import 'api_discovery_diagnosis.dart';

/// 所有 API 异常的基类。
sealed class ApiException implements BackendFailure {
  const ApiException(this.message, {this.statusCode, this.code, this.cause});

  /// 可直接显示给用户的中文说明（不含堆栈）。
  final String message;

  /// HTTP 状态码（连接/解析失败时为 null）。
  final int? statusCode;

  /// 后端错误体里的 `code`（如 `bad-request` / `internal`）。
  final String? code;

  /// 底层原因（仅用于日志/debug，不显示给用户）。
  final Object? cause;

  @override
  String get userMessage => message;

  @override
  BackendFailureKind get kind;

  @override
  String toString() =>
      '$runtimeType(status=$statusCode, code=$code): $message'
      '${cause == null ? '' : ' <- $cause'}';
}

/// 地址发现失败：拿不到 `data/api.json`，或文件内容不合法。
///
/// 语义上等价于「后端没在跑」，因此 [kind] 归到 `backendUnavailable`。
///
/// 2026-10-06 discovery 加固：[stage] 把这**一类**失败细分到 D1..D7
/// （见 [DiscoveryStage]）。以前所有情况都显示同一句"找不到后端地址"，
/// 用户无法区分"没装 / 路径不对 / 权限 / 正在启动"。
class ApiDiscoveryError extends ApiException {
  const ApiDiscoveryError(
    super.message, {
    super.cause,
    this.stage,
    this.candidates = const <DiscoveryCandidate>[],
    this.pid,
    this.port,
  });

  /// D1/D2/D3/D4/D5/D7；构造点未分类时为 null（不猜）。
  final DiscoveryStage? stage;

  /// 本次探查过的候选根目录（每次尝试都必须可回溯，不许只说"试过两个路径"）。
  final List<DiscoveryCandidate> candidates;

  /// 发现文件里记录的 pid / port（有的话）。
  final int? pid;
  final int? port;

  @override
  BackendFailureKind get kind => BackendFailureKind.backendUnavailable;

  /// 带上细分码 —— `Backend unavailable — [D2 API_JSON_NOT_FOUND] …`。
  @override
  String get userMessage => stage == null ? message : '${stage!.tag} $message';

  /// 结构化诊断（进日志用）。
  DiscoveryDiagnosis get diagnosis => DiscoveryDiagnosis(
        stage: stage ?? DiscoveryStage.discoveryFileMissing,
        candidates: candidates,
        pid: pid,
        port: port,
        detail: message,
      );
}

/// 连接失败：后端没起、端口已换、连接被拒。
class ApiConnectionError extends ApiException {
  const ApiConnectionError(super.message, {super.cause, this.stage, this.endpoint});

  /// D6（端点连不上）或 D5（发现文件陈旧、指向的实例已不在）。
  final DiscoveryStage? stage;

  /// 失败时用的 endpoint（`http://127.0.0.1:port/api/`），排障要它。
  final String? endpoint;

  @override
  BackendFailureKind get kind => BackendFailureKind.backendUnavailable;

  @override
  String get userMessage => stage == null ? message : '${stage!.tag} $message';
}

/// 请求超时。
///
/// 2026-10-06 discovery 加固：**超时也带细分码**。实测（隔离复现）Windows 上
/// 对一个"没有在听"的回环端口发起连接，有时不返回 RST 而是**一直不响应**
/// ⇒ 表现为超时。若只把 [stage] 挂在 [ApiConnectionError] 上，"端口连不上"
/// 这类问题就会漏掉一半。`kind` 仍是 `timeout`（界面语义不变：后端可能在忙），
/// 只是文案里多了 D5/D6 供排障。
class ApiTimeoutError extends ApiException {
  const ApiTimeoutError(
    super.message, {
    required this.timeout,
    super.cause,
    this.stage,
    this.endpoint,
  });

  final Duration timeout;
  final DiscoveryStage? stage;
  final String? endpoint;

  @override
  BackendFailureKind get kind => BackendFailureKind.timeout;

  @override
  String get userMessage => stage == null ? message : '${stage!.tag} $message';
}

/// 后端返回 4xx/5xx（错误体形如 `{ok:false, code, message}`）。
class ApiHttpError extends ApiException {
  const ApiHttpError(
    super.message, {
    required int super.statusCode,
    super.code,
    super.cause,
  });

  @override
  BackendFailureKind get kind => BackendFailureKind.serverError;
}

/// 响应体不是合法 JSON。
class ApiDecodeError extends ApiException {
  const ApiDecodeError(super.message, {super.cause});

  @override
  BackendFailureKind get kind => BackendFailureKind.invalidResponse;
}

/// 字段缺失 / 类型不符 / 嵌套层级与契约不一致。
///
/// ⚠ 这一条**不允许**用默认值兜底：契约漂移必须被看见
/// （见 `evidence/api-contract-2026-10-05/drift-audit.md`）。
class ApiContractError extends ApiException {
  const ApiContractError(super.message, {this.path});

  /// 出问题的字段路径，如 `network.online`。
  final String? path;

  @override
  BackendFailureKind get kind => BackendFailureKind.invalidResponse;

  @override
  String toString() => 'ApiContractError($path): $message';
}
