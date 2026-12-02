import 'package:campus_net/app/theme/app_theme.dart';
import 'package:campus_net/core/models/credential.dart';
import 'package:campus_net/core/models/log_entry.dart';
import 'package:campus_net/data/services/mock_autostart_service.dart';
import 'package:campus_net/data/services/mock_connection_service.dart';
import 'package:campus_net/data/services/mock_log_service.dart';
import 'package:campus_net/data/services/mock_network_service.dart';
import 'package:campus_net/data/services/mock_scenario.dart';
import 'package:campus_net/presentation/controllers/app_controller.dart';
import 'package:campus_net/presentation/controllers/connection_history.dart';
import 'package:campus_net/presentation/pages/dashboard/dashboard_page.dart';
import 'package:campus_net/presentation/pages/history/history_page.dart';
import 'package:campus_net/presentation/pages/logs/logs_page.dart';
import 'package:campus_net/presentation/pages/logs/widgets/log_list_item.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';

AppController _controller({MockLogService? logs}) => AppController(
      connectionService: MockConnectionService(),
      networkService: MockNetworkService(),
      logService: logs ?? MockLogService(),
      autostartService: MockAutostartService(),
    );

Credential _cred(String password) => Credential(
      school: '测试学校',
      account: 'student01',
      password: password,
      autoLogin: false,
    );

/// 测试宿主：与实机一致地提供 Material 祖先
/// （真实应用里由 `AppShell` 的 `Scaffold` 提供，否则 `Switch` 会报
/// `debugCheckHasMaterial`）。
Widget _host(AppController c, Widget page) =>
    ChangeNotifierProvider<AppController>.value(
      value: c,
      child: MaterialApp(
        theme: buildTheme(dark: true),
        home: Scaffold(
          backgroundColor: Colors.transparent,
          body: page,
        ),
      ),
    );

/// 固定在产品窗口的逻辑尺寸 800×600（与实机一致）。
Future<void> _pumpAtWindow(WidgetTester tester, Widget widget) async {
  tester.view.physicalSize = const Size(800, 600);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(widget);
  await tester.pumpAndSettle();
}

