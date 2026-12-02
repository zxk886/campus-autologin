/// UI 层：Dashboard 上点 Connect 的真实链路（widget 测试）。
///
/// ⚠ **必须单独一个文件**：只要文件里出现 `testWidgets`，整个 isolate 就会启用
/// `TestWidgetsFlutterBinding`，而它会把**所有** `HttpClient` 请求拦成 400
/// （官方警告原文："all HTTP requests will return status code 400"）。
/// 实测踩到：把 testWidgets 混进 `login_api_test.dart` 后，那个文件里
/// **所有** `test()` 一起变红 —— 报的都是 "Server error — 后端返回 HTTP 400"。
/// 所以"需要真实本地 HTTP"的用例只能待在自己的（widget-only）文件里，
/// 并在 `runAsync` 内用 `HttpOverrides.global = null` 关掉拦截。
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:campus_net/app/theme/app_theme.dart';
import 'package:campus_net/core/models/credential.dart';
import 'package:campus_net/data/api/api_client.dart';
import 'package:campus_net/data/services/mock_autostart_service.dart';
import 'package:campus_net/data/services/mock_network_service.dart';
import 'package:campus_net/data/services/real_backend_status_service.dart';
import 'package:campus_net/data/services/real_connection_service.dart';
import 'package:campus_net/data/services/real_log_service.dart';
import 'package:campus_net/presentation/controllers/app_controller.dart';
import 'package:campus_net/presentation/pages/dashboard/dashboard_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';

const Credential kCred = Credential(
  school: '测试学校',
  account: 'student01',
  password: 'not-used-by-backend',
  autoLogin: false,
);

