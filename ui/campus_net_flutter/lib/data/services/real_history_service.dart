import '../../core/models/history_record.dart';
import '../../core/services/backend_history_source.dart';
import '../api/api_client.dart';
import '../api/api_errors.dart';
import '../api/dto/history_dto.dart';

/// 真实台账服务：`GET /api/history` → DTO → [HistoryRecord]。
///
/// 只做"取一页 / 用游标再取一页"：
/// - **不做**业务 retry（重试策略在后端；界面只有"手动刷新"）；
/// - **不碰**数据库 / 日志 / 认证；
/// - 失败时**保留**已显示的记录（并用 [lastError] 说明原因）——
///   历史是只读快照，取不到新数据时把旧数据抹掉只会更糟。
class RealHistoryService implements BackendHistorySource {
  RealHistoryService(this._client, {this.pageSize = 50});

  final ApiClient _client;

  /// 每页条数（后端硬顶 500；默认 50 与契约一致）。
  final int pageSize;

  final List<HistoryRecord> _records = [];
  bool _hasMore = false;
  bool _loadingMore = false;
  int _total = 0;
  int? _cursor;

  @override
  List<HistoryRecord> get records => List.unmodifiable(_records);

  @override
  bool get hasMore => _hasMore;

  @override
  bool get loadingMore => _loadingMore;

  @override
  int get total => _total;

  @override
  String? lastError;

  /// 是否成功拉到过一页（false = 还没同步上）。
  bool get synced => _synced;
  bool _synced = false;

  @override
  Future<void> refresh({int limit = 50}) async {
    try {
      final json = await _client.getJson(
        '/api/history',
        // 第一页：不带游标。`limit` 交由后端夹取（非法/越界都由后端回落）。
        query: {'limit': '$limit'},
      );
      final dto = HistoryDto.fromJson(json);
      if (!dto.ok) {
        lastError = '后端拒绝了这次台账查询';
        return;
      }
      _records
        ..clear()
        ..addAll(dto.items.map(_toRecord));
      _total = dto.total;
      _hasMore = dto.hasMore;
      _cursor = dto.hasMore ? dto.nextBeforeId : null;
      _synced = true;
      lastError = null;
    } on ApiException catch (e) {
      // 失败**不动**已有记录（界面继续显示上一份真实数据 + 错误横幅）
      lastError = e.message;
      rethrow;
    }
  }

  @override
  Future<void> loadMore() async {
    if (_loadingMore || !_hasMore) return;
    final cursor = _cursor;
    // 后端契约：`has_more=true` 时 `next_before_id` 必 > 0；异常值直接不翻页。
    if (cursor == null || cursor <= 0) return;
    _loadingMore = true;
    try {
      final json = await _client.getJson(
        '/api/history',
        query: {'limit': '$pageSize', 'before_id': '$cursor'},
      );
      final dto = HistoryDto.fromJson(json);
      // 防御性去重：即使后端游标出问题，界面上也不会出现重复行。
      final seen = _records.map((r) => r.id).toSet();
      _records.addAll(
        dto.items.map(_toRecord).where((r) => !seen.contains(r.id)),
      );
      _total = dto.total;
      _hasMore = dto.hasMore;
      _cursor = dto.hasMore ? dto.nextBeforeId : null;
      lastError = null;
    } on ApiException catch (e) {
      lastError = e.message; // 已显示的历史**不删**，允许用户重试
      rethrow;
    } finally {
      _loadingMore = false;
    }
  }

  /// DTO → core 模型（映射只在这一处）。
  static HistoryRecord _toRecord(HistoryItemDto dto) => HistoryRecord(
        id: dto.id,
        ts: dto.ts,
        networkState: dto.networkState,
        ssid: dto.ssid,
        ip: dto.ip,
        result: dto.result,
        resultText: dto.resultText,
        reason: dto.reason,
      );
}
