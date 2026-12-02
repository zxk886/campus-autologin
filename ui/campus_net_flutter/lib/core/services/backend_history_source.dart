import '../models/history_record.dart';

/// 后端台账来源（窄接口，V4 新增）。
///
/// 实现约定：
/// - [refresh] **覆盖式**重建第一页；失败时**保留**已有记录，只写 [lastError]；
/// - [loadMore] 只在 [hasMore] 为真时追加一页（按 id 去重），失败不清空；
/// - **不轮询、不缓存全量** —— 历史不是 Dashboard：进页面加载一次 +
///   用户手动刷新 + 滚到底加载下一页（游标由实现自己拿住）。
abstract class BackendHistorySource {
  /// 已加载的台账记录（新 → 旧，顺序由后端给）。
  List<HistoryRecord> get records;

  /// 是否还有更旧的行（false = 不要再请求）。
  bool get hasMore;

  /// 是否正在加载下一页（界面显示 `Loading more`）。
  bool get loadingMore;

  /// 台账总行数（后端 `total`）。
  int get total;

  /// 最近一次失败的原因（成功时清空；界面据此显示统一错误文案）。
  String? get lastError;

  /// 刷新第一页（`limit` 默认 50，后端硬顶 500）。
  Future<void> refresh({int limit = 50});

  /// 用游标加载下一页（`before_id` 由实现从上一页拿）。
  Future<void> loadMore();
}
