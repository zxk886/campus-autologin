/// V3 最终能力审计：**"不假装能操作"** 的回归测试。
///
/// 本轮修掉的三处"假能力"必须被钉住，否则以后很容易退化回去：
/// 1. 首页主按钮（已有测试）与**连接页按钮**在后端不支持断开时都必须置灰 + `Not supported`；
/// 2. 托盘"断开连接"那一项同样置灰并改文案（纯函数，可直接测）；
/// 3. 文案来自**同一处**（`kNotSupportedLabel`），不在各页各写一套。
library;

import 'package:campus_net/core/models/connection_config.dart';
import 'package:campus_net/core/models/connection_status.dart';
import 'package:campus_net/core/models/credential.dart';
import 'package:campus_net/core/models/login_outcome.dart';
import 'package:campus_net/core/services/login_api.dart';
import 'package:campus_net/data/services/mock_connection_service.dart';
import 'package:campus_net/data/services/mock_log_service.dart';
import 'package:campus_net/data/services/mock_network_service.dart';
import 'package:campus_net/app/theme/app_theme.dart';
import 'package:campus_net/presentation/controllers/app_controller.dart';
import 'package:campus_net/presentation/controllers/network_ui_state.dart';
import 'package:campus_net/presentation/pages/connection/connection_page.dart';
import 'package:campus_net/presentation/pages/settings/widgets/connection_settings_group.dart';
import 'package:campus_net/presentation/shell/app_tray.dart';
import 'package:campus_net/presentation/widgets/setting_tile.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';

/// 只实现 `LoginApi` 关心的两件事：认证一次成功 + 是否支持断开。
class _FakeLoginApi implements LoginApi {
  _FakeLoginApi({required this.disconnectSupported});

  @override
  final bool disconnectSupported;

  @override
  Future<LoginOutcome> login({bool force = true}) async => const LoginOutcome(
        ok: true,
        rc: 0,
        rcText: '完成',
        force: true,
        lastResult: 'login-ok',
        kind: LoginOutcomeKind.success,
        watchRunning: true,
        lastLogin: '2026-10-05 14:30:00',
      );
}

Credential _cred() => const Credential(
      school: '测试学校',
      account: 'student01',
      password: 'ok-password',
      autoLogin: false,
    );

Widget _host(AppController c, Widget page) =>
    ChangeNotifierProvider<AppController>.value(
      value: c,
      child: MaterialApp(
        theme: buildTheme(dark: true),
        home: Scaffold(backgroundColor: Colors.transparent, body: page),
      ),
    );

Future<AppController> _connected({required bool disconnectSupported}) async {
  final controller = AppController(
    connectionService: MockConnectionService(),
    networkService: MockNetworkService(),
    logService: MockLogService(),
    loginApi: _FakeLoginApi(disconnectSupported: disconnectSupported),
  );
  await controller.connect(_cred());
  return controller;
}

