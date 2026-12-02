/// 后端失败的**统一词汇**（UI 只看这四类）。
///
/// 为什么放在 `core`：`presentation` 不应该 import `data/api/*`；
/// 数据层把 `ApiException` 的子类映射成这里的 `kind`，
/// 界面据此决定文案与重连行为（`backendUnavailable` 才需要重连，
/// `invalidResponse` 属于契约问题，重连没有意义）。
library;

/// UI 可见的四类失败。
enum BackendFailureKind {
  /// 后端未启动 / 地址发现失败 / 连接被拒 —— 需要显示 `Backend Unavailable`
  /// 并进入有限重连。
  backendUnavailable,

  /// 请求超时（后端可能在忙：深探测或认证阻塞）。
  timeout,

  /// 后端返回 4xx/5xx（标准错误体 `{ok:false, code, message}`）。
  serverError,

  /// 响应结构不符（解析失败 / 契约漂移）—— 重连解决不了。
  invalidResponse,
}

/// 任何"可以展示给用户的失败"。
abstract class BackendFailure implements Exception {
  /// 分类（UI 据此决定文案与是否重连）。
  BackendFailureKind get kind;

  /// 可直接显示的中文说明（**不含堆栈**）。
  String get userMessage;
}
