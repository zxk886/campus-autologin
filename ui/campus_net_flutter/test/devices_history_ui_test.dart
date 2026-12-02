/// Phase 3：Devices / History 页面**渲染真实性** widget 测试（单独一个文件：
/// 文件里出现 `testWidgets` 会启用 `TestWidgetsFlutterBinding`，它拦截 HttpClient）。
///
/// 关键断言：
/// - Devices 页显示后端真值（SSID / IP / 网关 / DNS）+ 明确「暂未获取」（公网 IP / MAC）；
/// - History 页显示后端**只读汇总** + `GET /api/history` 的**真实台账**
///   （V4 起完整历史已接通），并且**不渲染任何示例记录**（不制造伪历史）。
library;

import 'dart:convert';
import 'dart:io';

import 'package:campus_net/app/theme/app_theme.dart';
import 'package:campus_net/data/api/api_client.dart';
import 'package:campus_net/data/services/mock_autostart_service.dart';
import 'package:campus_net/data/services/mock_connection_service.dart';
import 'package:campus_net/data/services/mock_log_service.dart';
import 'package:campus_net/data/services/mock_network_service.dart';
import 'package:campus_net/data/services/real_backend_status_service.dart';
import 'package:campus_net/data/services/real_history_service.dart';
import 'package:campus_net/presentation/controllers/app_controller.dart';
import 'package:campus_net/presentation/pages/devices/devices_page.dart';
import 'package:campus_net/presentation/pages/history/history_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';

import 'support/history_stub_backend.dart';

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
        'db_events': 39,
        'db_text': '正常（39 条事件记录，44 KB）；state.json 与 campus.db 一致',
        'autostart_mode': 'task',
        'autostart_ok': true,
        'autostart_text': '计划任务（登录后启动）',
        'last_login': '2026-10-04 12:04:37',
        'last_login_at': '2026-10-04 12:04:37',
        'login_count': 16,
        'last_result': 'skipped',
        'last_result_text': '本轮跳过（未满足认证条件）',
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
      'meta': {'deep': true, 'generated_at': '2026-10-05 14:00:01', 'source_ip': ''},
    };

/// `/api/history`（V4）：一份**真实形状**的台账 —— 历史页现在渲染它。
Map<String, dynamic> _historyBody() {
  final rows = defaultHistoryRows(count: 2);
  return {
    'ok': true,
    'order': 'newest_first',
    'total': rows.length,
    'limit': 50,
    'returned': rows.length,
    'has_more': false,
    'next_before_id': rows.isEmpty ? 0 : rows.last.id,
    'items': rows.map((r) => r.toJson()).toList(),
  };
}

Future<(HttpServer, Directory, ApiClient, AppController)> _seed() async {
  final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
  server.listen((req) async {
    await utf8.decoder.bind(req).join();
    final Map<String, dynamic> body;
    if (req.uri.path == '/api/') {
      // 自述端点（后端 `GET /api/`）：发现 ≠ 已连接 —— 客户端发现后要先用
      // name/prefix 握手（2026-10-06 discovery 加固）。
      body = const {
        'ok': true,
        'name': 'campus-autologin-local-api',
        'prefix': '/api/',
      };
    } else if (req.uri.path == '/api/history') {
      body = _historyBody();
    } else {
      body = _statusBody();
    }
    req.response
      ..statusCode = 200
      ..headers.contentType = ContentType('application', 'json', charset: 'utf-8')
      ..write(jsonEncode(body));
    req.response.close();
  });

  final dir = await Directory.systemTemp.createTemp('campus_p3_ui_test');
  final data = Directory('${dir.path}${Platform.pathSeparator}data');
  await data.create(recursive: true);
  await File('${data.path}${Platform.pathSeparator}api.json').writeAsString(
    jsonEncode({
      'pid': 1,
      'port': server.port,
      'started_at': 0,
      'address': '127.0.0.1',
      'prefix': '/api/',
      'auto_picked': true,
    }),
  );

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
    historySource: RealHistoryService(client),
  );
  return (server, dir, client, controller);
}

Widget _host(AppController c, Widget page) =>
    ChangeNotifierProvider<AppController>.value(
      value: c,
      child: MaterialApp(
        theme: buildTheme(dark: true),
        home: Scaffold(backgroundColor: Colors.transparent, body: page),
      ),
    );

/// ListView 只挂载可见项：滚动扫描收集所有渲染出的文本。
Future<List<String>> _sweepTexts(WidgetTester tester) async {
  final texts = <String>[];
  for (var i = 0; i < 8; i++) {
    texts.addAll(
      tester.widgetList<Text>(find.byType(Text)).map((t) => t.data ?? ''),
    );
    await tester.drag(find.byType(ListView).first, const Offset(0, -280));
    await tester.pump();
  }
  return texts;
}

