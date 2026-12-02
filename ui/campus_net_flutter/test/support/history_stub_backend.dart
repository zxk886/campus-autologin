/// 测试用**迷你后端桩**：忠实实现 `GET /api/history` 的冻结契约语义
/// （最新在前、`before_id` 左开右闭、`has_more`/`next_before_id`、白名单 8 键）。
///
/// 放在 `test/support/`：只有 `*_test.dart` 会被 `flutter test` 当用例跑，
/// 所以这里可以安全地被多个测试文件复用。
library;

import 'dart:convert';
import 'dart:io';

/// 一条台账（字段与后端 `items[]` 逐字对应）。
class StubHistoryRow {
  const StubHistoryRow({
    required this.id,
    required this.ts,
    this.networkState = 'campus',
    this.ssid = 'CMCC-TEST-5G',
    this.ip = '192.168.1.50',
    required this.result,
    required this.resultText,
    this.reason = '',
  });

  final int id;
  final String ts;
  final String networkState;
  final String ssid;
  final String ip;
  final String result;
  final String resultText;
  final String reason;

  Map<String, dynamic> toJson() => {
        'id': id,
        'ts': ts,
        'network_state': networkState,
        'ssid': ssid,
        'ip': ip,
        'result': result,
        'result_text': resultText,
        'reason': reason,
      };
}

class HistoryStubBackend {
  HistoryStubBackend(this.server, this.rows);

  final HttpServer server;

  /// 全量台账（调用方按 id 升序给；桩内部按 id 倒序返回 = 最新在前）。
  final List<StubHistoryRow> rows;

  /// 每次 `/api/history` 请求的 query（测试断言游标/上限用）。
  final List<Map<String, String>> requests = [];

  /// 置位后所有请求返回 500（模拟后端故障）。
  bool failing = false;

  int get port => server.port;

  static Future<HistoryStubBackend> start(List<StubHistoryRow> rows) async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    final stub = HistoryStubBackend(server, rows);
    server.listen((req) async {
      await utf8.decoder.bind(req).join();
      req.response
        ..statusCode = 200
        ..headers.contentType =
            ContentType('application', 'json', charset: 'utf-8');
      if (req.uri.path == '/api/history') {
        stub.requests.add(req.uri.queryParameters);
        if (stub.failing) {
          req.response
            ..statusCode = 500
            ..write(jsonEncode({
              'ok': false,
              'code': 'internal',
              'message': '桩：模拟后端故障'
            }));
        } else {
          req.response.write(jsonEncode(stub._page(req.uri.queryParameters)));
        }
      } else {
        req.response.write(jsonEncode({'ok': true, 'name': 'stub'}));
      }
      await req.response.close();
    });
    return stub;
  }

  /// 与后端同语义的一页。
  Map<String, dynamic> _page(Map<String, String> q) {
    final all = [...rows]..sort((a, b) => b.id.compareTo(a.id)); // 最新在前
    var limit = int.tryParse(q['limit'] ?? '') ?? 50;
    if (limit <= 0) limit = 50;
    if (limit > 500) limit = 500;
    final before = int.tryParse(q['before_id'] ?? '');
    final filtered =
        before == null ? all : all.where((r) => r.id < before).toList();
    final page = filtered.take(limit).toList();
    final hasMore = filtered.length > page.length;
    return {
      'ok': true,
      'order': 'newest_first',
      'total': rows.length,
      'limit': limit,
      'returned': page.length,
      'has_more': hasMore,
      'next_before_id': page.isEmpty ? 0 : page.last.id,
      'items': page.map((r) => r.toJson()).toList(),
    };
  }

  Future<void> close() => server.close(force: true);
}

/// 造一份默认台账：`count` 条，时间递减（最新的 id 最大 = 最新写入）。
List<StubHistoryRow> defaultHistoryRows({int count = 7}) {
  const results = <String, String>{
    'login-ok': '脚本自动认证成功',
    'online': '已在线，脚本没动手',
    'failed': '登录失败',
    'skipped': '本轮跳过（未满足认证条件）',
    'takeover-need': '账号在别处在线，等确认',
    'unconfirmed': '认证中网络被切换，无法确认',
  };
  final keys = results.keys.toList();
  return [
    for (var i = 1; i <= count; i++)
      StubHistoryRow(
        id: i,
        ts: '2026-09-27 11:${(i % 60).toString().padLeft(2, '0')}:34',
        networkState: i.isEven ? 'campus' : 'not-campus',
        ssid: i % 3 == 0 ? 'OTHER-SSID' : 'CMCC-TEST-5G',
        ip: '10.184.1.$i',
        result: keys[(i - 1) % keys.length],
        resultText: results[keys[(i - 1) % keys.length]]!,
        reason: i.isEven ? '' : 'not-campus',
      ),
  ];
}
