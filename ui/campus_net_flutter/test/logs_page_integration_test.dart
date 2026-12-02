/// 日志页真实闭环（确定性 widget 测试）。
///
/// 为什么要它：真机 smoke 只能目视 Dashboard，而"日志页显示的是**后端真实日志**"
/// 这件事必须是可判定的 —— 这里用本地桩后端 + 真实 `RealLogService` +
/// 真实 `AppController`，直接断言页面渲染出的条目就是后端返回的那几条。
library;

import 'dart:convert';
import 'dart:io';

import 'package:campus_net/app/theme/app_theme.dart';
import 'package:campus_net/data/api/api_client.dart';
import 'package:campus_net/data/services/mock_autostart_service.dart';
import 'package:campus_net/data/services/mock_connection_service.dart';
import 'package:campus_net/data/services/mock_network_service.dart';
import 'package:campus_net/data/services/real_backend_status_service.dart';
import 'package:campus_net/data/services/real_log_service.dart';
import 'package:campus_net/presentation/controllers/app_controller.dart';
import 'package:campus_net/presentation/pages/logs/logs_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';

Map<String, dynamic> _statusBody() => {
      'ok': true,
      'network': {
        'wifi': 'connected',
        'ssid': 'CMCC-TEST-5G',
        'ip': '192.168.1.50',
        'dns': '通',
        'https': '通',
        'online': true,
        'verdict': 'online',
        'detail': '公网可达',
        'wifi_text': '已连接',
        'gateway': '192.168.1.1',
        'gateway_text': '192.168.1.1',
      },
      'portal': {
        'portal': 'online',
        'portal_text': '已在线（免认证）',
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
        'last_login': '2026-10-04 12:04:37',
        'last_login_at': '2026-10-04 12:04:37',
        'login_count': 16,
        'last_result': 'online',
        'last_result_text': '已在线，脚本没动手',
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
      'meta': {'deep': true, 'generated_at': '2026-10-05 13:18:53', 'source_ip': ''},
    };

Map<String, dynamic> _logsBody() => {
      'ok': true,
      'which': 'main',
      'lines': 2,
      'omitted': 0,
      'truncated': false,
      'text': '后端真实日志',
      'entries': [
        {
          'ts': '2026-10-05 10:00:00',
          'level': 'info',
          'tag': '守望',
          'text': '基准：SSID=CMCC-TEST-5G IP=192.168.1.50',
          'raw': '[2026-10-05 10:00:00] [守望] 基准：SSID=CMCC-TEST-5G IP=192.168.1.50',
        },
        {
          'ts': '2026-10-05 10:00:05',
          'level': 'error',
          'tag': '',
          'text': '登录失败：账号或密码错误',
          'raw': '[2026-10-05 10:00:05] 登录失败：账号或密码错误',
        },
      ],
      'error': '',
    };

Future<HttpServer> _startStub() async {
  final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
  server.listen((req) {
    req.response
      ..statusCode = 200
      ..headers.contentType = ContentType('application', 'json', charset: 'utf-8');
    if (req.uri.path == '/api/logs') {
      req.response.write(jsonEncode(_logsBody()));
    } else if (req.uri.path == '/api/status') {
      req.response.write(jsonEncode(_statusBody()));
    } else {
      req.response.write(jsonEncode({'ok': true, 'name': 'campus-autologin-local-api', 'prefix': '/api/'}));
    }
    req.response.close();
  });
  return server;
}

Future<Directory> _writeDiscovery(int port) async {
  final dir = await Directory.systemTemp.createTemp('campus_logs_test');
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

Widget _host(AppController c, Widget page) =>
    ChangeNotifierProvider<AppController>.value(
      value: c,
      child: MaterialApp(
        theme: buildTheme(dark: true),
        home: Scaffold(backgroundColor: Colors.transparent, body: page),
      ),
    );

void main() {
  // ⚠ 两个坑（都实测踩过，别再踩）：
  // 1. `testWidgets` 跑在 FakeAsync 里 —— 直接 `await` **真实 IO**
  //    （HttpServer.bind / 写文件 / HTTP 请求）永远不完成，用例会一直挂到超时。
  //    所有真实 IO 必须放进 `tester.runAsync()`。
  // 2. 控制器带后端轮询 Timer → 不能用 `pumpAndSettle()`（它会等定时器排空），
  //    并且**收尾必须 dispose**，否则测试会因"仍有 Timer 未取消"而红。
  // 超时参数只是为了把"挂"限制成 45 秒，不改任何业务逻辑。
  testWidgets(
    '日志页渲染的是后端真实日志（RealLogService 全链路）',
    timeout: const Timeout(Duration(seconds: 45)),
    (tester) async {
      late HttpServer server;
      late Directory dir;
      late ApiClient client;
      late AppController controller;

      await tester.runAsync(() async {
        // ⚠ 坑 3：`TestWidgetsFlutterBinding` 默认把 HttpClient 全部拦掉并返回
        // 400（官方警告原文见运行输出）——即使是本地 127.0.0.1 桩也发不出去。
        // 这里在 runAsync 内关掉该拦截，让"真实 HttpClient + 真实 socket"这条
        // 链路被测到（这正是本用例存在的意义）；只在本次测试内生效。
        HttpOverrides.global = null;

        server = await _startStub();
        dir = await _writeDiscovery(server.port);
        client = ApiClient(
          appDirectory: dir,
          environment: const {},
          extraRoots: const [],
        );
        controller = AppController(
          connectionService: MockConnectionService(),
          networkService: MockNetworkService(),
          logService: RealLogService(client), // ← 真实日志服务
          autostartService: MockAutostartService(),
          backendStatus: RealBackendStatusService(client),
        );
        await controller.startBackendSync();
      });

      expect(controller.logs, isNotEmpty, reason: '日志应已从后端拉到');

      tester.view.physicalSize = const Size(800, 600);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      await tester.pumpWidget(_host(controller, const LogsPage()));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));

      // 页面渲染出的就是后端 entries[] 里的内容（不是 Mock、不是本地事件）
      expect(find.textContaining('基准：SSID=CMCC-TEST-5G'), findsWidgets);
      expect(find.textContaining('登录失败：账号或密码错误'), findsWidgets);

      // 收尾：先卸载 widget 树，再 dispose 控制器（取消轮询 Timer），最后关服务
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.runAsync(() async {
        controller.dispose();
        await server.close(force: true);
        await dir.delete(recursive: true);
        client.close();
      });
    },
  );

  testWidgets(
    '"清空日志视图"如实说明：只清界面视图，后端文件不动（不伪造删除）',
    timeout: const Timeout(Duration(seconds: 45)),
    (tester) async {
      late HttpServer server;
      late Directory dir;
      late ApiClient client;
      late AppController controller;

      await tester.runAsync(() async {
        HttpOverrides.global = null;
        server = await _startStub();
        dir = await _writeDiscovery(server.port);
        client = ApiClient(
          appDirectory: dir,
          environment: const {},
          extraRoots: const [],
        );
        controller = AppController(
          connectionService: MockConnectionService(),
          networkService: MockNetworkService(),
          logService: RealLogService(client),
          autostartService: MockAutostartService(),
          backendStatus: RealBackendStatusService(client),
        );
        await controller.startBackendSync();
      });

      expect(controller.logs, isNotEmpty);

      tester.view.physicalSize = const Size(800, 600);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      await tester.pumpWidget(_host(controller, const LogsPage()));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));

      // 打开工具菜单 → 清空日志视图 → 弹窗文案必须先说清楚"后端文件不会被删"
      // ⚠ 菜单项与弹窗标题都带"视图"（V4 收口）：后端没有清空接口，
      //   文件不会被删 —— 名字里就得说清楚，否则是另一种"假能力"。
      await tester.tap(find.byTooltip('日志操作'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 250));
      await tester.tap(find.text('清空日志视图'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 250));
      expect(find.textContaining('data/autologin.log 不会被修改'), findsOneWidget);

      await tester.tap(find.widgetWithText(FilledButton, '清空'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 250));

      // 结果提示同样如实（后端不支持清空 → 只清了视图）
      expect(find.textContaining('后端文件未被修改'), findsOneWidget);
      expect(controller.logs, isEmpty, reason: '界面视图确实清了');

      await tester.pumpWidget(const SizedBox.shrink());
      await tester.runAsync(() async {
        controller.dispose();
        await server.close(force: true);
        await dir.delete(recursive: true);
        client.close();
      });
    },
  );
}
