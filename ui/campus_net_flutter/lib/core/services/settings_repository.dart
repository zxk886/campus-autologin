import '../models/app_settings.dart';

/// 设置仓储抽象（core）——**唯一**的用户配置读写入口。
///
/// 契约（实现必须遵守）：
/// - [load] **永不抛异常**：文件不存在 / 目录缺失 / JSON 损坏 / 字段非法 / 读取失败
///   一律返回可用的 [AppSettings]（默认值或部分恢复）；
/// - [save] **永不抛异常**：写入失败静默降级（内存状态不受影响）；
/// - 只处理配置，不处理密码（密码走 `CredentialStore`）。
///
/// 实现位于 `data/services/`（如 `FileSettingsRepository`），
/// 由 `main.dart` 在启动时注入，`presentation` 不直接接触文件系统。
abstract class SettingsRepository {
  /// 连续型设置（滑杆 / 焦点拖拽）的**写入合并窗口**。
  ///
  /// 定义在 core 而不是 UI 层：它**不是动效时长**（`design/` 的 motion 令牌
  /// 只覆盖动画曲线与时长），而是持久化基础设施的写入节流窗口——
  /// 拖动期间内存立即生效，磁盘最多每 [saveDebounce] 合并写入一次。
  static const Duration saveDebounce = Duration(milliseconds: 400);

  /// 读取设置（失败 → 默认值）。
  Future<AppSettings> load();

  /// **同步**落盘（退出兜底路径）。
  ///
  /// 应用退出时事件循环随时可能停止，`await` 形式来不及完成；
  /// 因此退出前的最后一次写入必须**同步**完成。
  ///
  /// 契约：实现必须**不抛出**（保存失败只记录，不影响退出流程）；
  /// 同时鼓励实现为「同步原子写」——这样 `save()` 调用期间不存在
  /// 「写入中」窗口，退出时的 flush 不会与异步写产生竞态。
  void saveSync(AppSettings settings);

  /// 写入设置（原子写入优先；失败不抛出、不阻塞 UI）。
  Future<void> save(AppSettings settings);
}
