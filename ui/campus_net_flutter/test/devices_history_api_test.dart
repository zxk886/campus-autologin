/// Phase 3：Devices / History 的**真实数据边界**测试（纯 `test()`，不混 widget）。
///
/// 覆盖任务书 §15：
/// Devices —— status → device fields / missing fields / null fields / backend unavailable；
/// History —— no history / "real" summary / malformed response / backend unavailable，
/// 以及关键一条：**UI 不制造历史**（拿到状态后 `controller.history` 仍为空）。
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:campus_net/data/api/api_client.dart';
import 'package:campus_net/data/services/mock_autostart_service.dart';
import 'package:campus_net/data/services/mock_connection_service.dart';
import 'package:campus_net/data/services/mock_log_service.dart';
import 'package:campus_net/data/services/mock_network_service.dart';
import 'package:campus_net/data/services/real_backend_status_service.dart';
import 'package:campus_net/presentation/controllers/app_controller.dart';
import 'package:flutter_test/flutter_test.dart';

/// `/api/status` 响应（键集与真实样本一致；`deep=false` 时 `online=null`、
/// DNS/HTTPS/SSID 是后端内部占位串）。
Map<String, dynamic> statusBody({
  required bool deep,
  bool online = true,
  Map<String, dynamic>? serviceOverride,
}) =>
    {
      'ok': true,
      'network': {
        'wifi': deep ? 'connected' : '',
        'ssid': deep ? 'CMCC-TEST-5G' : '未检测',
        'ip': '192.168.1.50',
        'dns': deep ? '通' : '未测',
        'https': deep ? '通' : '未测',
        'online': deep ? online : null,
        'verdict': deep ? (online ? 'online' : 'wifi-down') : '',
        'detail': deep ? (online ? '公网可达' : '未联网') : '',
        'wifi_text': deep ? '已连接' : '未检测',
        'gateway': '192.168.1.1',
        'gateway_text': '192.168.1.1',
      },
      'portal': {
        'portal': deep ? 'online' : 'unknown',
        'portal_text': '—',
        'portal_base': '',
        'portal_has_params': false,
      },
      'service': {
        'db_ok': true,
        'db_path': r'E:\test\data\campus.db',
        'db_events': 39,
        'db_text': '正常（39 条事件记录，44 KB）；state.json 与 campus.db 一致',
        'autostart_mode': 'task',
        'autostart_ok': true,
        'autostart_text': '计划任务（登录后启动）',
        'last_login': '2026-10-04 12:04:37（累计自动认证 16 次）',
        'last_login_at': '2026-10-04 12:04:37',
        'login_count': 16,
        'last_result': 'skipped',
        'last_result_text': '本轮跳过（未满足认证条件）',
        'last_error': '',
        'ocr_ok': true,
        'ocr_text': '可用',
        'ocr_detail': 'ddddocr',
        ...?serviceOverride,
      },
      'watch': {
        'watch_running': true,
        'watch_text': '运行中',
        'watch_pid': 1,
        'watch_phase': 'ONLINE',
        'watch_last_tick': 1,
        'watch_stale': false,
      },
      'health': {'ok': true, 'bad_items': <String>[]},
      'meta': {'deep': deep, 'generated_at': '2026-10-05 14:00:01', 'source_ip': ''},
    };

class StatusStub {
  StatusStub(this.server);

  final HttpServer server;
  final List<String> paths = [];
  Map<String, dynamic>? bodyOverride;
  bool returnsNonJson = false;

  int get port => server.port;

  static Future<StatusStub> start() async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    final stub = StatusStub(server);
    server.listen((r) => unawaited(stub._dispatch(r)));
    return stub;
  }

  Future<void> _dispatch(HttpRequest req) async {
    paths.add('${req.method} ${req.uri.path}');
    await utf8.decoder.bind(req).join();
    final res = req.response
      ..headers.contentType = ContentType('application', 'json', charset: 'utf-8');
    if (returnsNonJson) {
      res.write('不是 JSON');
    } else if (req.uri.path == '/api/status') {
      final deep = req.uri.queryParameters['deep'] != 'false';
      res.write(jsonEncode(bodyOverride ?? statusBody(deep: deep)));
    } else if (req.uri.path == '/api/') {
      // 自述端点（后端 `GET /api/`）：发现 ≠ 已连接 —— 客户端在发现之后
      // 要先用它握手校验 name/prefix（2026-10-06 discovery 加固），
      // 桩必须如实应答，否则状态请求会先挂在握手这一步。
      res.write(jsonEncode({
        'ok': true,
        'name': 'campus-autologin-local-api',
        'prefix': '/api/',
        'endpoints': <Object>[],
      }));
    } else {
      res
        ..statusCode = 404
        ..write(jsonEncode({'ok': false, 'code': 'not-found', 'message': 'no'}));
    }
    res.close();
  }

  Future<void> close() => server.close(force: true);
}

Future<Directory> _makeDir() =>
    Directory.systemTemp.createTemp('campus_p3_test');

Future<void> _writeApiJson(Directory dir, int port) async {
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
}

class Harness {
  Harness(this.stub, this.dir, this.client, this.controller);

  final StatusStub stub;
  final Directory dir;
  final ApiClient client;
  final AppController controller;

