/// 从安全存储读回的登录凭据（**只在内存中流转**）。
class StoredCredential {
  final String account;
  final String password;

  const StoredCredential({required this.account, required this.password});
}

/// 凭据安全存储抽象（core）。
///
/// **安全契约（实现必须遵守）**：
/// - 机密**只**进系统安全存储（Windows 凭据管理器），**绝不**写入
///   `settings.json` 或任何明文文件；
/// - **绝不**把 password / token / cookie / authorization header 写入日志或异常信息；
/// - 任何失败（非 Windows / API 不可用 / 读取失败）→ 返回 `null` 或空操作，
///   **不抛出**，让应用退化为「不记住密码」而不是崩溃或明文保存。
abstract class CredentialStore {
  /// 应用登录凭据的固定 target 名。
  ///
  /// 统一定义在 core：实现（Windows 凭据管理器）与调用方（启动装配 / AppController）
  /// 共用同一把钥匙，避免两边各写一份导致读不到。
  static const String loginTarget = 'CampusLink/login';

  /// 读取 [target] 对应的凭据；不存在或失败返回 null。
  Future<StoredCredential?> read(String target);

  /// 保存 / 覆盖 [target] 的凭据。
  ///
  /// 返回 `true` = **确实写进去了**（调用方随后可以放心去认证：后端会读到这里）；
  /// `false` = 没写成功（非 Windows / API 不可用 / `CredWrite` 失败）。
  /// **不抛异常**（见类注释的安全契约），但**必须如实回报结果** —— 认证前写凭据
  /// 失败的 UI 行为是"就此停下、不发起认证"（2026-10-05 硬化）。
  Future<bool> save(
    String target, {
    required String account,
    required String password,
  });

  /// 删除 [target] 的凭据；失败静默降级。
  Future<void> delete(String target);
}
