/// V4：History 页 ↔ `GET /api/history` 的**端到端**渲染测试。
///
/// ⚠ 三个坑（`logs_page_integration_test.dart` 里踩过，这里同样适用）：
/// 1. `testWidgets` 跑在 FakeAsync 里 → 真实 IO 必须放进 `tester.runAsync()`；
/// 2. `TestWidgetsFlutterBinding` 会把 `HttpClient` 全拦成 400 → 需要在
///    `runAsync` 内 `HttpOverrides.global = null` 才能打到本地桩；
/// 3. 不能用 `pumpAndSettle()`（会等控制器可能的轮询定时器）；用有限次 `pump()`。
library;

import 'dart:convert';
import 'dart:io';

import 'package:campus_net/app/theme/app_theme.dart';
import 'package:campus_net/data/api/api_client.dart';
import 'package:campus_net/data/services/mock_autostart_service.dart';
import 'package:campus_net/data/services/mock_connection_service.dart';
import 'package:campus_net/data/services/mock_log_service.dart';
import 'package:campus_net/data/services/mock_network_service.dart';
import 'package:campus_net/data/services/real_history_service.dart';
import 'package:campus_net/presentation/controllers/app_controller.dart';
import 'package:campus_net/presentation/pages/history/history_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';

import 'support/history_stub_backend.dart';