  static Future<Harness> start({bool writeDiscovery = true}) async {
    final stub = await StatusStub.start();
    final dir = await _makeDir();
    if (writeDiscovery) await _writeApiJson(dir, stub.port);
    final client = ApiClient(
      appDirectory: dir,
      environment: const {},
      extraRoots: const [],
      httpClient: HttpClient()
        ..connectionTimeout = const Duration(milliseconds: 300)
        ..findProxy = (_) => 'DIRECT',
    );
    final controller = AppController(
      connectionService: MockConnectionService(),
      networkService: MockNetworkService(),
      logService: MockLogService(),
      autostartService: MockAutostartService(),
      backendStatus: RealBackendStatusService(client),
    );
    return Harness(stub, dir, client, controller);
  }

  Future<void> dispose() async {
    controller.dispose();
    client.close();
    await stub.close();
    for (var i = 0; i < 6; i++) {
      try {
        await dir.delete(recursive: true);
        return;
      } on FileSystemException {
        await Future<void>.delayed(const Duration(milliseconds: 60));
      }
    }
  }
}

void main() {
  group('Devices：字段可达性（全部以 /api/status 为准）', () {
    test('深探测 → SSID / WiFi / IP / 网关 / DNS 全部真实可达', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);

      await h.controller.refreshBackendStatus(deep: true);

      expect(h.controller.ssid, 'CMCC-TEST-5G');
      expect(h.controller.wifiText, '已连接');
      expect(h.controller.ip, '192.168.1.50');
      expect(h.controller.gateway, '192.168.1.1');
      expect(h.controller.dns, '通');
      expect(h.controller.online, isTrue);
    });

    test('浅探测 → 占位串原样透传（界面负责显示"暂未获取"，DTO 层不编造）', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);

      await h.controller.refreshBackendStatus(); // deep=false

      expect(h.controller.ssid, anyOf('', '未检测'));
      expect(h.controller.dns, anyOf('', '未测'));
      expect(h.controller.online, isNull, reason: '浅探测 = 未判定，不能当 false');
      expect(h.controller.gateway, '192.168.1.1', reason: '网关浅探测也真取');
    });

    test('缺字段 / 类型错误 → Invalid response（不兜底成假值）', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);

      final body = statusBody(deep: true);
      (body['network'] as Map).remove('gateway'); // 缺字段
      h.stub.bodyOverride = body;
      await h.controller.refreshBackendStatus(deep: true);
      expect(h.controller.lastError ?? h.controller.backendMessage,
          isNotNull);
      expect(h.controller.gateway, isEmpty, reason: '契约不符时不得留假网关');

      final body2 = statusBody(deep: true);
      (body2['network'] as Map)['dns'] = 123; // 类型错误
      h.stub.bodyOverride = body2;
      await h.controller.refreshBackendStatus(deep: true);
      expect(h.controller.dns, isEmpty);
    });

    test('后端不可用 → 运行时值清空（不显示陈旧网关 / DNS）', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);

      await h.controller.refreshBackendStatus(deep: true);
      expect(h.controller.gateway, '192.168.1.1');

      await h.stub.close();
      await h.controller.refreshBackendStatus();
      await h.controller.refreshBackendStatus();

      expect(h.controller.backendAvailable, isFalse);
      expect(h.controller.gateway, isEmpty);
      expect(h.controller.dns, isEmpty);
      expect(h.controller.wifiText, isEmpty);
      expect(h.controller.ip, 'Not available');
    });
  });

  group('History：只读汇总 + 不制造历史', () {
    test('汇总真值来自 /api/status（last_result / login_count / 台账原文）', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);

      await h.controller.refreshBackendStatus(deep: true);

      expect(h.controller.lastResult, 'skipped');
      expect(h.controller.lastResultText, '本轮跳过（未满足认证条件）');
      expect(h.controller.loginCount, 16);
      expect(h.controller.dbText, contains('39 条事件记录'));
      expect(h.controller.lastConnectedAt, isNotNull);
    });

    test('**UI 不制造历史**：拿到状态后 history 仍为空', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);

      await h.controller.refreshBackendStatus(deep: true);

      expect(h.controller.history, isEmpty,
          reason: '后端有 last_login，但界面不得把它"追加成一条历史"');
    });

    test('畸形响应 → 失败且不清值为假数据', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);
      h.stub.returnsNonJson = true;

      await h.controller.refreshBackendStatus();

      expect(h.controller.backendConfigError, isNull); // 与配置无关
      expect(h.controller.lastError, startsWith('Invalid response'));
      expect(h.controller.history, isEmpty);
      expect(h.controller.loginCount, 0, reason: '失败时不得沿用旧汇总冒充最新');
    });

    test('后端不可用（缺 api.json）→ Backend unavailable，汇总保持空', () async {
      final h = await Harness.start(writeDiscovery: false);
      addTearDown(h.dispose);

      await h.controller.refreshBackendStatus();

      expect(h.controller.backendAvailable, isFalse);
      expect(h.controller.lastError, startsWith('Backend unavailable'));
      expect(h.controller.history, isEmpty);
      expect(h.controller.dbText, isEmpty);
    });
  });
}
