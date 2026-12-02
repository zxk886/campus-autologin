/// `POST /api/login` 的**业务结果**（UI 视角）。
///
/// 为什么单独立一个模型：`ConnectionResult` 只有 `success/message/ip`，
/// 表达不了"跳过 / 未确认 / 需要接管"这三种既非成功也非普通失败的结果
/// —— 而这三种恰恰是校园网认证最常见的结局。这里按后端**唯一词表**
/// (`campus-autologin/src/domain/results.py`) 建模，UI 只做**显示映射**，
/// 不改变业务语义、不发明新词（`success` / `verified` / `authenticated`
/// 这类词**不允许**作为认证结果出现）。
///
/// ## 关键语义（抄自后端，别改）
/// - `rc == 0`（`RC_OK`"完成"）= 已在线 **或** 认证成功；
/// - `unconfirmed` 在后端**刻意**映射到 `RC_OK`：它不是失败，
///   只是"认证进行中网络被切换、无法确认"—— 所以既不能当成功，也不能当失败；
/// - `rc == 4`（`RC_SKIPPED`"本轮跳过（没有重复提交）"）覆盖
///   "非校园网 / 未知网络 / **已有认证在跑** / 退避中" 四种情况 ——
///   用户连点两下时第二次拿到的就是它（后端 `LOGIN_MUTEX` 保护），不是错误。
library;

/// 后端结果词 → UI 需要区分的结局种类。
enum LoginOutcomeKind {
  /// `online` / `login-ok`（rc=0）：已在线或认证成功。
  success,

  /// `unconfirmed`（rc=0）：认证中网络被切换，无法确认（**不算失败**）。
  unconfirmed,

  /// `skipped`（rc=4）：本轮跳过（非校园网 / 已有认证在跑 / 退避中）。
  skipped,

  /// `failed`（rc=3）：登录失败。
  failed,

  /// `takeover-need`（rc=3）：账号在别处在线，需要人工处理。
  takeoverNeeded,

  /// rc=1（`RC_NO_CREDENTIAL`）：没配账号密码 / 拿不到网络参数。
  noCredential,

  /// rc=2（`RC_OFFLINE`，`--check` 专用）或无法识别的组合。
  unknown,
}

/// 一次 `POST /api/login` 的结果。
class LoginOutcome {
  const LoginOutcome({
    required this.ok,
    required this.rc,
    required this.rcText,
    required this.force,
    required this.lastResult,
    required this.kind,
    this.watchRunning = false,
    this.watchText = '',
    this.watchPhase = '',
    this.lastLogin = '',
    this.credentialsConfigured = false,
    this.credentialsDetail = '',
  });

  /// 后端给的 `ok`（= `rc == 0`）。⚠ **不要**用它判"认证成功"，
  /// 判据是 [rc] / [lastResult]（见 [kind]）。
  final bool ok;

  /// 退出码（0..4，与 CLI 同一张表）。
  final int rc;

  /// 后端给的一句中文（`RC_TEXT[rc]`），可直接显示，**不要**自己再写表。
  final String rcText;

  /// 回显请求里的 `force`。
  final bool force;

  /// 结果词（`online` / `login-ok` / `unconfirmed` / `takeover-need` /
  /// `failed` / `skipped`），原样透传。空串 = 后端没给。
  final String lastResult;

  /// [lastResult] + [rc] 归一出的结局种类。
  final LoginOutcomeKind kind;

  final bool watchRunning;
  final String watchText;
  final String watchPhase;

  /// `status.last_login`（本次认证后的值）。
  final String lastLogin;

  final bool credentialsConfigured;
  final String credentialsDetail;

  /// 是否真正成功（已在线 / 认证成功）。
  bool get isSuccess => kind == LoginOutcomeKind.success;

  /// 可直接显示的一句结果说明。
  ///
  /// 只用后端给的 `rc_text`；缺失时给一句**中性**兜底（不带"成功/失败"判断）。
  String get userMessage =>
      rcText.trim().isEmpty ? '认证请求已返回（rc=$rc）' : rcText.trim();

  /// 结局是否表示"应当重新读一次状态"（成功/未确认/跳过都可能是"其实已在线"）。
  bool get shouldResyncStatus =>
      kind == LoginOutcomeKind.success ||
      kind == LoginOutcomeKind.unconfirmed ||
      kind == LoginOutcomeKind.skipped;

  /// 后端结果词 + 退出码 → 结局种类。
  ///
  /// 判据优先级：**结果词优先**（它比 rc 细：`unconfirmed` 与 `online` 都是 rc=0），
  /// 结果词缺失/未知时才回落到 rc（同一张表）。
  static LoginOutcomeKind classify({required int rc, required String lastResult}) {
    switch (lastResult.trim()) {
      case 'online':
      case 'login-ok':
        return LoginOutcomeKind.success;
      case 'unconfirmed':
        return LoginOutcomeKind.unconfirmed;
      case 'skipped':
        return LoginOutcomeKind.skipped;
      case 'takeover-need':
        return LoginOutcomeKind.takeoverNeeded;
      case 'failed':
        return LoginOutcomeKind.failed;
    }
    switch (rc) {
      case 0: // RC_OK：已完成（已在线 / 认证成功）
        return LoginOutcomeKind.success;
      case 1: // RC_NO_CREDENTIAL
        return LoginOutcomeKind.noCredential;
      case 3: // RC_FAILED
        return LoginOutcomeKind.failed;
      case 4: // RC_SKIPPED：本轮跳过
        return LoginOutcomeKind.skipped;
      default:
        return LoginOutcomeKind.unknown;
    }
  }
}