Future<Directory> _writeDiscovery(int port) async {
  final dir = await Directory.systemTemp.createTemp('campus_hist_page');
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

AppController _controller({RealHistoryService? history}) => AppController(
      connectionService: MockConnectionService(),
      networkService: MockNetworkService(),
      logService: MockLogService(),
      autostartService: MockAutostartService(),
      historySource: history,
    );

void main() {
  testWidgets(
    'History 页渲染后端真实台账（结果文案/原因/SSID/IP/网络状态都来自后端）',
    timeout: const Timeout(Duration(seconds: 45)),
    (tester) async {
      late HistoryStubBackend stub;
      late Directory dir;
      late ApiClient client;
      late AppController controller;

      await tester.runAsync(() async {
        HttpOverrides.global = null;
        // 60 条 > 首屏 limit(50) → 后端会给 has_more=true，翻页才有的可测
        stub = await HistoryStubBackend.start(defaultHistoryRows(count: 60));
        dir = await _writeDiscovery(stub.port);
        client = ApiClient(
          appDirectory: dir,
          environment: const {},
          extraRoots: const [],
        );
        controller = _controller(history: RealHistoryService(client));
        // 预加载（真实 IO 只能在 runAsync 里）→ 之后页面首帧就有数据
        await controller.refreshHistory();
      });

      expect(controller.historyRecords, isNotEmpty, reason: '台账应已拉到');
      expect(controller.historyTotal, 60);
      expect(controller.historyHasMore, isTrue, reason: '50 条首页之后还有 10 条');

      tester.view.physicalSize = const Size(800, 600);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      await tester.pumpWidget(_host(controller, const HistoryPage()));
      await tester.pump();

      // 最新一条：id=60（最新在前），文案与身份全部取自后端字段
      expect(find.textContaining('脚本自动认证成功'), findsWidgets);
      expect(find.textContaining('login-ok'), findsWidgets);
      expect(find.textContaining('10.184.1.60'), findsWidgets);
      expect(find.textContaining('CMCC-TEST-5G'), findsWidgets);
      // 网络状态是自由值 → 原样显示（campus / not-campus 都在页面上）
      expect(find.textContaining('campus'), findsWidgets);
      // 汇总行说的是后端给的条数
      expect(find.textContaining('共 60 条'), findsWidgets);

      // 滚到底 → 用游标取下一页（不重复、不删已显示）
      final firstPageIds =
          controller.historyRecords.map((r) => r.id).toList(growable: false);
      for (var i = 0; i < 3; i++) {
        await tester.drag(find.byType(ListView).first, const Offset(0, -400));
        await tester.pump();
      }
      await tester.runAsync(() async {
        await controller.loadMoreHistory();
      });
      await tester.pump();

      expect(stub.requests.length, greaterThan(1),
          reason: '滚到底应触发下一页请求');
      expect(stub.requests.last['before_id'], isNotNull,
          reason: '翻页必须带游标（不是 offset）');
      final ids = controller.historyRecords.map((r) => r.id).toList();
      expect(ids.length, greaterThan(firstPageIds.length));
      expect(ids.toSet().length, ids.length, reason: '不得出现重复行');

      await tester.pumpWidget(const SizedBox.shrink());
      await tester.runAsync(() async {
        controller.dispose();
        client.close();
        await stub.close();
        try {
          await dir.delete(recursive: true);
        } on FileSystemException {
          // 清理失败不影响结论
        }
      });
    },
  );

  testWidgets(
    '空台账 → No connection history yet（不显示任何假记录）',
    timeout: const Timeout(Duration(seconds: 45)),
    (tester) async {
      late HistoryStubBackend stub;
      late Directory dir;
      late ApiClient client;
      late AppController controller;

      await tester.runAsync(() async {
        HttpOverrides.global = null;
        stub = await HistoryStubBackend.start(const []);
        dir = await _writeDiscovery(stub.port);
        client = ApiClient(
          appDirectory: dir,
          environment: const {},
          extraRoots: const [],
        );
        controller = _controller(history: RealHistoryService(client));
        await controller.refreshHistory();
      });

      tester.view.physicalSize = const Size(800, 600);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      await tester.pumpWidget(_host(controller, const HistoryPage()));
      await tester.pump();

      expect(find.text('No connection history yet'), findsOneWidget);
      expect(find.text('后端台账：0 条'), findsOneWidget);
      expect(find.textContaining('后端台账里还没有事件记录'), findsWidgets);
      expect(controller.historyRecords, isEmpty);

      await tester.pumpWidget(const SizedBox.shrink());
      await tester.runAsync(() async {
        controller.dispose();
        client.close();
        await stub.close();
        try {
          await dir.delete(recursive: true);
        } on FileSystemException {
          // 清理失败不影响结论
        }
      });
    },
  );

  testWidgets(
    '后端故障（500）→ 统一错误文案，不伪造历史',
    timeout: const Timeout(Duration(seconds: 45)),
    (tester) async {
      late HistoryStubBackend stub;
      late Directory dir;
      late ApiClient client;
      late AppController controller;

      await tester.runAsync(() async {
        HttpOverrides.global = null;
        stub = await HistoryStubBackend.start(defaultHistoryRows(count: 3))
          ..failing = true;
        dir = await _writeDiscovery(stub.port);
        client = ApiClient(
          appDirectory: dir,
          environment: const {},
          extraRoots: const [],
        );
        controller = _controller(history: RealHistoryService(client));
        await controller.refreshHistory();
      });

      tester.view.physicalSize = const Size(800, 600);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      await tester.pumpWidget(_host(controller, const HistoryPage()));
      await tester.pump();

      expect(controller.historyError, isNotNull);
      expect(controller.historyRecords, isEmpty);
      // 后端**在**（只是答错了）→ 用 History unavailable，而不是 Backend unavailable
      expect(find.text('History unavailable'), findsOneWidget);
      expect(find.text(controller.historyError!), findsWidgets,
          reason: '统一错误模型的文案要原样显示给用户');

      await tester.pumpWidget(const SizedBox.shrink());
      await tester.runAsync(() async {
        controller.dispose();
        client.close();
        await stub.close();
        try {
          await dir.delete(recursive: true);
        } on FileSystemException {
          // 清理失败不影响结论
        }
      });
    },
  );

  testWidgets(
    '未接入本地后端（Mock/预览）→ Backend unavailable + 刷新不可用，且不渲染台账',
    timeout: const Timeout(Duration(seconds: 30)),
    (tester) async {
      final controller = _controller(); // historySource == null
      addTearDown(controller.dispose);

      tester.view.physicalSize = const Size(800, 600);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      await tester.pumpWidget(_host(controller, const HistoryPage()));
      await tester.pump();

      expect(find.textContaining('Backend unavailable — 未接入本地后端'), findsWidgets);
      expect(controller.historyRecords, isEmpty);
      // 刷新按钮存在但**禁用**（没有后端可刷）
      final refresh = tester.widget<IconButton>(
        find.ancestor(
          of: find.byIcon(Icons.refresh_outlined).first,
          matching: find.byType(IconButton),
        ),
      );
      expect(refresh.onPressed, isNull);
      expect(tester.takeException(), isNull);
    },
  );
}
