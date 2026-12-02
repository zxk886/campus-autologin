/// v1.1 GAP-06「当前账号显示」的回归测试。
///
/// 一句话要求：**界面显示账号 = 当前真正参与认证的有效账号**。
///
/// 钉住三件事：
/// 1. 显示的账号来自**本机凭据库那份凭据**（真正拿去认证的那个），
///    **不是** `settings.json` 里那份可能过期的镜像；
/// 2. 没有凭据时明确报"未配置"，不编造、也不拿 settings 的旧值顶替；
/// 3. 口令**永不出现在界面状态里**（只有账号展示，与 GAP-04 的凭据完整性一致）。
library;

import 'package:campus_net/app/theme/app_theme.dart';
import 'package:campus_net/core/models/app_settings.dart';
import 'package:campus_net/core/models/backend_config_snapshot.dart';
import 'package:campus_net/core/models/credential.dart';
import 'package:campus_net/core/services/backend_config_service.dart';
import 'package:campus_net/data/services/mock_connection_service.dart';
import 'package:campus_net/data/services/mock_log_service.dart';
import 'package:campus_net/data/services/mock_network_service.dart';
import 'package:campus_net/presentation/controllers/app_controller.dart';
import 'package:campus_net/presentation/pages/connection/connection_page.dart';
import 'package:campus_net/presentation/pages/settings/widgets/credential_status_group.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';

class _StubBackendConfig implements BackendConfigService {
  _StubBackendConfig({this.hasUsername = true});

  final bool hasUsername;

  @override
  Future<BackendConfigSnapshot> fetchConfig() async => BackendConfigSnapshot(
        items: const [],
        credentials: BackendCredentialsStatus(
          configured: hasUsername,
          hasUsername: hasUsername,
          hasPassword: hasUsername,
          dpapiOk: hasUsername,
          detail: hasUsername ? '已配置' : '未配置',
        ),
        note: '',
      );
}

AppController _controller({
  Credential? initial,
  String settingsAccount = '',
  bool backendHasUsername = true,
}) =>
    AppController(
      connectionService: MockConnectionService(),
      networkService: MockNetworkService(),
      logService: MockLogService(),
      backendConfig: _StubBackendConfig(hasUsername: backendHasUsername),
      initialSettings: AppSettings.defaults().copyWith(account: settingsAccount),
      initialCredential: initial,
    );

Widget _host(AppController c, Widget child) =>
    ChangeNotifierProvider<AppController>.value(
      value: c,
      child: MaterialApp(
        theme: buildTheme(dark: true),
        home: Scaffold(backgroundColor: Colors.transparent, body: child),
      ),
    );

Credential _cred({required String account, String password = 'p'}) => Credential(
      school: '测试学校',
      account: account,
      password: password,
      autoLogin: false,
    );

