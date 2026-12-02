/// Phase 1B：`POST /api/login` 接入测试。
///
/// 覆盖任务书 §15–§19 的全部要点：请求形状（只发 `force`）、五种结果词、
/// **HTTP 200 ≠ 认证成功**、防重复（1 click = 1 request）、超时、
/// 连接错误、畸形 JSON、畸形 LoginResponse、以及 login → status 闭环。
///
/// 全部使用本地 `HttpServer` 桩：**不接触真实校园网、不触发真实认证**。
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:campus_net/core/models/connection_status.dart';
import 'package:campus_net/core/models/credential.dart';
import 'package:campus_net/core/models/login_outcome.dart';
import 'package:campus_net/data/api/api_client.dart';
import 'package:campus_net/data/services/mock_autostart_service.dart';
import 'package:campus_net/data/services/mock_network_service.dart';
import 'package:campus_net/data/services/real_backend_status_service.dart';
import 'package:campus_net/data/services/real_connection_service.dart';
import 'package:campus_net/data/services/real_log_service.dart';
import 'package:campus_net/presentation/controllers/app_controller.dart';
import 'package:flutter_test/flutter_test.dart';

const Credential kCred = Credential(
  school: '测试学校',
  account: 'student01',
  password: 'not-used-by-backend',
  autoLogin: false,
);

