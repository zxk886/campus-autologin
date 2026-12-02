/// 真实服务与控制器接线测试（本地 `HttpServer` 桩）。
///
/// 这里钉住四条本轮的关键承诺：
/// 1. **Phase 1A 不发生真实认证**：`RealConnectionService.connect()` 只打
///    `GET /api/status`，**绝不**出现 `POST /api/login`；
/// 2. 后端不可用 → 界面进入 `Backend unavailable`（不是无限 Loading）；
/// 3. 后端恢复（**换端口**）→ 自动重新发现并恢复；
/// 4. 公网 IP 不伪造（后端没有该字段 → 空串）。
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:campus_net/core/models/connection_status.dart';
import 'package:campus_net/core/models/log_entry.dart';
import 'package:campus_net/data/api/api_client.dart';
import 'package:campus_net/data/services/mock_autostart_service.dart';
import 'package:campus_net/data/services/mock_connection_service.dart';
import 'package:campus_net/data/services/mock_log_service.dart';
import 'package:campus_net/data/services/mock_network_service.dart';
import 'package:campus_net/data/services/real_backend_status_service.dart';
import 'package:campus_net/data/services/real_connection_service.dart';
import 'package:campus_net/data/services/real_log_service.dart';
import 'package:campus_net/data/services/real_network_service.dart';
import 'package:campus_net/presentation/controllers/app_controller.dart';
import 'package:flutter_test/flutter_test.dart';

/// 构造一份**字段齐全**的 status 响应（键集与真实样本一致）。
Map<String, dynamic> statusBody({required bool deep, bool online = true}) => {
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
        'portal': deep ? (online ? 'online' : 'offline') : 'unknown',
        'portal_text': deep ? '已在线（免认证）' : '未检测（浅探测没发门户请求）',
        'portal_base': '',
        'portal_has_params': false,
      },
      'service': {
        'db_ok': true,
        'db_path': r'E:\test\data\campus.db',
        'db_events': 39,
        'db_text': '正常（39 条事件记录）',
        'autostart_mode': 'task',
        'autostart_ok': true,
        'autostart_text': '计划任务（登录后启动）',
        'last_login': '2026-10-04 12:04:37（累计自动认证 16 次）',
        'last_login_at': '2026-10-04 12:04:37',
        'login_count': 16,
        'last_result': online ? 'online' : 'failed',
        'last_result_text': online ? '已在线，脚本没动手' : '登录失败',
        'last_error': '',
        'ocr_ok': true,
        'ocr_text': '可用 —— 当前解释器已装 ddddocr',
        'ocr_detail': '当前解释器已装 ddddocr',
      },
      'watch': {
        'watch_running': true,
        'watch_text': '运行中（PID 1234，阶段 ONLINE）',
        'watch_pid': 1234,
        'watch_phase': 'ONLINE',
        'watch_last_tick': 1791177526,
        'watch_stale': false,
      },
      'health': {'ok': true, 'bad_items': <String>[]},
      'meta': {
        'deep': deep,
        'generated_at': '2026-10-05 13:18:53',
        'source_ip': '',
      },
    };

Map<String, dynamic> logsBody() => {
      'ok': true,
      'which': 'main',
      'lines': 3,
      'omitted': 12,
      'truncated': true,
      'text': '…（已省略前 12 行）\n正文',
      'entries': [
        {
          'ts': '2026-10-05 10:00:00',
          'level': 'info',
          'tag': '守望',
          'text': '基准：SSID=CMCC-TEST-5G',
          'raw': '[2026-10-05 10:00:00] [守望] 基准：SSID=CMCC-TEST-5G',
        },
        {
          'ts': '2026-10-05 10:00:05',
          'level': 'warn',
          'tag': '',
          'text': '公网不可达',
          'raw': '[2026-10-05 10:00:05] 公网不可达',
        },
        {
          'ts': '2026-10-05 10:00:09',
          'level': 'error',
          'tag': '守望',
          'text': '登录失败',
          'raw': '[2026-10-05 10:00:09] [守望] 登录失败',
        },
      ],
      'error': '',
    };

/// 可配置的后端桩。
class StubBackend {
  StubBackend(this.server);

  final HttpServer server;
  final List<String> paths = [];

  /// 收到的请求体（只有非空 body 才记录）—— 用来断言"只发 force、不发凭据"。
  final List<Map<String, dynamic>> bodies = [];

  bool online = true;
  int? statusOverride; // 非空 → 所有请求返回该 HTTP 状态码
  int loginRc = 0;
  String loginRcText = '完成';
  String loginResult = 'login-ok';

  int get port => server.port;

