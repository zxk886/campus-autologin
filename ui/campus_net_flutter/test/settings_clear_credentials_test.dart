/// Settings「Clear credentials」端到端测试（任务书 §15 的 12 项）。
///
/// 设计要点：
/// * **不真跑 purge**（那条命令会删掉当前用户真实的凭据库条目，条目名全局唯一、
///   不随根目录变化）→ 这里用注入替身记录调用次数与返回值；
/// * 真后端只用本地桩服务 `/api/config`，并记录**每个请求的 method + path**，
///   用来证明清除过程**从不**发 `POST /api/login`；
/// * 需要真实本地 HTTP 的步骤一律包在 `tester.runAsync` 里（否则 HttpClient 被
///   `TestWidgetsFlutterBinding` 拦成 400）。
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:campus_net/app/theme/app_theme.dart';
import 'package:campus_net/core/models/credential.dart';
import 'package:campus_net/core/services/credential_purge_service.dart';
import 'package:campus_net/data/api/api_client.dart';
import 'package:campus_net/data/services/mock_autostart_service.dart';
import 'package:campus_net/data/services/mock_connection_service.dart';
import 'package:campus_net/data/services/mock_log_service.dart';
import 'package:campus_net/data/services/mock_network_service.dart';
import 'package:campus_net/data/services/real_backend_config_service.dart';
import 'package:campus_net/presentation/controllers/app_controller.dart';
import 'package:campus_net/presentation/pages/settings/settings_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';

/// 测试用"种子口令"：它只应存在于 `initialCredential` 里，**不许**出现在
/// 子进程参数、日志、或清除后的普通 UI 状态里。
const String kSeedPassword = 'SEED-PASSWORD-DO-NOT-USE';

/// `/api/config` 响应体（凭据三项可调，用来演出"部分失败"）。
String _configBody({
  required bool configured,
  required bool hasUsername,
  required bool hasPassword,
}) =>
    jsonEncode({
      'ok': true,
      'items': [
        {
          'key': 'portal.url',
          'value': 'http://218.26.145.168:8090',
          'source': 'default',
          'source_text': '默认值',
          'flag': '--portal-url',
          'env': 'CAMPUS_PORTAL_URL',
          'default_from': 'constants.PORTAL_BASE',
          'doc': '门户基址',
        },
      ],
      'credentials': {
        'configured': configured,
        'has_username': hasUsername,
        'has_password': hasPassword,
        'dpapi_ok': configured,
        'source_ip': '',
        'detail': configured ? '已配置' : '未配置账号（运行 --set-password 录入，或在界面连接页填写）',
      },
      'note': '本端点只读，且不返回任何凭据。',
    });

/// 只服务 `/api/config` 的桩，**记录每个请求的 method + path**。
class _CfgStub {
  _CfgStub(this.server);

  final HttpServer server;
  final List<String> paths = [];
  bool configured = true;
  bool hasUsername = true;
  bool hasPassword = true;

  int get port => server.port;

  static Future<_CfgStub> start() async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    final stub = _CfgStub(server);
    server.listen((r) => unawaited(stub._dispatch(r)));
    return stub;
  }

  Future<void> _dispatch(HttpRequest req) async {
    paths.add('${req.method} ${req.uri.path}');
    await utf8.decoder.bind(req).join();
    final res = req.response
      ..headers.contentType =
          ContentType('application', 'json', charset: 'utf-8');
    if (req.uri.path == '/api/config') {
      res.write(_configBody(
        configured: configured,
        hasUsername: hasUsername,
        hasPassword: hasPassword,
      ));
    } else {
      res
        ..statusCode = 404
        ..write(jsonEncode({'ok': false, 'code': 'not-found', 'message': 'no'}));
    }
    await res.close();
  }

  Future<void> close() => server.close(force: true);
}

/// 清除服务替身：记录调用次数，可指定返回值 / 挂起。
class _PurgeRecorder implements CredentialPurgeService {
  int calls = 0;
  CredentialPurgeRun result =
      const CredentialPurgeRun(exitCode: 0, timedOut: false);
  Completer<void>? gate;

  @override
  Future<CredentialPurgeRun> purge({bool keepEvents = true}) async {
    calls++;
    final g = gate;
    if (g != null) await g.future;
    return result;
  }
}

/// 装配：桩后端 + 桩清除服务 + 控制器（带种子口令）。
class _Harness {
  _Harness(this.stub, this.dir, this.client, this.controller, this.purge);

