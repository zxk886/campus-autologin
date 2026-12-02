/// 可从后端刷新日志的来源（**Phase 1 新增**的窄接口）。
///
/// `LogService` 是同步接口（`entries` getter），无法表达"异步拉一次"；
/// 而这个动作必须由控制器在启动/定时/手动刷新时触发。
/// 因此单独定义它，由 `RealLogService` 实现；
/// `LogService` 接口本身**一字未改**（Mock 不需要实现它）。
library;

abstract class BackendLogSource {
  /// 拉取一次后端日志（覆盖式，条数上限由实现决定）。
  ///
  /// 实现约定：失败时**保留上一次的内容**并把原因写进实现自己的 `lastError`，
  /// 不用空列表掩盖"这次没取到"。
  Future<void> refresh({int lines = 800});

  /// 后端是否**不支持**清空日志（true = 界面只能清"视图"，文件不会被删）。
  ///
  /// 界面据此在清空前后**如实说明**，不假装"删掉了后端日志" ——
  /// 后端没有清空端点，删 `data/autologin.log` 属于后端的破坏性动作。
  bool get backendClearUnsupported;
}
