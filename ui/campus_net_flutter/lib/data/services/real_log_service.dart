/// `LogService` 的真实实现：`GET /api/logs` → 现有日志页。
///
/// 数据来源与边界：
/// - 后端给的是**结构化 `entries[]`**（`ts/level/tag/text/raw`）—— 用 `text`
///   显示、`ts` 做时间、`level` 做等级；`tag`（守望/状态/…）保留在文案前，
///   不额外造字段；
/// - 等级映射（**只映射，不造词**）：`debug`/`info` → `info`、
///   `warn` → `warning`、`error` → `error`；后端没有 `success`，
///   所以 UI 的 `LogLevel.success` 永远不会由后端数据产生；
/// - UI 自己产生的运行事件（"正在连接…"等）走 [add]，与后端日志分开存放，
///   不会混进"后端真实日志"里冒充；
/// - **后端没有清空日志端点**（契约里刻意不给）：[clear] 只清本地视图，
///   并留下 [lastError] 说明"未删除后端文件"—— 不伪造"已清空"。
library;

import '../../core/models/log_entry.dart';
import '../../core/services/backend_log_source.dart';
import '../../core/services/log_service.dart';
import '../api/api_client.dart';
import '../api/api_errors.dart';
import '../api/dto/logs_dto.dart';

class RealLogService implements LogService, BackendLogSource {
  RealLogService(this._client);

  final ApiClient _client;

  List<LogEntry> _backendEntries = const [];
  final List<LogEntry> _localEntries = [];

  /// 最近一次拉取失败的原因（供界面提示；成功时清空）。
  String? lastError;

  /// 是否成功拉到过后端日志（false = 还没同步上）。
  bool get synced => _synced;
  bool _synced = false;

  /// 后端**没有**清空端点 → 恒为 true。
  ///
  /// ⚠ 这是**能力查询**（界面在弹窗里就要用到），不是"上一次清空的结果"——
  /// 写法上是 getter：早先做成可变字段时，弹窗打开时它还没被置位，
  /// 于是弹窗给出了错误的（无关痛痒的）文案（实测踩到）。
  @override
  bool get backendClearUnsupported => true;

  @override
  List<LogEntry> get entries =>
      List.unmodifiable(<LogEntry>[..._backendEntries, ..._localEntries]);

  /// 拉取一次后端日志（`lines` 上限 5000，契约硬顶）。
  @override
  Future<void> refresh({int lines = 800}) async {
    try {
      final json = await _client.getJson(
        '/api/logs',
        query: {'lines': '$lines'},
      );
      final dto = LogsDto.fromJson(json);
      if (!dto.ok) {
        // 后端读日志失败（例如文件还不存在）—— 如实记录，不假装"没有日志"
        lastError = dto.error.isEmpty ? '后端读日志失败' : dto.error;
        _backendEntries = const [];
        return;
      }
      _backendEntries = dto.entries.map(_toEntry).toList(growable: false);
      _synced = true;
      lastError = null;
    } on ApiException catch (e) {
      lastError = e.message;
      rethrow;
    }
  }

  @override
  void add(LogEntry entry) => _localEntries.add(entry);

  @override
  void remove(LogEntry entry) {
    _localEntries.remove(entry);
    final backend = _backendEntries.where((e) => e != entry).toList();
    _backendEntries = List.unmodifiable(backend);
  }

  /// ⚠ 只清本地视图：后端**没有**清空端点，删文件属于后端的破坏性动作。
  @override
  void clear() {
    _localEntries.clear();
    if (_backendEntries.isNotEmpty) {
      lastError = '后端未提供清空日志接口：仅清空了界面视图，data/autologin.log 未被修改';
    }
    _backendEntries = const [];
  }

  /// `entries[]` → 现有 `LogEntry`（时间 / 等级 / 文案三件套）。
  static LogEntry _toEntry(LogEntryDto dto) {
    final body = dto.text.isNotEmpty ? dto.text : dto.raw;
    final message = dto.tag.isEmpty ? body : '[${dto.tag}] $body';
    return LogEntry(
      parseBackendTimestamp(dto.ts) ?? DateTime.now(),
      _level(dto.level),
      message,
    );
  }

  /// 等级词表映射：未知值一律 `info`（后端加级别时前端不崩，只是配色退化为 info）。
  static LogLevel _level(String raw) {
    switch (raw.trim().toLowerCase()) {
      case 'debug':
      case 'info':
        return LogLevel.info;
      case 'warn':
      case 'warning':
        return LogLevel.warning;
      case 'error':
        return LogLevel.error;
      default:
        return LogLevel.info;
    }
  }

  /// `"YYYY-MM-DD HH:MM:SS"` → `DateTime`（解析不出给 null，由调用方兜底）。
  static DateTime? parseBackendTimestamp(String raw) {
    final s = raw.trim();
    if (s.isEmpty) return null;
    return DateTime.tryParse(s.replaceFirst(' ', 'T'));
  }
}