/// `/api/status` 响应（键集与真实样本一致）。
///
/// ⚠ 浅探测下 `online` 必须是 `null`（后端真实行为）：否则"跳过后 status 刷新"
/// 这类断言会因为浅探测兜出 false 而失真。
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
        'portal_text': '—',
        'portal_base': '',
        'portal_has_params': false,
      },
      'service': {
        'db_ok': true,
        'db_path': r'E:\test\data\campus.db',
        'db_events': 1,
        'db_text': '正常',
        'autostart_mode': 'task',
        'autostart_ok': true,
        'autostart_text': '计划任务',
        'last_login': '2026-10-05 14:00:00',
        'last_login_at': '2026-10-05 14:00:00',
        'login_count': 17,
        'last_result': 'login-ok',
        'last_result_text': '脚本自动认证成功',
        'last_error': '',
        'ocr_ok': true,
        'ocr_text': '可用',
        'ocr_detail': 'ddddocr',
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

/// 登录桩：可配置 `rc` / `rc_text` / `last_result`，可延迟、可畸形。
class LoginStub {
  LoginStub(this.server);

  final HttpServer server;
  final List<String> paths = [];
  final List<Map<String, dynamic>> bodies = [];

  int rc = 0;
  String rcText = '完成';
  String lastResult = 'login-ok';
  Duration loginDelay = Duration.zero;
  bool loginReturnsNonJson = false;
  bool loginMissingStatus = false;
  bool statusOnline = true;

  int get port => server.port;

  static Future<LoginStub> start() async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    final stub = LoginStub(server);
    server.listen((r) => unawaited(stub._dispatch(r)));
    return stub;
  }

  /// 某条路径第一次被请求的位置（**按前缀匹配、忽略 query**，找不到返回 -1）。
  ///
  /// 为什么要忽略 query：`paths` 里记录的是 `GET /api/logs?lines=800` 这种带
  /// query 的行，用精确相等去查会永远查不到（实测踩过：断言恒为 -1）。
  int indexOf(String methodPath) {
    for (var i = 0; i < paths.length; i++) {
      if (paths[i] == methodPath || paths[i].startsWith('$methodPath?')) return i;
    }
    return -1;
  }

  Future<void> _dispatch(HttpRequest req) async {
    // 带上 query：断言"认证后是否发了深探测"要看 deep=true / deep=false
    paths.add(
      '${req.method} ${req.uri.path}'
      '${req.uri.query.isEmpty ? '' : '?${req.uri.query}'}',
    );
    final raw = await utf8.decoder.bind(req).join();
    if (raw.trim().isNotEmpty) {
      bodies.add(jsonDecode(raw) as Map<String, dynamic>);
    }

    final res = req.response
      ..headers.contentType = ContentType('application', 'json', charset: 'utf-8');

    switch (req.uri.path) {
      case '/api/':
        // 自述端点（后端 `GET /api/`）：发现 ≠ 已连接 —— 客户端发现后要先握手
        // 校验 name/prefix（2026-10-06 discovery 加固）。认证闭环用例里
        // 认证成功后会回读状态，那条路径要经过握手。
        res.write(jsonEncode({
          'ok': true,
          'name': 'campus-autologin-local-api',
          'prefix': '/api/',
          'endpoints': <Object>[],
        }));
      case '/api/login':
        if (loginDelay > Duration.zero) {
          await Future<void>.delayed(loginDelay);
        }
        if (loginReturnsNonJson) {
          res.write('这不是 JSON');
          break;
        }
        final body = <String, dynamic>{
          'ok': rc == 0,
          'rc': rc,
          'rc_text': rcText,
          'force': true,
          'credentials': {
            'configured': true,
            'has_username': true,
            'has_password': true,
            'dpapi_ok': true,
            'source_ip': '',
            'detail': '已配置',
          },
        };
        if (!loginMissingStatus) {
          body['status'] = {
            'watch': {
              'watch_running': true,
              'watch_text': '运行中（PID 1234，阶段 ONLINE）',
              'watch_phase': 'ONLINE',
            },
            'last_login': '2026-10-05 14:00:00',
            'last_result': lastResult,
          };
        }
        res.write(jsonEncode(body));
      case '/api/status':
        res.write(jsonEncode(
          statusBody(
            deep: req.uri.queryParameters['deep'] != 'false',
            online: statusOnline,
          ),
        ));
      case '/api/logs':
        res.write(jsonEncode({
          'ok': true,
          'which': 'main',
          'lines': 0,
          'omitted': 0,
          'truncated': false,
          'text': '',
          'entries': <Object>[],
          'error': '',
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
  final dir = await Directory.systemTemp.createTemp('campus_login_test');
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

/// 一次测试的完整装配：桩后端 + 真实服务 + 控制器。
class Harness {
  Harness(this.stub, this.dir, this.client, this.controller, this.connection);

  final LoginStub stub;
  final Directory dir;
  final ApiClient client;
  final AppController controller;
  final RealConnectionService connection;

  static Future<Harness> start({
    Duration loginTimeout = const Duration(seconds: 5),
  }) async {
    final stub = await LoginStub.start();
    final dir = await writeDiscovery(stub.port);
    final client = ApiClient(
      appDirectory: dir,
      environment: const {},
      extraRoots: const [],
    );
    final connection = RealConnectionService(client, loginTimeout: loginTimeout);
    final controller = AppController(
      connectionService: connection,
      networkService: MockNetworkService(),
      logService: RealLogService(client),
      autostartService: MockAutostartService(),
      backendStatus: RealBackendStatusService(client),
      loginApi: connection,
    );
    return Harness(stub, dir, client, controller, connection);
  }

  Future<void> dispose() async {
    controller.dispose();
    client.close();
    await stub.close();
    // 临时目录清理要容错重试：认证成功/失败后还有个**后台**状态刷新在跑，
    // 它可能正读着目录里的 data/api.json —— Windows 不允许删除被占用的文件
    // （实测报 PathAccessException errno=32）。重试几次即可，清不掉也不影响结论。
    for (var attempt = 0; attempt < 6; attempt++) {
      try {
        await dir.delete(recursive: true);
        return;
      } on FileSystemException {
        await Future<void>.delayed(const Duration(milliseconds: 60));
      }
    }
  }
}

/// 轮询等待条件成立（异步刷新是后台跑的，断言前要等它落地）。
Future<void> waitUntil(
  bool Function() condition, {
  Duration timeout = const Duration(seconds: 5),
  String reason = '条件未在超时内成立',
}) async {
  final deadline = DateTime.now().add(timeout);
  while (DateTime.now().isBefore(deadline)) {
    if (condition()) return;
    await Future<void>.delayed(const Duration(milliseconds: 20));
  }
  fail(reason);
}

void main() {
  group('请求形状（§15.1 / §14）', () {
    test('1 次 Connect = 1 次 POST，请求体只有 force，绝不带凭据', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);

      await h.controller.connect(kCred);

      expect(h.stub.paths.where((p) => p == 'POST /api/login'), hasLength(1));
      expect(h.stub.bodies, hasLength(1));
      expect(h.stub.bodies.single.keys, ['force']);
      expect(h.stub.bodies.single['force'], isTrue);

      final raw = h.stub.bodies.single.toString().toLowerCase();
      expect(raw.contains('password'), isFalse);
      expect(raw.contains('student01'), isFalse);
      expect(raw.contains(kCred.password.toLowerCase()), isFalse);
    });
  });

  group('结果词 → UI 结局（§11 / §15.2–15.6 / §16）', () {
    final cases = <({
      String word,
      int rc,
      String rcText,
      LoginOutcomeKind kind,
      ConnectionStatus status,
    })>[
      (
        word: 'login-ok',
        rc: 0,
        rcText: '完成',
        kind: LoginOutcomeKind.success,
        status: ConnectionStatus.connected,
      ),
      (
        word: 'online',
        rc: 0,
        rcText: '完成',
        kind: LoginOutcomeKind.success,
        status: ConnectionStatus.connected,
      ),
      (
        word: 'failed',
        rc: 3,
        rcText: '未完成',
        kind: LoginOutcomeKind.failed,
        status: ConnectionStatus.error,
      ),
      (
        word: 'skipped',
        rc: 4,
        rcText: '本轮跳过（没有重复提交）',
        kind: LoginOutcomeKind.skipped,
        status: ConnectionStatus.error,
      ),
      (
        word: 'takeover-need',
        rc: 3,
        rcText: '未完成',
        kind: LoginOutcomeKind.takeoverNeeded,
        status: ConnectionStatus.error,
      ),
      (
        word: 'unconfirmed',
        rc: 0, // ⚠ 后端刻意把 unconfirmed 映射为 RC_OK
        rcText: '完成',
        kind: LoginOutcomeKind.unconfirmed,
        status: ConnectionStatus.error,
      ),
    ];

    for (final c in cases) {
      test('HTTP 200 + ${c.word}（rc=${c.rc}）→ ${c.kind.name}', () async {
        final h = await Harness.start();
        addTearDown(h.dispose);
        h.stub
          ..rc = c.rc
          ..rcText = c.rcText
          ..lastResult = c.word;

        await h.controller.connect(kCred);

        // 结果词原样保留（UI 不造词）
        expect(h.controller.lastLoginResult, c.word);
        expect(h.controller.status, c.status);

        // §16：HTTP 200 且 rc != 0（或结果词非成功）时**绝不能**显示 Connected
        if (c.kind != LoginOutcomeKind.success) {
          expect(h.controller.status, isNot(ConnectionStatus.connected),
              reason: 'HTTP 200 不是认证成功：必须按 rc/结果词判定');
          expect(h.controller.lastError, isNotNull);
          expect(h.controller.lastError, contains(c.rcText),
              reason: '文案必须来自后端的 rc_text，不能自己编');
        }
      });
    }

    test('结果词缺失时回落到 rc 语义（rc=3 → failed）', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);
      h.stub
        ..rc = 3
        ..rcText = '未完成'
        ..lastResult = '';

      await h.controller.connect(kCred);

      expect(h.controller.status, ConnectionStatus.error);
      expect(h.controller.lastError, contains('未完成'));
    });
  });

  group('防重复（§17）', () {
    test('Authenticating 期间再点一次不再发请求（1 click = 1 request）', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);
      h.stub.loginDelay = const Duration(milliseconds: 200);

      final first = h.controller.connect(kCred);
      // 立刻第二次（此时第一次仍在 Authenticating）
      final second = h.controller.connect(kCred);
      await Future.wait<void>([first, second]);

      expect(h.stub.paths.where((p) => p == 'POST /api/login'), hasLength(1),
          reason: '第二次点击必须被拦掉');
      expect(h.controller.loginInFlight, isFalse);
      expect(h.controller.status, ConnectionStatus.connected);
    });
  });

  group('错误分类（§9 / §15.7–15.10）', () {
    test('超时 → Request timeout，且按钮恢复可用', () async {
      final h = await Harness.start(loginTimeout: const Duration(milliseconds: 100));
      addTearDown(h.dispose);
      h.stub.loginDelay = const Duration(milliseconds: 400);

      await h.controller.connect(kCred);

      expect(h.controller.status, ConnectionStatus.error);
      expect(h.controller.lastError, startsWith('Request timeout'));
      expect(h.controller.loginInFlight, isFalse, reason: '按钮必须恢复可用');
    });

    test('后端不可达 → Backend unavailable', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);
      await h.stub.close(); // 关掉后端

      await h.controller.connect(kCred);

      expect(h.controller.status, ConnectionStatus.error);
      expect(h.controller.lastError, startsWith('Backend unavailable'));
      expect(h.controller.loginInFlight, isFalse);
    });

    test('畸形 JSON → Invalid response', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);
      h.stub.loginReturnsNonJson = true;

      await h.controller.connect(kCred);

      expect(h.controller.lastError, startsWith('Invalid response'));
      expect(h.controller.status, isNot(ConnectionStatus.connected));
    });

    test('畸形 LoginResponse（缺 status.watch）→ Invalid response', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);
      h.stub.loginMissingStatus = true;

      await h.controller.connect(kCred);

      expect(h.controller.lastError, startsWith('Invalid response'));
      expect(h.controller.status, isNot(ConnectionStatus.connected));
    });
  });

  group('login → status 闭环（§10 / §19）', () {
    test('认证成功后自动 GET /api/status，Dashboard 以真实状态为准', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);

      await h.controller.connect(kCred);

      // 闭环顺序：先 POST /api/login，之后才有 GET /api/status
      final loginAt = h.stub.indexOf('POST /api/login');
      expect(loginAt, greaterThanOrEqualTo(0), reason: '必须真的发过 POST /api/login');
      final statusAfter = h.stub.paths
          .skip(loginAt + 1)
          .where((p) => p.startsWith('GET /api/status'));
      expect(statusAfter, isNotEmpty, reason: '认证后必须重新拉一次 status');

      // 深探测落地后：online=true、SSID 与 IP 来自后端（不是本地猜测）
      //
      // ⚠ 等待条件必须落到**深探测的产物**（SSID/IP 来自 `GET /api/status`）：
      //   `online` 在认证成功那一刻就由登录结果置真
      //   （`app_controller.dart` 的 `LoginOutcomeKind.success` 分支），
      //   只等 `online == true` 会在发现链路多一次握手往返（2026-10-06
      //   discovery 加固后 `fetchStatus` 先 `GET /api/` 握手）时抢跑，
      //   拿到 "online 已成真但 SSID 还没落地" 的中间态而误红。
      await waitUntil(() => h.controller.online == true);
      await waitUntil(
        () =>
            h.controller.ssid == 'CMCC-TEST-5G' &&
            h.controller.ip == '192.168.1.50',
        reason: '认证后的深探测未在超时内落地（SSID/IP 仍为空）',
      );
      expect(h.controller.status, ConnectionStatus.connected);
      expect(h.controller.ssid, 'CMCC-TEST-5G');
      expect(h.controller.ip, '192.168.1.50');

      // 顺带刷一次日志（让 Logs 页及时显示本次认证）
      expect(h.stub.indexOf('GET /api/logs'), greaterThan(loginAt));
    });

    test('认证失败不触发深探测（不给用户多等几秒），文案保持后端原话', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);
      h.stub
        ..rc = 3
        ..rcText = '未完成'
        ..lastResult = 'failed';

      await h.controller.connect(kCred);

      // 只允许浅探测（deep=false）用于更新 IP/守望，不允许深探测
      final deepAfterLogin = h.stub.paths
          .skip(h.stub.indexOf('POST /api/login') + 1)
          .where((p) => p.endsWith('deep=true'));
      expect(deepAfterLogin, isEmpty);
      expect(h.controller.lastError, contains('未完成'));
    });
  });

}
