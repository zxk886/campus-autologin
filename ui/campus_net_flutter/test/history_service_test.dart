/// V4：`GET /api/history` 的 **DTO 解析 + 服务层分页** 测试。
///
/// 纯 `test()`（不启用 widget binding）：这样能直接用真实 `HttpClient` 打本地桩，
/// 不需要 `tester.runAsync` / `HttpOverrides` 那一套（那是 widget 测试才需要的）。
library;

import 'dart:convert';
import 'dart:io';

import 'package:campus_net/data/api/api_client.dart';
import 'package:campus_net/data/api/api_errors.dart';
import 'package:campus_net/data/api/dto/history_dto.dart';
import 'package:campus_net/data/services/real_history_service.dart';
import 'package:flutter_test/flutter_test.dart';

import 'support/history_stub_backend.dart';

/// 真实采样形状（`campus-autologin/evidence/api-contract-2026-10-05/` 的
/// `/api/history` 样本形状 + 后端契约文档里的示例）。
const String kHistorySample = r'''
{
  "ok": true, "order": "newest_first", "total": 40, "limit": 50,
  "returned": 1, "has_more": false, "next_before_id": 1,
  "items": [
    {
      "id": 40, "ts": "2026-10-05 14:34:57", "network_state": "not-campus",
      "ssid": "CMCC-HOME-5G", "ip": "192.168.1.50", "result": "login-ok",
      "result_text": "脚本自动认证成功", "reason": "not-campus"
    }
  ]
}
''';

Future<Directory> _writeDiscovery(int port) async {
  final dir = await Directory.systemTemp.createTemp('campus_hist_svc');
  final data = Directory('${dir.path}${Platform.pathSeparator}data');
  await data.create(recursive: true);
  await File('${data.path}${Platform.pathSeparator}api.json').writeAsString(
    jsonEncode({
      'pid': 1,
      'port': port,
      'started_at': 0,
      'address': '127.0.0.1',
      'prefix': '/api/',
      'auto_picked': true,
    }),
  );
  return dir;
}