void main() {
  group('托盘"连接/断开"菜单项：不支持就置灰（不假装能断开）', () {
    test('未连接 → 立即连接（可点）', () {
      final item = trayConnectItem(connected: false, disconnectSupported: false);
      expect(item.label, '立即连接');
      expect(item.disabled, isFalse);
    });

    test('已连接 + 后端支持断开 → 断开连接（可点）', () {
      final item = trayConnectItem(connected: true, disconnectSupported: true);
      expect(item.label, '断开连接');
      expect(item.disabled, isFalse);
    });

    test('已连接 + 后端**不支持**断开 → 文案如实 + 置灰', () {
      final item = trayConnectItem(connected: true, disconnectSupported: false);
      expect(item.label, contains('未支持'));
      expect(item.disabled, isTrue, reason: '后端没有断开端点 → 不能点');
    });
  });

  test('"不支持"文案只有一处来源（首页/连接页/托盘不得各写一套）', () {
    expect(
      NetworkUiStateResolver.resolve(
        ConnectionStatus.connected,
        disconnectSupported: false,
      ).actionLabel,
      kNotSupportedLabel,
    );
  });

  testWidgets(
    '连接页：后端不支持断开时按钮**置灰**且显示 Not supported（真支持的对照组可点）',
    timeout: const Timeout(Duration(seconds: 30)),
    (tester) async {
      late AppController unsupported;
      late AppController supported;
      await tester.runAsync(() async {
        unsupported = await _connected(disconnectSupported: false);
        supported = await _connected(disconnectSupported: true);
      });
      addTearDown(unsupported.dispose);
      addTearDown(supported.dispose);

      expect(unsupported.status, ConnectionStatus.connected);
      expect(supported.status, ConnectionStatus.connected);

      tester.view.physicalSize = const Size(800, 600);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      // ① 不支持：按钮禁用 + 统一文案
      await tester.pumpWidget(_host(unsupported, const ConnectionPage()));
      await tester.pump();
      final blocked = tester.widget<FilledButton>(
        find.ancestor(
          of: find.text(kNotSupportedLabel),
          matching: find.byType(FilledButton),
        ),
      );
      expect(blocked.onPressed, isNull, reason: '点了没反应的按钮就是假能力');

      // ② 对照组：真支持时可点（证明上一条不是"永远禁用"的假绿）
      await tester.pumpWidget(_host(supported, const ConnectionPage()));
      await tester.pump();
      final allowed = tester.widget<FilledButton>(
        find.ancestor(
          of: find.text('断开连接'),
          matching: find.byType(FilledButton),
        ),
      );
      expect(allowed.onPressed, isNotNull);

      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

  testWidgets(
    '连接组："自动连接"显示**守望真值**（不是硬编码 true），后端不可用时不下结论',
    (tester) async {
      Future<void> pumpGroup({
        required bool watchRunning,
        required bool backendAvailable,
      }) async {
        await tester.pumpWidget(MaterialApp(
          theme: buildTheme(dark: true),
          home: Scaffold(
            backgroundColor: Colors.transparent,
            body: ConnectionSettingsGroup(
              config: const ConnectionConfig(),
              autostartOk: true,
              autostartText: '已注册计划任务',
              autostartMode: 'task',
              watchRunning: watchRunning,
              backendAvailable: backendAvailable,
            ),
          ),
        ));
        await tester.pump();
      }

      Switch switchOf(String title) => tester.widget<Switch>(
            find.descendant(
              of: find.ancestor(
                of: find.text(title),
                matching: find.byType(SettingTile),
              ),
              matching: find.byType(Switch),
            ),
          );

      // ① 守望在跑 → 开 + 说明"守望运行中"
      await pumpGroup(watchRunning: true, backendAvailable: true);
      expect(switchOf('自动连接').value, isTrue);
      expect(find.textContaining('守望运行中'), findsOneWidget);

      // ② 守望**没在跑** → 关 + 说明"守望未运行"
      //    （断线自愈就是守望在做；它没跑还显示"开着"就是假能力）
      await pumpGroup(watchRunning: false, backendAvailable: true);
      expect(switchOf('自动连接').value, isFalse);
      expect(find.textContaining('守望未运行'), findsOneWidget);

      // ③ 后端不可用 → 关 + 说"未取到后端状态"
      //    （既不谎称"未运行"，也不当它是"开着"）
      await pumpGroup(watchRunning: false, backendAvailable: false);
      expect(switchOf('自动连接').value, isFalse);
      expect(find.textContaining('未取到后端状态'), findsOneWidget);

      // ④ 这一组三个开关**一律不可改**：真值只读，不是"能点的假开关"
      final switches = tester.widgetList<Switch>(find.byType(Switch)).toList();
      expect(switches.length, greaterThanOrEqualTo(3));
      expect(switches.every((s) => s.onChanged == null), isTrue,
          reason: '这几项由后端管理，界面不得可改');

      await tester.pumpWidget(const SizedBox.shrink());
    },
  );
}