void main() {
  group('currentAccount：谁是"当前账号"', () {
    test('取的是**凭据**的账号（真正参与认证的那个）', () {
      final controller = _controller(
        initial: _cred(account: 'effective-account'),
        settingsAccount: 'effective-account',
      );
      addTearDown(controller.dispose);

      expect(controller.currentAccount, 'effective-account');
    });

    test('settings 账号与凭据账号不一致时 → **显示凭据账号**，不显示 settings 的', () {
      final controller = _controller(
        initial: _cred(account: 'real-b'),
        settingsAccount: 'stale-a', // settings.json 里还是旧账号
      );
      addTearDown(controller.dispose);

      expect(controller.currentAccount, 'real-b',
          reason: '界面显示账号必须 = 真正参与认证的有效账号');
      expect(controller.currentAccount, isNot('stale-a'));
    });

    test('没有凭据 → 空串（界面据此说"未配置"），不拿 settings 顶替', () {
      final controller = _controller(settingsAccount: 'stale-a');
      addTearDown(controller.dispose);

      expect(controller.currentAccount, isEmpty,
          reason: '凭据没了就不能再拿 settings.json 里的旧账号充数');
    });

    test('认证成功后：当前账号 = 本次提交的账号（且口令不留在状态里）', () async {
      final controller = _controller(initial: _cred(account: 'a', password: ''));
      addTearDown(controller.dispose);

      await controller.connect(_cred(account: 'new-b', password: 'pw'));
      expect(controller.currentAccount, 'new-b');
      expect(controller.credential?.password, isEmpty,
          reason: '§八：长期状态只留账号，不留明文口令');
    });
  });

  group('凭据状态分组：把账号展示出来', () {
    testWidgets('显示当前账号（+ 来源说明）', (tester) async {
      final controller = _controller(initial: _cred(account: 'student-2024'));
      addTearDown(controller.dispose);
      await controller.refreshBackendConfig();

      await tester.pumpWidget(_host(
        controller,
        CredentialStatusGroup(
          credentials: controller.backendCredentials,
          account: controller.currentAccount,
          loaded: controller.backendConfigLoaded,
          error: controller.backendConfigError,
        ),
      ));
      await tester.pump();

      expect(find.text('当前账号'), findsOneWidget);
      expect(find.text('student-2024'), findsOneWidget);
      expect(find.textContaining('实际参与认证的账号'), findsOneWidget);
    });

    testWidgets('settings 账号不同也不会被显示成认证账号', (tester) async {
      final controller = _controller(
        initial: _cred(account: 'real-b'),
        settingsAccount: 'stale-a',
      );
      addTearDown(controller.dispose);
      await controller.refreshBackendConfig();

      await tester.pumpWidget(_host(
        controller,
        CredentialStatusGroup(
          credentials: controller.backendCredentials,
          account: controller.currentAccount,
          loaded: controller.backendConfigLoaded,
          error: controller.backendConfigError,
        ),
      ));
      await tester.pump();

      expect(find.text('real-b'), findsOneWidget);
      expect(find.text('stale-a'), findsNothing,
          reason: 'settings.json 的旧账号不得出现在"当前账号"上');
    });

    testWidgets('没有凭据 → 明确"未配置"（不编造账号）', (tester) async {
      final controller = _controller(settingsAccount: 'stale-a');
      addTearDown(controller.dispose);
      await controller.refreshBackendConfig();

      await tester.pumpWidget(_host(
        controller,
        CredentialStatusGroup(
          credentials: controller.backendCredentials,
          account: controller.currentAccount,
          loaded: controller.backendConfigLoaded,
          error: controller.backendConfigError,
        ),
      ));
      await tester.pump();

      expect(find.text('未配置'), findsOneWidget);
    });

    testWidgets('后端不可用 → 仍显示本机账号 + 说明取不到后端', (tester) async {
      final controller = _controller(initial: _cred(account: 'student-2024'));
      addTearDown(controller.dispose);

      await tester.pumpWidget(_host(
        controller,
        CredentialStatusGroup(
          credentials: controller.backendCredentials,
          account: controller.currentAccount,
          loaded: false, // 后端配置没取到
          error: 'Backend unavailable — 连接被拒绝',
        ),
      ));
      await tester.pump();

      expect(find.text('student-2024'), findsOneWidget,
          reason: '账号是本机事实，不依赖后端');
      expect(find.text('Backend unavailable'), findsOneWidget);
    });
  });

  group('连接管理页：账号输入框预填当前账号', () {
    /// 按输入框的 hint 精确定位（避免依赖它是第几个 EditableText —— 学校下拉
    /// 也带一个内部可编辑控件）。
    TextField fieldWithHint(WidgetTester tester, String hint) =>
        tester.widget<TextField>(find.byWidgetPredicate(
          (w) => w is TextField && w.decoration?.hintText == hint,
        ));

    testWidgets('预填有效账号；口令**不**预填', (tester) async {
      final controller = _controller(initial: _cred(account: 'student-2024'));
      addTearDown(controller.dispose);

      tester.view.physicalSize = const Size(800, 600);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      await tester.pumpWidget(_host(controller, const ConnectionPage()));
      await tester.pump();

      expect(fieldWithHint(tester, '请输入学号 / 账号').controller!.text,
          'student-2024', reason: '账号要预填出来（用户能看到现在用哪个账号）');
      expect(fieldWithHint(tester, '请输入密码').controller!.text, isEmpty,
          reason: '明文口令永不预填');
    });

    testWidgets('没有凭据 → 账号框保持为空（不能编造）', (tester) async {
      final controller = _controller(settingsAccount: 'stale-a');
      addTearDown(controller.dispose);

      tester.view.physicalSize = const Size(800, 600);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      await tester.pumpWidget(_host(controller, const ConnectionPage()));
      await tester.pump();

      expect(fieldWithHint(tester, '请输入学号 / 账号').controller!.text, isEmpty);
      expect(find.text('stale-a'), findsNothing,
          reason: 'settings.json 的旧账号不得被当成当前账号');
    });
  });
}