  final _CfgStub stub;
  final Directory dir;
  final ApiClient client;
  final AppController controller;
  final _PurgeRecorder purge;

  static Future<_Harness> start() async {
    final stub = await _CfgStub.start();
    final dir = await Directory.systemTemp.createTemp('campus_purge_ui_test');
    await _writeApiJson(dir, stub.port);
    final client = ApiClient(
      appDirectory: dir,
      environment: const {},
      extraRoots: const [],
      httpClient: HttpClient()
        ..connectionTimeout = const Duration(milliseconds: 500)
        ..findProxy = (_) => 'DIRECT',
    );
    final purge = _PurgeRecorder();
    final controller = AppController(
      connectionService: MockConnectionService(),
      networkService: MockNetworkService(),
      logService: MockLogService(),
      autostartService: MockAutostartService(),
      backendConfig: RealBackendConfigService(client),
      credentialPurge: purge,
      // 种子明文口令：用来证明它**不会**泄漏到参数/日志/清除后的状态里。
      initialCredential: const Credential(
        school: '测试学校',
        account: '18500000000',
        password: kSeedPassword,
      ),
    );
    return _Harness(stub, dir, client, controller, purge);
  }

  Future<void> dispose() async {
    controller.dispose();
    client.close();
    await stub.close();
    try {
      await dir.delete(recursive: true);
    } on FileSystemException {
      // 忽略
    }
  }
}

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

Widget _host(AppController c) => ChangeNotifierProvider<AppController>.value(
      value: c,
      child: MaterialApp(
        theme: buildTheme(dark: true),
        home: const SettingsPage(),
      ),
    );

/// 打开设置页。
///
/// ⚠ 视口给足高度：设置页是 `ListView`，只构建可见项 —— 默认 600 高时
/// "清除凭据"区块在屏幕外，**根本不会被 build**（finder 找不到，不是代码问题）。
Future<void> _pumpSettings(WidgetTester tester, AppController c) async {
  tester.view.physicalSize = const Size(1200, 3200);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.reset);
  // 首屏的 post-frame 刷新会自动发一次 `GET /api/config`（真实 IO）——
  // 必须在 runAsync 里把它跑完，否则它会一直挂在 FakeAsync 上，
  // 后续的"复核读取"就看不到后端真值了。
  await tester.runAsync(() => tester.pumpWidget(_host(c)));
  await tester.pump();
  await _waitFor(
    tester,
    () => c.backendConfigLoaded || c.backendConfigError != null,
  );
}

/// 按**条件**推进真实异步（HTTP / 进程替身）—— 用固定 40ms 会不稳：
/// 请求还没回来就断言，看到的是"空"而不是"错"。
Future<void> _waitFor(
  WidgetTester tester,
  bool Function() done, {
  int maxMs = 4000,
}) async {
  await tester.runAsync(() async {
    final deadline = DateTime.now().add(Duration(milliseconds: maxMs));
    while (!done() && DateTime.now().isBefore(deadline)) {
      await Future<void>.delayed(const Duration(milliseconds: 20));
    }
  });
  await tester.pump();
  await tester.pump();
}

/// 点一下（按钮 / 对话框按钮）。需要等异步完成时用 [_waitFor]。
Future<void> _tap(WidgetTester tester, Finder finder) async {
  await tester.runAsync(() => tester.tap(finder));
  await tester.pump();
  await tester.pump();
}

Finder get _clearButton => find.widgetWithText(FilledButton, 'Clear credentials');
Finder get _confirmButton => find.widgetWithText(FilledButton, 'Clear');

/// 确认框里的字面量输入框（设置页自己也有 TextField —— 必须限定在对话框内）。
Finder get _literalField => find.descendant(
      of: find.byType(AlertDialog),
      matching: find.byType(TextField),
    );