void main() {
  testWidgets(
    'Devices 页：后端真值 + 明确"暂未获取"（无假 MAC / 假公网 IP）',
    timeout: const Timeout(Duration(seconds: 60)),
    (tester) async {
      late HttpServer server;
      late Directory dir;
      late ApiClient client;
      late AppController controller;

      // ⚠ 所有真实 IO（HttpServer.bind / 写 api.json / 创建 HttpClient）都必须
      // 在 runAsync 里做：FakeAsync 区里 `await` 真实 IO 永远不会完成 → 用例挂到超时。
      await tester.runAsync(() async {
        HttpOverrides.global = null;
        final seeded = await _seed();
        server = seeded.$1;
        dir = seeded.$2;
        client = seeded.$3;
        controller = seeded.$4;
        await controller.refreshBackendStatus(deep: true);
      });

      tester.view.physicalSize = const Size(800, 600);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      await tester.pumpWidget(_host(controller, const DevicesPage()));
      await tester.pump();

      final texts = await _sweepTexts(tester);

      // 真实值（来自 /api/status）
      expect(texts, contains('CMCC-TEST-5G'));
      expect(texts, contains('已连接'));
      expect(texts, contains('192.168.1.50'));
      expect(texts, contains('192.168.1.1'));
      expect(texts, contains('通'));

      // 字段标题齐全（含新增的 SSID/WiFi/网关/DNS/电脑名）
      for (final title in const ['SSID', 'WiFi', '本机 IP', '网关', 'DNS', '电脑名']) {
        expect(texts, contains(title), reason: 'Devices 页缺少字段 $title');
      }

      // 无人拥有的字段：明确"暂未获取"，不编造
      expect(texts, contains('暂未获取'));
      expect(texts.any((t) => t.contains('后端不提供该字段')), isTrue);
      expect(texts.any((t) => t.contains('不给占位假值')), isTrue);

      // 不得出现任何伪造的网卡/MAC/公网 IP
      final joined = texts.join('\n');
      expect(joined.contains('A4-5E-60'), isFalse, reason: '旧版假 MAC 不得回来');
      expect(joined.contains('Windows 11'), isFalse, reason: '旧版假系统信息不得回来');

      await tester.pumpWidget(const SizedBox.shrink());
      await tester.runAsync(() async {
        controller.dispose();
        client.close();
        await server.close(force: true);
        try {
          await dir.delete(recursive: true);
        } on FileSystemException {
          // 清理失败不影响结论
        }
      });
    },
  );

  testWidgets(
    'History 页：只读汇总 + 后端真实台账，且不渲染任何示例记录',
    timeout: const Timeout(Duration(seconds: 60)),
    (tester) async {
      late HttpServer server;
      late Directory dir;
      late ApiClient client;
      late AppController controller;

      await tester.runAsync(() async {
        HttpOverrides.global = null;
        final seeded = await _seed();
        server = seeded.$1;
        dir = seeded.$2;
        client = seeded.$3;
        controller = seeded.$4;
        await controller.refreshBackendStatus(deep: true);
        // V4：预加载后端台账（真实 IO 只能在 runAsync 里做）——
        // 之后页面首帧直接渲染已加载的数据，post-frame 的 ensureHistoryLoaded 变成空操作。
        await controller.refreshHistory();
      });

      // 视口给高一点：V4 起本页多了「后端台账」区块，600 高会把下方的
      // 「本次会话」空状态挤出可见区（ListView 只构建可见项）。
      tester.view.physicalSize = const Size(800, 1000);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      await tester.pumpWidget(_host(controller, const HistoryPage()));
      await tester.pump();

      // 后端只读汇总（真值）
      expect(find.text('最近认证结果'), findsOneWidget);
      expect(find.textContaining('last_result = skipped'), findsWidgets);
      expect(find.textContaining('本轮跳过（未满足认证条件）'), findsWidgets);
      expect(find.textContaining('16 次'), findsWidgets);

      // 完整历史（V4）：渲染的是后端 `GET /api/history` 的真实台账
      expect(find.textContaining('共 2 条'), findsWidgets);
      expect(find.textContaining('脚本自动认证成功'), findsWidgets);
      expect(find.textContaining('CMCC-TEST-5G'), findsWidgets);
      expect(find.text('后端台账 · 最新在前'), findsOneWidget);

      // **不制造伪历史**：4 行"后端记录"（含汇总行）+ 2 条**后端**台账，
      // 「本次会话」仍为空 → 页面没有任何 UI 自造的事件条目
      expect(find.byType(ListTile), findsNWidgets(6),
          reason: '只允许只读汇总 + 后端台账，不得渲染 UI 自造记录');
      expect(find.text('本次会话暂无事件'), findsOneWidget);

      await tester.pumpWidget(const SizedBox.shrink());
      await tester.runAsync(() async {
        controller.dispose();
        client.close();
        await server.close(force: true);
        try {
          await dir.delete(recursive: true);
        } on FileSystemException {
          // 清理失败不影响结论
        }
      });
    },
  );
}