void main() {
  setUp(() => MockScenario.current = MockScenario.normal);
  tearDown(() => MockScenario.current = MockScenario.normal);

  group('首页：全部错误场景 + 长文案（800×600 不溢出）', () {
    /// 口令 → 期望状态行文案（与 Mock 场景一一对应）
    const scenarios = <String, String>{
      'error': '认证失败：账号或密码错误',
      'offline': '网络不可用：未检测到可用的校园网络，请确认已连接校园 Wi-Fi',
      'occupied': '该账号已在其他设备在线，请先退出其他设备后重试',
      'captcha': '认证需要验证码：请在浏览器完成校园网认证页面的验证码后重试',
      'longerror': MockConnectionService.longMessage,
    };

    scenarios.forEach((password, message) {
      testWidgets('$password → Error：真实原因 + Retry + 不溢出', (tester) async {
        final controller = _controller();
        await tester.runAsync(() async {
          await controller.connect(_cred(password));
        });

        await _pumpAtWindow(tester, _host(controller, const DashboardPage()));

        expect(tester.takeException(), isNull, reason: '$password 场景出现布局异常');
        expect(find.text('Retry'), findsOneWidget, reason: '$password 主按钮应为 Retry');
        expect(find.text(message), findsOneWidget, reason: '$password 状态行应显示真实原因');

        // 长文案不得把内容顶出窗口（最底部一行仍在 600 内）
        final bottom = tester.getRect(find.text('Last Connected')).bottom;
        expect(bottom, lessThanOrEqualTo(600),
            reason: '$password 文案把内容顶出窗口');
      });
    });

    testWidgets('Disconnected：Connect + 无网络数据时显示 Not available', (tester) async {
      final controller = _controller();
      await _pumpAtWindow(tester, _host(controller, const DashboardPage()));
      expect(find.text('Connect'), findsOneWidget);
      expect(find.text('No campus network'), findsOneWidget);
      expect(find.text('Not available'), findsNWidgets(2)); // IP + Latency
      expect(tester.takeException(), isNull);
    });

    testWidgets('offline 场景：重新检测后延迟回落为 Not available（不写假数据）', (tester) async {
      final controller = _controller();
      await tester.runAsync(() async {
        await controller.connect(_cred('offline')); // 让 Mock 进入 offline 场景
        await controller.recheckNetwork();
      });
      await _pumpAtWindow(tester, _host(controller, const DashboardPage()));
      expect(controller.latency, 0);
      expect(find.text('Not available'), findsNWidgets(2));
      // 历史记录里是「未检测到可用网络」而不是「公网 IP  · 延迟 0 ms」
      expect(controller.history.first.detail, '未检测到可用网络');
      expect(tester.takeException(), isNull);
    });
  });

  group('日志页压力（800×600）', () {
    testWidgets('空日志 → 中文空状态', (tester) async {
      await _pumpAtWindow(tester, _host(_controller(), const LogsPage()));
      expect(find.text('暂无运行日志'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    testWidgets('大量日志（200 条，含 Warning / Error / 超长）', (tester) async {
      final logs = MockLogService();
      final now = DateTime.now();
      for (var i = 0; i < 200; i++) {
        final level = switch (i % 4) {
          0 => LogLevel.info,
          1 => LogLevel.success,
          2 => LogLevel.warning,
          _ => LogLevel.error,
        };
        logs.add(LogEntry(
          now.subtract(Duration(seconds: i)),
          level,
          i == 0 ? '超长日志：${MockConnectionService.longMessage}' : '第 $i 条运行日志',
        ));
      }

      await _pumpAtWindow(
        tester,
        _host(_controller(logs: logs), const LogsPage()),
      );

      expect(find.text('暂无运行日志'), findsNothing);
      expect(find.byType(LogListItem), findsWidgets);
      expect(tester.takeException(), isNull);
    });

    testWidgets('等级过滤 + 关键词搜索', (tester) async {
      final logs = MockLogService();
      logs.add(LogEntry(DateTime.now(), LogLevel.info, '普通运行日志'));
      logs.add(LogEntry(DateTime.now(), LogLevel.error, '网络不可用'));
      await _pumpAtWindow(
        tester,
        _host(_controller(logs: logs), const LogsPage()),
      );
      expect(find.byType(LogListItem), findsNWidgets(2));

      await tester.tap(find.text('ERROR'));
      await tester.pumpAndSettle();
      expect(find.byType(LogListItem), findsOneWidget);

      await tester.tap(find.text('全部'));
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField), '网络');
      await tester.pumpAndSettle();
      expect(find.byType(LogListItem), findsOneWidget);

      await tester.enterText(find.byType(TextField), '不存在的关键词');
      await tester.pumpAndSettle();
      expect(find.text('没有匹配的日志'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  });

  group('连接历史（含长时间记录与长文案）', () {
    test('splitByToday：跨天分到「更早」', () {
      final now = DateTime(2026, 10, 4, 21, 0);
      final events = [
        ConnectionEvent(
            time: now, kind: ConnectionEventKind.success, detail: '认证成功'),
        ConnectionEvent(
            time: DateTime(2026, 10, 4, 8, 0),
            kind: ConnectionEventKind.failure,
            detail: '认证失败'),
        ConnectionEvent(
            time: DateTime(2026, 10, 2, 19, 30),
            kind: ConnectionEventKind.disconnect,
            detail: '已断开连接'),
      ];

      final groups = splitByToday(events, now: now);
      expect(groups.today.length, 2);
      expect(groups.earlier.length, 1);
    });

    testWidgets('0 条 → 空状态', (tester) async {
      await _pumpAtWindow(tester, _host(_controller(), const HistoryPage()));
      // Phase 3：空状态文案明确为"本次会话"（页面只记 UI 自己观察到的事件）
      // V4：完整连接历史已接通 `GET /api/history`；本用例的控制器**未接后端**
      //     （historySource == null）→ 台账区显示 Backend unavailable，不冒充历史。
      expect(find.text('本次会话暂无事件'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    testWidgets('多事件（成功 / 失败 / 长原因 / 断开）→ 分组正常且不溢出', (tester) async {
      final controller = _controller();
      await tester.runAsync(() async {
        await controller.connect(_cred('error'));
        await controller.connect(_cred('longerror'));
        await controller.connect(_cred('ok-password'));
        await controller.disconnect();
      });

      await _pumpAtWindow(tester, _host(controller, const HistoryPage()));

      expect(controller.history.length, 4);
      expect(find.text('本次会话 · 今天'), findsOneWidget);
      // 页面 = 「后端记录」4 行只读汇总 + 「本次会话」4 条事件
      // （V4 的「后端台账」区块只在**加载到记录**时才多出行；本用例未接后端 → 不出现）
      expect(find.byType(ListTile), findsNWidgets(8));
    expect(find.text('最近认证结果'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  });
}