Map<String, dynamic> _statusBody({required bool deep}) => {
      'ok': true,
      'network': {
        'wifi': deep ? 'connected' : '',
        'ssid': deep ? 'CMCC-TEST-5G' : '未检测',
        'ip': '192.168.1.50',
        'dns': deep ? '通' : '未测',
        'https': deep ? '通' : '未测',
        'online': deep ? true : null,
        'verdict': deep ? 'online' : '',
        'detail': deep ? '公网可达' : '',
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

/// 最小桩：只服务本文件用到的三个端点。
class UiStub {
  UiStub(this.server);

  final HttpServer server;
  final List<String> paths = [];
  Duration loginDelay = const Duration(milliseconds: 400);

  int get port => server.port;
  int get loginCount => paths.where((p) => p == 'POST /api/login').length;

  static Future<UiStub> start() async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    final stub = UiStub(server);
    server.listen((r) => unawaited(stub._dispatch(r)));
    return stub;
  }

  Future<void> _dispatch(HttpRequest req) async {
    paths.add('${req.method} ${req.uri.path}');
    await utf8.decoder.bind(req).join(); // 吃掉 body
    final res = req.response
      ..headers.contentType = ContentType('application', 'json', charset: 'utf-8');

    switch (req.uri.path) {
      case '/api/':
        // 自述端点（后端 `GET /api/`）：发现 ≠ 已连接 —— 客户端发现后要先用
        // name/prefix 握手（2026-10-06 discovery 加固）。
        res.write(jsonEncode({
          'ok': true,
          'name': 'campus-autologin-local-api',
          'prefix': '/api/',
          'endpoints': <Object>[],
        }));
      case '/api/login':
        await Future<void>.delayed(loginDelay);
        res.write(jsonEncode({
          'ok': true,
          'rc': 0,
          'rc_text': '完成',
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
              'watch_text': '运行中',
              'watch_phase': 'ONLINE',
            },
            'last_login': '2026-10-05 14:34:57',
            'last_result': 'login-ok',
          },
        }));
      case '/api/status':
        res.write(jsonEncode(
          _statusBody(deep: req.uri.queryParameters['deep'] != 'false'),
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

Future<Directory> _writeDiscovery(int port) async {
  final dir = await Directory.systemTemp.createTemp('campus_login_ui_test');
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
  testWidgets(
    '§17/§13：点一次 Connect = 1 次 POST；Authenticating 期间再点无效；成功后显示 Not supported',
    timeout: const Timeout(Duration(seconds: 60)),
    (tester) async {
      late UiStub stub;
      late Directory dir;
      late ApiClient client;
      late AppController controller;

      await tester.runAsync(() async {
        // 关掉 TestWidgetsFlutterBinding 的 HttpClient 拦截，让真实本地 HTTP 可跑
        HttpOverrides.global = null;
        stub = await UiStub.start();
        dir = await _writeDiscovery(stub.port);
        client = ApiClient(
          appDirectory: dir,
          environment: const {},
          extraRoots: const [],
        );
        final connection = RealConnectionService(client);
        controller = AppController(
          connectionService: connection,
          networkService: MockNetworkService(),
          logService: RealLogService(client),
          autostartService: MockAutostartService(),
          backendStatus: RealBackendStatusService(client),
          loginApi: connection,
          // ⚠ 必须给初始凭据：首页 Connect 的 onConnect 在
          // `controller.credential == null` 时会**跳转到连接页**而不是发起认证
          // （实测踩到：没有它，点按钮后按钮文案不变，用例报 "Connecting… 找到 0 个"）。
          initialCredential: kCred,
        );
      });

      tester.view.physicalSize = const Size(800, 600);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      final harness = ChangeNotifierProvider<AppController>.value(
        value: controller,
        child: MaterialApp(
          theme: buildTheme(dark: true),
          home: Scaffold(
            backgroundColor: Colors.transparent,
            body: const DashboardPage(),
          ),
        ),
      );
      await tester.pumpWidget(harness);
      expect(find.text('Connect'), findsOneWidget);

      // ⚠ FakeAsync 与真实 IO 必须**交替**推进：
      //   · `runAsync` 让真实事件循环转起来（地址发现读文件、TCP、HTTP 响应）；
      //   · `pump` 把落在假区里的回调/微任务放出来。
      // 实测：只 runAsync 不 pump（或反之）→ POST 永远到不了桩（loginCount=0），
      // 因为链路是"发现文件 → 连后端 → 发请求 → 读响应"多段真实 IO。
      Future<void> drive() async {
        await tester.runAsync(
          () => Future<void>.delayed(const Duration(milliseconds: 50)),
        );
        await tester.pump();
      }

      Future<void> waitFor(bool Function() cond, String reason) async {
        for (var i = 0; i < 60; i++) {
          if (cond()) return;
          await drive();
        }
        fail(reason);
      }

      // ① 第一次点击 → 马上进入 Authenticating（加载态按钮 + 禁用）
      await tester.tap(find.text('Connect'));
      await tester.pump();
      expect(find.text('Connecting…'), findsOneWidget, reason: '认证中必须显示加载态');
      expect(controller.loginInFlight, isTrue);

      // ② 认证中再点一次：按钮 onPressed=null（禁用）→ 不得产生第二次请求
      await tester.tap(find.byType(FilledButton).first, warnIfMissed: false);
      await tester.pump();

      // ③ 推进到认证真正完成
      await waitFor(() => !controller.loginInFlight, '认证未在超时内完成');

      expect(stub.loginCount, 1, reason: '§17：1 click = 1 request');

      // ④ 成功后：后端无断开端点 → 按钮显示 Not supported（不伪造 Disconnect）
      await waitFor(() => find.text('Not supported').evaluate().isNotEmpty,
          '§13：后端无断开端点，界面应显示 Not supported');

      // 收尾：先卸载 widget 树，再 dispose（取消轮询 Timer）+ 清临时目录
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.runAsync(() async {
        controller.dispose();
        client.close();
        await stub.close();
        for (var attempt = 0; attempt < 6; attempt++) {
          try {
            await dir.delete(recursive: true);
            return;
          } on FileSystemException {
            await Future<void>.delayed(const Duration(milliseconds: 60));
          }
        }
      });
    },
  );
}