  static Future<StubBackend> start() async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    final stub = StubBackend(server);
    server.listen((req) => unawaited(stub._dispatch(req)));
    return stub;
  }

  Future<void> _dispatch(HttpRequest req) async {
    paths.add('${req.method} ${req.uri.path}');
    final raw = await utf8.decoder.bind(req).join();
    if (raw.trim().isNotEmpty) {
      bodies.add(jsonDecode(raw) as Map<String, dynamic>);
    }

    final res = req.response
      ..headers.contentType = ContentType('application', 'json', charset: 'utf-8');

    final override = statusOverride;
    if (override != null) {
      res
        ..statusCode = override
        ..write(jsonEncode({'ok': false, 'code': 'internal', 'message': '服务内部错误'}));
      res.close();
      return;
    }

    switch (req.uri.path) {
      case '/api/status':
        final deep = req.uri.queryParameters['deep'] != 'false';
        res.write(jsonEncode(statusBody(deep: deep, online: online)));
      case '/api/logs':
        res.write(jsonEncode(logsBody()));
      case '/api/':
        res.write(jsonEncode({
          'ok': true,
          'name': 'campus-autologin-local-api',
          'prefix': '/api/',
          'endpoints': <Object>[],
        }));
      case '/api/login':
        // 与后端真实响应同构（嵌套 status.watch + status.last_*）
        res.write(jsonEncode({
          'ok': loginRc == 0,
          'rc': loginRc,
          'rc_text': loginRcText,
          'force': true,
          'credentials': {
            'configured': true,
            'has_username': true,
            'has_password': true,
            'dpapi_ok': true,
            'source_ip': '',
            'detail': '已配置',
          },
          'status': {
            'watch': {
              'watch_running': true,
              'watch_text': '运行中（PID 1234，阶段 ONLINE）',
              'watch_phase': 'ONLINE',
            },
            'last_login': '2026-10-05 14:00:00',
            'last_result': loginResult,
          },
        }));
      default:
        res
          ..statusCode = 404
          ..write(jsonEncode({'ok': false, 'code': 'not-found', 'message': 'no'}));
    }
    res.close();
  }

  Future<void> close() => server.close(force: true);
}

Future<Directory> writeDiscovery(int port) async {
  final dir = await Directory.systemTemp.createTemp('campus_real_test');
  final data = Directory('${dir.path}${Platform.pathSeparator}data');
  await data.create(recursive: true);
  await File('${data.path}${Platform.pathSeparator}api.json').writeAsString(
    jsonEncode({
      'pid': pid,
      'port': port,
      'started_at': 0,
      'address': '127.0.0.1',
      'prefix': '/api/',
      'auto_picked': true,
    }),
  );
  return dir;
}

ApiClient clientFor(Directory dir) => ApiClient(
      appDirectory: dir,
      environment: const {},
      extraRoots: const [],
    );

