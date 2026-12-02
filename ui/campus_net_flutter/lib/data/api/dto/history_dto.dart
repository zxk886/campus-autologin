/// `GET /api/history` 的 DTO —— 对齐后端冻结契约
/// （`campus-autologin/docs/BACKEND-CONTRACT-history-2026-10-05.md`）。
///
/// 顶层 8 键 + 每条 item **恰好 8 键**（全部必填，值可为空串但键一定在）。
/// ⚠ 后端刻意**不返回 `extra`**：这里也不留任何"兜底字段"——
/// 多出来的键会被直接忽略（后端契约要求键集精确，多给即违约）。
library;

import '../json_reader.dart';

/// 台账的一条（`events` 表的一行）。
class HistoryItemDto {
  const HistoryItemDto({
    required this.id,
    required this.ts,
    required this.networkState,
    required this.ssid,
    required this.ip,
    required this.result,
    required this.resultText,
    required this.reason,
  });

  /// `events.id`；**同时是分页游标**。
  final int id;

  /// `YYYY-MM-DD HH:MM:SS`（本地时间）。
  final String ts;

  /// ⚠ **自由字符串**（实测 `campus` / `not-campus`），**不是封闭词表** ——
  /// 界面不得用穷尽 `switch`，未知值按中性显示原文。
  final String networkState;

  final String ssid;
  final String ip;

  /// 结果词（后端六词表：`online` / `login-ok` / `unconfirmed` /
  /// `takeover-need` / `failed` / `skipped`）。
  final String result;

  /// 后端给的中文（未知值原样回传，不伪装）。
  final String resultText;

  /// 细分原因词，可为空串。
  final String reason;

  factory HistoryItemDto.fromJson(Map<String, dynamic> json) {
    const p = 'history.items[]';
    // ⚠ **八个键全部必填**（值是空串是允许的，键不在就是契约漂移）：
    //   后端契约把 `items[]` 的键集钉死为白名单 8 项，这里跟着严格 ——
    //   少给/改类型都抛 `ApiContractError`，不靠默认值把漂移藏起来。
    return HistoryItemDto(
      id: readInt(json, 'id', p),
      ts: readString(json, 'ts', p),
      networkState: readString(json, 'network_state', p),
      ssid: readString(json, 'ssid', p),
      ip: readString(json, 'ip', p),
      result: readString(json, 'result', p),
      resultText: readString(json, 'result_text', p),
      reason: readString(json, 'reason', p),
    );
  }
}

/// `GET /api/history` 的完整响应。
class HistoryDto {
  const HistoryDto({
    required this.ok,
    required this.order,
    required this.total,
    required this.limit,
    required this.returned,
    required this.hasMore,
    required this.nextBeforeId,
    required this.items,
  });

  final bool ok;

  /// 固定 `newest_first`：排序由后端定，界面**不得重排**。
  final String order;

  /// 台账总行数（与 `limit` 无关）。
  final int total;

  /// 本次生效的 limit（后端已夹到 1..500）。
  final int limit;

  /// `items` 的长度。
  final int returned;

  /// 是否还有更旧的行。
  final bool hasMore;

  /// 本页最小 id（空页为 0）；`hasMore` 时回传它就是下一页。
  final int nextBeforeId;

  final List<HistoryItemDto> items;

  factory HistoryDto.fromJson(Map<String, dynamic> json) => HistoryDto(
        ok: readBool(json, 'ok', r'$'),
        order: readString(json, 'order', r'$'),
        total: readInt(json, 'total', r'$'),
        limit: readInt(json, 'limit', r'$'),
        returned: readInt(json, 'returned', r'$'),
        hasMore: readBool(json, 'has_more', r'$'),
        nextBeforeId: readInt(json, 'next_before_id', r'$'),
        items: readList(json['items'], 'items')
            .map((e) => HistoryItemDto.fromJson(readMap(e, 'history.items[]')))
            .toList(growable: false),
      );
}
