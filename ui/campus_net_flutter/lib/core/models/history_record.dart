import 'login_outcome.dart';

/// 后端连接事件台账的一条（`GET /api/history` → `items[]`）。
///
/// 与 `presentation/controllers/connection_history.dart` 的 `ConnectionEvent`
/// 是**两回事**：那个是 UI 本次运行自己记的（不持久化），这个是
/// **后端 SQLite 台账**（全量、可翻页、界面不重排）。
class HistoryRecord {
  const HistoryRecord({
    required this.id,
    required this.ts,
    required this.networkState,
    required this.ssid,
    required this.ip,
    required this.result,
    required this.resultText,
    required this.reason,
  });

  /// 台账行 id（分页游标；界面只用于 key/去重，不显示）。
  final int id;

  /// 后端原文时间（`YYYY-MM-DD HH:MM:SS`）。
  final String ts;

  /// 写入当刻的校园网判定 —— **自由字符串**（实测 `campus` / `not-campus`）。
  final String networkState;

  final String ssid;
  final String ip;

  /// 结果词（后端词汇表，界面**不造词**）。
  final String result;

  /// 后端给的中文文案（未知 result 时是原词）。
  final String resultText;

  /// 细分原因词（可为空串；后端暂无中文表）。
  final String reason;

  /// 解析出的时间；解析不出为 `null`（界面回落到显示 [ts] 原文）。
  ///
  /// 与 `data/services/real_log_service.dart` 的解析口径一致（同一后端格式）。
  DateTime? get time {
    final s = ts.trim();
    if (s.isEmpty) return null;
    return DateTime.tryParse(s.replaceFirst(' ', 'T'));
  }

  /// 结果 → 现有 UI 的 [LoginOutcomeKind]（**只用于图标/配色**）。
  ///
  /// ⚠ `result` 本身始终来自后端；这里只做"给颜色"的映射，
  /// 认不出的词一律 [LoginOutcomeKind.unknown]（显示原文，不猜）。
  LoginOutcomeKind get outcome {
    switch (result) {
      case 'online':
      case 'login-ok':
        return LoginOutcomeKind.success;
      case 'unconfirmed':
        return LoginOutcomeKind.unconfirmed;
      case 'skipped':
        return LoginOutcomeKind.skipped;
      case 'failed':
        return LoginOutcomeKind.failed;
      case 'takeover-need':
        return LoginOutcomeKind.takeoverNeeded;
      default:
        return LoginOutcomeKind.unknown;
    }
  }
}