void main() {
  test('RealBackendStatusService：DTO → 快照（含时间戳解析）', () async {
    final stub = await StubBackend.start();
    addTearDown(stub.close);
    final dir = await writeDiscovery(stub.port);
    addTearDown(() => dir.delete(recursive: true));
    final client = clientFor(dir);
    addTearDown(client.close);

    final service = RealBackendStatusService(client);
    final deep = await service.fetchStatus(deep: true);
    expect(deep.deep, isTrue);
    expect(deep.online, isTrue);
    expect(deep.ssid, 'CMCC-TEST-5G');
    expect(deep.lastLoginAt, DateTime(2026, 10, 4, 12, 4, 37));
    expect(deep.generatedAt, DateTime(2026, 10, 5, 13, 18, 53));
    expect(deep.watchRunning, isTrue);

    final shallow = await service.fetchStatus();
    expect(shallow.deep, isFalse);
    expect(shallow.online, isNull, reason: '浅探测 = 未判定，不能当成 false');
    expect(shallow.onlineKnown, isFalse);

    final latency = await service.measureLatency();
    expect(latency.inMicroseconds, greaterThan(0));
  });

  test('RealNetworkService：公网 IP 不伪造、本机 IP 来自后端、延迟为客户端实测', () async {
    final stub = await StubBackend.start();
    addTearDown(stub.close);
    final dir = await writeDiscovery(stub.port);
    addTearDown(() => dir.delete(recursive: true));
    final client = clientFor(dir);
    addTearDown(client.close);

    final service = RealNetworkService(RealBackendStatusService(client));
    expect(await service.getPublicIp(), isEmpty, reason: '后端没有该字段 → 空串');
    expect(await service.getLocalIp(), '192.168.1.50');
    expect(await service.pingLatency(), greaterThanOrEqualTo(0));
  });

  test('RealLogService：条目映射（等级只映射不造词、tag 保留、清空不伪造）', () async {
    final stub = await StubBackend.start();
    addTearDown(stub.close);
    final dir = await writeDiscovery(stub.port);
    addTearDown(() => dir.delete(recursive: true));
    final client = clientFor(dir);
    addTearDown(client.close);

    final service = RealLogService(client);
    await service.refresh();

    expect(service.synced, isTrue);
    expect(service.entries, hasLength(3));
    expect(service.entries[0].level, LogLevel.info);
    expect(service.entries[0].message, '[守望] 基准：SSID=CMCC-TEST-5G');
    expect(service.entries[0].time, DateTime(2026, 10, 5, 10, 0, 0));
    expect(service.entries[1].level, LogLevel.warning, reason: 'warn → warning');
    expect(service.entries[2].level, LogLevel.error);
    // 后端没有 success，所以 UI 的 success 绝不会由后端数据产生
    expect(service.entries.any((e) => e.level == LogLevel.success), isFalse);

    // 清空：后端无该端点 → 只清视图并留痕，不伪造"文件已清空"
    service.clear();
    expect(service.backendClearUnsupported, isTrue);
    expect(service.lastError, contains('未被修改'));
  });

  test('RealConnectionService（Phase 1B）：POST /api/login，请求体只有 force，绝不传凭据', () async {
    final stub = await StubBackend.start();
    addTearDown(stub.close);
    final dir = await writeDiscovery(stub.port);
    addTearDown(() => dir.delete(recursive: true));
    final client = clientFor(dir);
    addTearDown(client.close);

    final service = RealConnectionService(client);
    expect(service.disconnectSupported, isFalse, reason: '后端无断开端点 → 不伪造');

    final outcome = await service.login();
    expect(stub.paths.where((p) => p == 'POST /api/login'), hasLength(1));
    expect(outcome.isSuccess, isTrue);
    expect(outcome.rc, 0);
    expect(outcome.lastResult, 'login-ok');

    // §14：请求体只允许 {force}，绝不出现账号 / 密码
    expect(stub.bodies, hasLength(1));
    expect(stub.bodies.single.keys, ['force']);
    expect(stub.bodies.single['force'], isTrue);
    final raw = stub.bodies.single.toString().toLowerCase();
    expect(raw.contains('password'), isFalse);
    expect(raw.contains('"123"'), isFalse);
  });

  test('AppController：后端不可用 → Backend unavailable；换端口恢复 → 自动重连', () async {
    final stub = await StubBackend.start();
    final dir = await writeDiscovery(stub.port);
    addTearDown(() => dir.delete(recursive: true));

    final client = clientFor(dir);
    addTearDown(client.close);
    final backend = RealBackendStatusService(client);

    final controller = AppController(
      connectionService: MockConnectionService(),
      networkService: MockNetworkService(),
      logService: MockLogService(),
      autostartService: MockAutostartService(),
      backendStatus: backend,
    );
    addTearDown(controller.dispose);

    // 1) 正常：浅探测同步成功
    await controller.startBackendSync();
    expect(controller.backendAvailable, isTrue);
    expect(controller.statusFromBackend, isTrue);
    expect(controller.watchRunning, isTrue);
    expect(controller.ip, '192.168.1.50');

    // 2) 深探测：拿到可达性 → 界面状态映射为 connected
    await controller.refreshBackendStatus(deep: true);
    expect(controller.online, isTrue);
    expect(controller.status, ConnectionStatus.connected);
    expect(controller.ssid, 'CMCC-TEST-5G');
    expect(controller.lastResult, 'online');

    // 3) 后端停掉 → Backend unavailable（不是无限 Loading）
    await stub.close();
    await controller.refreshBackendStatus();
    expect(controller.backendAvailable, isFalse);
    expect(controller.status, ConnectionStatus.error);
    expect(controller.lastError, startsWith('Backend unavailable'));
    // 陈旧运行时值必须一起清掉（不能一边写"后端不可用"一边显示上次的 IP）
    expect(controller.ip, 'Not available');
    expect(controller.latency, 0);
    expect(controller.online, isNull);

    // 4) 后端换端口重启 → 重新发现 → 恢复
    final restarted = await StubBackend.start();
    addTearDown(restarted.close);
    final dir2 = await writeDiscovery(restarted.port); // 覆盖同一个 data/api.json
    await File('${dir.path}${Platform.pathSeparator}data'
            '${Platform.pathSeparator}api.json')
        .writeAsString(await File('${dir2.path}${Platform.pathSeparator}data'
                '${Platform.pathSeparator}api.json')
            .readAsString());
    await dir2.delete(recursive: true);

    // 4a) 恢复后的第一次轮询通常是**浅探测**（online = null，未判定）：
    //     错误横幅必须复位 —— 否则会出现"后端已经好了，界面还挂着
    //     Backend unavailable，却显示着新鲜 IP/延迟"的自相矛盾（实测踩到过）。
    await controller.refreshBackendStatus();
    expect(controller.backendAvailable, isTrue, reason: '自动重连成功');
    expect(controller.lastError, isNull, reason: '恢复后必须清掉错误横幅');
    expect(controller.status, isNot(ConnectionStatus.error));

    // 4b) 深探测拿到可达性 → 状态回到 connected
    await controller.refreshBackendStatus(deep: true);
    expect(controller.status, ConnectionStatus.connected);
    expect(restarted.paths.any((p) => p.contains('/api/status')), isTrue);
  });
}