void main() {
  group('HistoryDto：严格解析（真实样本）', () {
    test('八个键逐字映射（id/ts/network_state/ssid/ip/result/result_text/reason）', () {
      final dto = HistoryDto.fromJson(
        jsonDecode(kHistorySample) as Map<String, dynamic>,
      );
      expect(dto.ok, isTrue);
      expect(dto.order, 'newest_first');
      expect(dto.total, 40);
      expect(dto.limit, 50);
      expect(dto.returned, 1);
      expect(dto.hasMore, isFalse);
      expect(dto.nextBeforeId, 1);

      final it = dto.items.single;
      expect(it.id, 40);
      expect(it.ts, '2026-10-05 14:34:57');
      expect(it.networkState, 'not-campus');
      expect(it.ssid, 'CMCC-HOME-5G');
      expect(it.ip, '192.168.1.50');
      expect(it.result, 'login-ok');
      expect(it.resultText, '脚本自动认证成功');
      expect(it.reason, 'not-campus');
    });

    test('缺字段 → ApiContractError（不兜底、不假绿）', () {
      final json = jsonDecode(kHistorySample) as Map<String, dynamic>;
      ((json['items'] as List).first as Map<String, dynamic>)
          .remove('result_text');
      expect(
        () => HistoryDto.fromJson(json),
        throwsA(isA<ApiContractError>()
            // 路径精确到字段：证明是**这个**键缺失造成的（不是别处兜底）
            .having((e) => e.path, 'path', 'history.items[].result_text')),
      );
    });

    test('network_state 是**自由值**：协议外的值原样保留（界面不得穷尽 switch）', () {
      final json = jsonDecode(kHistorySample) as Map<String, dynamic>;
      ((json['items'] as List).first as Map<String, dynamic>)['network_state'] =
          'some-future-state';
      final dto = HistoryDto.fromJson(json);
      expect(dto.items.single.networkState, 'some-future-state');
    });

    test('空台账：items 为空列表 + total=0（不是缺键）', () {
      final dto = HistoryDto.fromJson(jsonDecode(r'''
        {"ok": true, "order": "newest_first", "total": 0, "limit": 50,
         "returned": 0, "has_more": false, "next_before_id": 0, "items": []}
      ''') as Map<String, dynamic>);
      expect(dto.items, isEmpty);
      expect(dto.total, 0);
      expect(dto.hasMore, isFalse);
      expect(dto.nextBeforeId, 0);
    });
  });

  group('RealHistoryService：游标分页', () {
    late HistoryStubBackend stub;
    late Directory dir;
    late ApiClient client;
    late RealHistoryService service;

    setUp(() async {
      stub = await HistoryStubBackend.start(defaultHistoryRows(count: 12));
      dir = await _writeDiscovery(stub.port);
      client = ApiClient(
        appDirectory: dir,
        environment: const {},
        extraRoots: const [],
      );
      service = RealHistoryService(client, pageSize: 5);
    });

    tearDown(() async {
      client.close();
      await stub.close();
      try {
        await dir.delete(recursive: true);
      } on FileSystemException {
        // 清理失败不影响结论
      }
    });

    test('refresh：第一页最新在前，游标与 has_more 都来自后端', () async {
      await service.refresh(limit: 5);
      expect(service.records.length, 5);
      expect(service.records.first.id, 12, reason: '最新在前（id 最大 = 最新）');
      expect(service.records.map((r) => r.id).toList(), [12, 11, 10, 9, 8]);
      expect(service.total, 12);
      expect(service.hasMore, isTrue);
      expect(service.lastError, isNull);
      expect(stub.requests.single['limit'], '5');
      expect(stub.requests.single.containsKey('before_id'), isFalse,
          reason: '第一页不能带游标');
    });

    test('loadMore：用 before_id 取下一页，**不重不漏**', () async {
      await service.refresh(limit: 5);
      await service.loadMore();
      expect(service.records.map((r) => r.id).toList(), [12, 11, 10, 9, 8, 7, 6, 5, 4, 3]);
      expect(stub.requests.last['before_id'], '8',
          reason: '游标 = 上一页最小 id（左开右闭）');
      expect(service.records.map((r) => r.id).toSet().length,
          service.records.length, reason: '不得重复');

      await service.loadMore(); // 最后一页：12 条取完
      expect(service.records.length, 12);
      expect(service.hasMore, isFalse);
      final callsAfterEnd = stub.requests.length;
      await service.loadMore(); // has_more=false → **不再请求**
      expect(stub.requests.length, callsAfterEnd);
    });

    test('loadMore 失败：**保留**已显示记录，只记原因（允许重试）', () async {
      await service.refresh(limit: 5);
      final before = service.records.map((r) => r.id).toList();
      stub.failing = true;
      await expectLater(service.loadMore(), throwsA(isA<ApiException>()));
      expect(service.records.map((r) => r.id).toList(), before,
          reason: '取不到新数据不能把旧数据抹掉');
      expect(service.lastError, isNotNull);
    });

    test('refresh 失败：同样保留旧记录（不制造空历史）', () async {
      await service.refresh(limit: 5);
      stub.failing = true;
      await expectLater(service.refresh(limit: 5), throwsA(isA<ApiException>()));
      expect(service.records, isNotEmpty);
      expect(service.lastError, isNotNull);
    });

    test('后端未起（连接被拒）→ ApiConnectionError + lastError 有说明', () async {
      final dead = await _writeDiscovery(1); // 回环 1 端口：必然拒连
      final deadClient = ApiClient(
        appDirectory: dead,
        environment: const {},
        extraRoots: const [],
      );
      final svc = RealHistoryService(deadClient);
      await expectLater(svc.refresh(), throwsA(isA<ApiConnectionError>()));
      expect(svc.records, isEmpty);
      expect(svc.lastError, isNotNull);
      deadClient.close();
      await dead.delete(recursive: true);
    });
  });
}
