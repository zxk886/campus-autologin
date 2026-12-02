/// 凭据清除的窄接口（**全项目唯一的破坏性子进程调用**）。
///
/// ## 为什么不让 UI 自己删
///
/// 删除语义在全项目只有**一份**实现：后端 `database/purge.py::purge_credentials`。
/// 界面自己删（删 Windows 凭据条目、删 config 字段、删 SQLite 镜像）会造成两个
/// 已被实测证明的错误：
///
/// * 只删 `CampusLink/login` **不等于**没有凭据 —— config 里的 DPAPI 密文照样能
///   认证（user-scope 与 machine-scope 都算），于是"已清除"是假话；
/// * 一旦出现第二套实现，它迟早与后端分叉（少清一个来源、漏掉 `.bak`/SQLite 镜像）。
///
/// 所以界面只做两件事：**调用后端 CLI 的同一份 purge**，然后**重读后端真值**。
library;

/// 凭据清除的退出码（与后端 `ui/contract.py::ExitCode` / `domain/results.py`
/// 逐字一致：`RC_OK=0`、`RC_FAILED=3`、`RC_SKIPPED=4`）。
///
/// ⚠ 界面**不解析 stdout 文本**猜结果 —— 只认退出码；而且退出码 0 也**不足以**
/// 判定成功，最终判据是随后 `GET /api/config` 的 `credentials` 真值。
abstract final class CredentialPurgeExitCodes {
  /// `RC_OK`：后端自检通过（所有来源都清干净了）。
  static const int ok = 0;

  /// `RC_FAILED`：有来源没清掉（后端会逐项列出残留）。
  static const int failed = 3;

  /// `RC_SKIPPED`：没确认（`--yes` 缺失或 stdin 非终端）—— **一个文件都没动**。
  static const int skipped = 4;
}

/// 一次清除的执行结果。
class CredentialPurgeRun {
  const CredentialPurgeRun({
    required this.exitCode,
    required this.timedOut,
    this.executable = '',
    this.arguments = const <String>[],
    this.stdout = '',
    this.stderr = '',
  });

  /// 子进程退出码（`timedOut` 时为 `-1`）。
  final int exitCode;

  /// 是否**超时后被强杀**（后端可能被别的进程锁住）。
  final bool timedOut;

  /// 实际使用的解释器路径（诊断用；不含任何凭据）。
  final String executable;

  /// 实际 argv（诊断用；**永远不含凭据** —— 这条命令本来也不接受凭据参数）。
  final List<String> arguments;

  /// 子进程 stdout / stderr（诊断用）。⚠ 只用于**排查**，不用于判定成功与否。
  final String stdout;
  final String stderr;

  /// 进程正常结束且退出码 0。
  bool get ok => !timedOut && exitCode == CredentialPurgeExitCodes.ok;

  /// 后端"没确认 → 什么也没做"。
  bool get skipped => !timedOut && exitCode == CredentialPurgeExitCodes.skipped;

  /// 后端"有来源没清掉"。
  bool get failedWithLeftover =>
      !timedOut && exitCode == CredentialPurgeExitCodes.failed;
}

/// 清除凭据（后端可见的**全部**来源）。
abstract class CredentialPurgeService {
  /// 调用后端 CLI 的 `--purge-credentials`，返回退出码级结果。
  ///
  /// `keepEvents = true`（默认）：连接历史与凭据无关，界面不清它。
  ///
  /// 失败**不抛** `BackendFailure`（那是"连调用都发不出去"）；进程层面的
  /// 异常（找不到后端安装目录 / 解释器 / 启动失败）才抛 —— 见各实现。
  Future<CredentialPurgeRun> purge({bool keepEvents = true});
}

/// 清除结果的**用户可见语义**（由控制器依据"退出码 + 后端真值"判定）。
enum PurgeOutcomeKind {
  /// 后端确认：`configured / has_username / has_password` 全为 false。
  success,

  /// 命令跑完了、也退得干净，但后端**仍显示有凭据** —— 部分失败，不许说"已清除"。
  partiallyRemoved,

  /// 命令失败 / 超时 / 未确认（未执行）。
  failed,

  /// 连调用都发不出去（找不到后端安装目录或解释器）。
  unavailable,
}

/// 一次清除的最终结论（**含后端复核后的真实状态**）。
class PurgeOutcome {
  const PurgeOutcome({
    required this.kind,
    required this.message,
    this.exitCode,
  });

  final PurgeOutcomeKind kind;

  /// 可直接显示给用户的中文说明（不含堆栈、不含凭据）。
  final String message;

  /// 子进程退出码（`null` = 根本没跑起来）。
  final int? exitCode;

  bool get isSuccess => kind == PurgeOutcomeKind.success;
}
