/// 把界面刚输入的口令刷进**后端权威位置**的窄接口（GAP-1 收口）。
///
/// ## 为什么需要它
///
/// 后端自 Phase 3-B MI-2 起，凭据读序**固定**为：
///
///     config.json 的 password_dpapi（权威） → machine DPAPI → WinCred（兼容回退）
///
/// 而 `POST /api/login` 的请求体只有 `{"force": …}` —— **界面不传口令**，
/// 后端用的是**它自己的**凭据源。于是"认证前把新口令写进 Windows 凭据库"这一步，
/// 在 `config.json` 已有旧 `password_dpapi` 的机器上**不生效**：
/// 认证仍用旧口令，而界面显示"凭据已保存" —— 用户以为改成功了（GAP-1 / P1）。
///
/// ## 为什么是这个修法
///
/// * 读序是 Phase 3-B 的**安全设计**，不回退；
/// * 写侧也**不能**在界面里自己拼 `config.json` —— 那会绕开后端的原子写 /
///   `.bak` / DB 镜像 / 跨进程写锁（MI-3 / MI-4 刚把它们收口成 `save_conf`
///   与 `update_conf` 两条通道），等于制造第二套真源。
///
/// 所以界面只做一件事：调用后端**既有**的非交互命令
/// `--migrate-credential-authority` —— 它读"当前写入方"（正是界面刚写的
/// WinCred 条目），再经 `update_conf()` 写进 `config.json` 的 `password_dpapi`。
/// **不新增任何 API、不改任何认证读取逻辑。**
library;

/// `--migrate-credential-authority` 的退出码
/// （与后端 `domain/results.py` / `ui/contract.py::ExitCode` 逐字一致）。
abstract final class CredentialSyncExitCodes {
  /// `RC_OK`：已写入，或**已是目标状态**（幂等，未写盘）。
  static const int ok = 0;

  /// `RC_NO_CREDENTIAL`：没有可迁移的口令，或只有口令没有账号。
  static const int noCredential = 1;

  /// `RC_FAILED`：写盘失败（例如配置写锁被占用）。
  static const int failed = 3;
}

/// 把"当前写入方"的口令同步到后端权威位置（`config.json` 的 DPAPI 密文）。
abstract class CredentialAuthoritySync {
  /// 返回 `null` = 成功（含"已是目标状态"）；否则返回**可直接显示给用户**的
  /// 中文原因（不含堆栈、不含任何口令或密文）。
  ///
  /// 进程 / 定位层面的失败（找不到后端根与解释器、启动失败、超时）同样以
  /// "原因字符串"返回 —— 调用方据此**不发起认证**（与"写凭据库失败"同一策略：
  /// 宁可明确报错，也不让用户以为改成功了、实际仍用旧口令）。
  Future<String?> syncToAuthority();
}