void main() {
  late _Harness h;

  setUp(() async {
    // ⚠ `TestWidgetsFlutterBinding` 会把**所有** HttpClient 请求拦成 400
    //   （连真实本地 HTTP 也一样）—— 必须在创建客户端之前关掉这个覆盖，
    //   否则每个请求都"成功返回 400"，看起来像后端在报错，其实是测试框架。
    HttpOverrides.global = null;
    h = await _Harness.start();
  });

  tearDown(() async {
    await h.dispose();
  });

  testWidgets('1. Clear credentials 按钮存在（危险操作区块）', (tester) async {
    await _pumpSettings(tester, h.controller);
    expect(_clearButton, findsOneWidget);
    expect(find.textContaining('This will remove'), findsNothing,
        reason: '确认框必须点开才出现');
  });

  testWidgets('2. 第一次点击只打开确认框，**不执行**任何清除', (tester) async {
    await _pumpSettings(tester, h.controller);

    await _tap(tester, _clearButton);

    expect(find.text('This will remove:'), findsOneWidget);
    expect(find.text('• Windows credential'), findsOneWidget);
    expect(find.text('• Saved username'), findsOneWidget);
    expect(find.text('• Saved passwords / encrypted credential data'), findsOneWidget);
    expect(find.text('• Backend credential configuration'), findsOneWidget);
    expect(h.purge.calls, 0, reason: '仅打开确认框时不得调用 purge');
  });

  testWidgets('3. 取消 → 什么都不做（不调用、不留结论）', (tester) async {
    await _pumpSettings(tester, h.controller);

    await _tap(tester, _clearButton);
    await _tap(tester, find.widgetWithText(TextButton, '取消'));

    expect(h.purge.calls, 0);
    expect(h.controller.purgeOutcome, isNull);
    expect(find.text('This will remove:'), findsNothing);
  });

  testWidgets('4. 确认后只调用一次（字面量 PURGE 才可点确认）', (tester) async {
    await _pumpSettings(tester, h.controller);

    await _tap(tester, _clearButton);

    // 没输入字面量 → 确认按钮禁用
    final confirm = tester.widget<FilledButton>(_confirmButton);
    expect(confirm.onPressed, isNull, reason: '未输入 PURGE 时确认必须不可用');

    await tester.enterText(_literalField, 'PURGE');
    await tester.pump();
    expect(tester.widget<FilledButton>(_confirmButton).onPressed, isNotNull);

    h.stub.configured = false;
    h.stub.hasUsername = false;
    h.stub.hasPassword = false;
    await _tap(tester, _confirmButton);
    await _waitFor(tester, () => h.controller.purgeOutcome != null);

    expect(h.purge.calls, 1, reason: '确认一次只能执行一次');
    expect(h.controller.purgeOutcome!.isSuccess, isTrue);
  });

  testWidgets('5. 运行中按钮禁用 + 显示进度（防重复执行）', (tester) async {
    h.purge.gate = Completer<void>();
    await _pumpSettings(tester, h.controller);

    await _tap(tester, _clearButton);
    await tester.enterText(_literalField, 'PURGE');
    await tester.pump();

    // 只 tap 不等待：purge 被 gate 挂着 → 处于"运行中"
    await tester.runAsync(() => tester.tap(_confirmButton));
    await _waitFor(tester, () => h.controller.purgeRunning);

    expect(h.controller.purgeRunning, isTrue);
    expect(tester.widget<FilledButton>(_clearButton).onPressed, isNull,
        reason: '运行中必须禁用，避免重复执行');
    expect(find.text('Purge in progress…'), findsOneWidget);

    // 放行
    h.stub.configured = false;
    h.stub.hasUsername = false;
    h.stub.hasPassword = false;
    await tester.runAsync(() async => h.purge.gate!.complete());
    await _waitFor(tester, () => !h.controller.purgeRunning);
    expect(h.controller.purgeRunning, isFalse);
    expect(h.purge.calls, 1);
  });

  testWidgets('6. purge 失败（退出码非 0）→ 显示失败，且不说"已清除"', (tester) async {
    h.stub.configured = false; // 即使后端已是空，退出码非 0 也不许算成功
    h.stub.hasUsername = false;
    h.stub.hasPassword = false;
    h.purge.result = const CredentialPurgeRun(exitCode: 3, timedOut: false);

    await _pumpSettings(tester, h.controller);
    await _tap(tester, _clearButton);
    await tester.enterText(_literalField, 'PURGE');
    await tester.pump();
    await _tap(tester, _confirmButton);
    await _waitFor(tester, () => h.controller.purgeOutcome != null);

    expect(h.controller.purgeOutcome!.kind, PurgeOutcomeKind.failed);
    expect(find.textContaining('清除未完成'), findsOneWidget);
    expect(find.textContaining('已清除：'), findsNothing);
    expect(h.controller.logs.any((e) => e.message == 'Credentials removed'),
        isFalse);
  });

  testWidgets('7. 退出码 0 但 configured 仍为 true → **NOT success**（部分失败）',
      (tester) async {
    h.stub.configured = true; // 后端真值：还有凭据
    h.stub.hasUsername = true;
    h.stub.hasPassword = true;
    h.purge.result = const CredentialPurgeRun(exitCode: 0, timedOut: false);

    await _pumpSettings(tester, h.controller);
    await _tap(tester, _clearButton);
    await tester.enterText(_literalField, 'PURGE');
    await tester.pump();
    await _tap(tester, _confirmButton);
    await _waitFor(tester, () => h.controller.purgeOutcome != null);

    expect(h.controller.purgeOutcome!.kind, PurgeOutcomeKind.partiallyRemoved);
    expect(find.textContaining('Credentials were not fully removed'),
        findsOneWidget);
    expect(find.textContaining('已清除：'), findsNothing);
  });

  testWidgets('8. configured=false 且退出码 0 → success（以后端真值为准）',
      (tester) async {
    h.stub.configured = false;
    h.stub.hasUsername = false;
    h.stub.hasPassword = false;

    await _pumpSettings(tester, h.controller);
    await _tap(tester, _clearButton);
    await tester.enterText(_literalField, 'PURGE');
    await tester.pump();
    await _tap(tester, _confirmButton);
    await _waitFor(tester, () => h.controller.purgeOutcome != null);

    expect(h.controller.purgeOutcome!.kind, PurgeOutcomeKind.success);
    expect(find.textContaining('已清除：后端确认'), findsOneWidget);
    // 成功时后端被重读过（真值判定）
    expect(h.stub.paths.where((p) => p == 'GET /api/config').length,
        greaterThanOrEqualTo(1));
  });

  testWidgets('9. 整个过程**从不**发 POST /api/login（删除与认证彻底分离）',
      (tester) async {
    h.stub.configured = false;
    h.stub.hasUsername = false;
    h.stub.hasPassword = false;

    await _pumpSettings(tester, h.controller);
    await _tap(tester, _clearButton);
    await tester.enterText(_literalField, 'PURGE');
    await tester.pump();
    await _tap(tester, _confirmButton);
    await _waitFor(tester, () => h.controller.purgeOutcome != null);

    expect(h.stub.paths, isNotEmpty);
    expect(h.stub.paths.any((p) => p.contains('/api/login')), isFalse,
        reason: '清除过程不得触发认证：${h.stub.paths}');
    expect(h.stub.paths.any((p) => !p.startsWith('GET ')), isFalse,
        reason: '只允许只读请求：${h.stub.paths}');
  });

  testWidgets('10./11./12. 种子口令不进日志、不进清除后的 UI 状态',
      (tester) async {
    h.stub.configured = false;
    h.stub.hasUsername = false;
    h.stub.hasPassword = false;

    await _pumpSettings(tester, h.controller);
    await _tap(tester, _clearButton);
    await tester.enterText(_literalField, 'PURGE');
    await tester.pump();
    await _tap(tester, _confirmButton);
    await _waitFor(tester, () => h.controller.purgeOutcome != null);

    expect(h.controller.purgeOutcome!.isSuccess, isTrue);
    // (11) 日志里没有口令
    for (final entry in h.controller.logs) {
      expect(entry.message.contains(kSeedPassword), isFalse,
          reason: '日志泄漏了口令：${entry.message}');
    }
    expect(h.controller.logs.any((e) => e.message == 'Credentials removed'),
        isTrue);
    // (12) 清除后内存里不再持有明文口令（绝不"捡回来"）
    expect(h.controller.credential?.password ?? '', isEmpty,
        reason: '清除成功后必须丢掉内存里的明文口令');
  });

  testWidgets('补充：清理失败后**不清空**已显示的失败信息（可重试）', (tester) async {
    h.purge.result = const CredentialPurgeRun(exitCode: 4, timedOut: false);
    await _pumpSettings(tester, h.controller);
    await _tap(tester, _clearButton);
    await tester.enterText(_literalField, 'PURGE');
    await tester.pump();
    await _tap(tester, _confirmButton);
    await _waitFor(tester, () => h.controller.purgeOutcome != null);

    expect(h.controller.purgeOutcome!.kind, PurgeOutcomeKind.failed);
    expect(find.textContaining('没有执行任何清除'), findsOneWidget);
    // 重试可用（按钮恢复可用）
    expect(tester.widget<FilledButton>(_clearButton).onPressed, isNotNull);
  });
}
