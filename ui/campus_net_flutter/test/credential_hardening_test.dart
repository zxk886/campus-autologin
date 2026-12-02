/// 2026-10-05 凭据硬化（UI 侧）回归测试。
///
/// 钉住四件事：
/// 1. **认证前先落凭据**：先写凭据库，再把口令刷进后端**权威位置**
///    （GAP-1：后端 Phase 3-B MI-2 后读 config 的 DPAPI 密文优先）；
/// 2. 任一步失败 → **不发起认证**，界面给出 `Unable to save credentials`；
/// 3. 认证失败 **不撤销** 刚保存的凭据；口令输入框提交后立刻清空；
/// 4. §二十 反向审计：明显假口令 `TestPassword-DO-NOT-USE` **不进** settings.json /
///    日志 / 请求体 / 临时目录（口令只进凭据库）。
///
/// ⚠ 全程不碰真实校园网、不调真实 `/api/login`（用假 `LoginApi` 记录调用顺序）。
library;

import 'dart:ffi' show Abi;   // 只要 Abi（整包导入会与 dart:ui 的 Size 撞名）
import 'dart:io';

import 'package:campus_net/app/theme/app_theme.dart';
import 'package:campus_net/core/models/connection_status.dart';
import 'package:campus_net/core/models/credential.dart';
import 'package:campus_net/core/models/login_outcome.dart';
import 'package:campus_net/core/services/credential_authority_sync.dart';
import 'package:campus_net/core/services/credential_store.dart';
import 'package:campus_net/core/services/login_api.dart';
import 'package:campus_net/core/services/settings_repository.dart';
import 'package:campus_net/data/services/file_settings_repository.dart';
import 'package:campus_net/data/services/mock_connection_service.dart';
import 'package:campus_net/data/services/mock_log_service.dart';
import 'package:campus_net/data/services/mock_network_service.dart';
import 'package:campus_net/data/services/windows_credential_store.dart';
import 'package:campus_net/presentation/controllers/app_controller.dart';
import 'package:campus_net/presentation/pages/connection/connection_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';

/// §二十：必须用**明显假**的口令，绝不用真实口令。
const String kFakePassword = 'TestPassword-DO-NOT-USE';

/// 记录"谁先谁后"的凭据库替身。
class _RecordingStore implements CredentialStore {
  _RecordingStore(this.events);

  final List<String> events;
  final Map<String, StoredCredential> vault = {};
  int saveCount = 0;

  /// true → `save` 如实回报"没写进去"（模拟 CredWrite 失败）
  bool refuseWrite = false;

  @override
  Future<StoredCredential?> read(String target) async => vault[target];

  @override
  Future<bool> save(String target, {required String account,
      required String password}) async {
    saveCount++;
    events.add('credential.save');
    if (refuseWrite) return false;
    vault[target] = StoredCredential(account: account, password: password);
    return true;
  }

  @override
  Future<void> delete(String target) async {
    events.add('credential.delete');
    vault.remove(target);
  }
}

/// 假 `LoginApi`：只在被调用时记一笔，**不接任何凭据参数**（结构上就传不进口令）。
class _FakeLoginApi implements LoginApi {
  _FakeLoginApi(this.events, {this.kind = LoginOutcomeKind.success});

  final List<String> events;
  final LoginOutcomeKind kind;
  int calls = 0;

  @override
  bool get disconnectSupported => false;

  @override
  Future<LoginOutcome> login({bool force = true}) async {
    calls++;
    events.add('login');
    return LoginOutcome(
      ok: kind == LoginOutcomeKind.success,
      rc: kind == LoginOutcomeKind.success ? 0 : 3,
      rcText: kind == LoginOutcomeKind.success ? '完成' : '登录失败',
      force: true,
      lastResult: kind == LoginOutcomeKind.success ? 'login-ok' : 'failed',
      kind: kind,
    );
  }
}

/// 假"后端权威写入"（GAP-1）：只记一笔 + 记下事件顺序，**不跑任何子进程**。
class _RecordingSync implements CredentialAuthoritySync {
  _RecordingSync(this.events);

  final List<String> events;
  int calls = 0;

  /// 非 null → 本次同步**失败**，返回该原因（模拟"找不到后端/退出码非 0/超时"）。
  String? failReason;

  @override
  Future<String?> syncToAuthority() async {
    calls++;
    events.add('backend.sync');
    return failReason;
  }
}

/// 同步时**抛异常**的替身（模拟进程层意外）—— 绝不允许把控制器带崩。
class _ThrowingSync implements CredentialAuthoritySync {
  @override
  Future<String?> syncToAuthority() async =>
      throw StateError('boom（测试替身：进程层意外）');
}

Credential _cred({String password = kFakePassword}) => Credential(
      school: '测试学校',
      account: 'student01',
      password: password,
      autoLogin: false,
    );

AppController _controller({
  required CredentialStore store,
  required SettingsRepository repo,
  LoginApi? api,
  CredentialAuthoritySync? sync,
}) =>
    AppController(
      connectionService: MockConnectionService(),
      networkService: MockNetworkService(),
      logService: MockLogService(),
      credentialStore: store,
      settingsRepository: repo,
      loginApi: api,
      credentialAuthoritySync: sync,
    );

Widget _host(AppController c, Widget page) =>
    ChangeNotifierProvider<AppController>.value(
      value: c,
      child: MaterialApp(
        theme: buildTheme(dark: true),
        home: Scaffold(backgroundColor: Colors.transparent, body: page),
      ),
    );

void main() {
  late Directory dir;
  late FileSettingsRepository repo;

  setUp(() async {
    dir = await Directory.systemTemp.createTemp('campus_cred_test');
    repo = FileSettingsRepository(baseDirectory: dir);
  });

  tearDown(() async {
    try {
      await dir.delete(recursive: true);
    } on FileSystemException {
      // 清理失败不影响结论
    }
  });

  test('⓪ 凭据条目名与后端逐字一致（跨仓库契约：CampusLink/login）', () {
    // 后端 `database/config.py::WINCRED_TARGET` 与这里必须**逐字相同**，
    // 否则"UI 写的、后端读的"会是两个条目 —— 整条链静默失效。
    expect(CredentialStore.loginTarget, 'CampusLink/login');
  });

  test('① 认证前**先**写凭据库（顺序：credential.save → login）', () async {
    final events = <String>[];
    final store = _RecordingStore(events);
    final api = _FakeLoginApi(events);
    final controller = _controller(store: store, repo: repo, api: api);
    addTearDown(controller.dispose);

    await controller.connect(_cred());

    expect(events, ['credential.save', 'login'],
        reason: '后端从凭据管理器读口令 → 必须先写进去再认证');
    expect(api.calls, 1, reason: '写成功 → 恰好一次认证');
    expect(store.vault[CredentialStore.loginTarget]?.password, kFakePassword);
  });

  test('② 凭据库写失败 → **不发起认证** + Unable to save credentials', () async {
    final events = <String>[];
    final store = _RecordingStore(events)..refuseWrite = true;
    final api = _FakeLoginApi(events);
    final controller = _controller(store: store, repo: repo, api: api);
    addTearDown(controller.dispose);

    await controller.connect(_cred());

    expect(events, ['credential.save'], reason: '写失败就停在这里，绝不认证');
    expect(api.calls, 0);
    expect(controller.status, ConnectionStatus.error);
    expect(controller.lastError, startsWith('Unable to save credentials'));
    expect(store.vault, isEmpty);
  });

  test('②b GAP-1：写凭据库**之后**、认证**之前**，必须把口令刷进后端权威位置',
      () async {
    final events = <String>[];
    final store = _RecordingStore(events);
    final sync = _RecordingSync(events);
    final api = _FakeLoginApi(events);
    final controller =
        _controller(store: store, repo: repo, api: api, sync: sync);
    addTearDown(controller.dispose);

    await controller.connect(_cred());

    expect(events, ['credential.save', 'backend.sync', 'login'],
        reason: '顺序必须是：写凭据库 → 写后端权威位置 → 认证');
    expect(sync.calls, 1);
    expect(api.calls, 1);
    expect(controller.lastError, isNull);
  });

  test('②c GAP-1：后端权威写入失败 → **不发起认证** + 真因可见', () async {
    final events = <String>[];
    final store = _RecordingStore(events);
    final sync = _RecordingSync(events)
      ..failReason = '后端写入 config.json 失败（配置写锁被占用或写盘失败）';
    final api = _FakeLoginApi(events);
    final controller =
        _controller(store: store, repo: repo, api: api, sync: sync);
    addTearDown(controller.dispose);

    await controller.connect(_cred());

    expect(events, ['credential.save', 'backend.sync'],
        reason: 'sync 失败就停在这里，绝不认证（否则用的还是旧口令）');
    expect(api.calls, 0);
    expect(controller.status, ConnectionStatus.error);
    expect(controller.lastError, startsWith('Unable to save credentials'));
    expect(controller.lastError, contains('写入 config.json 失败'),
        reason: '真因必须显示，否则用户以为改密码成功了');
  });

  test('②d GAP-1：凭据库写失败时**短路**，不再跑后端写入（不做无用调用）', () async {
    final events = <String>[];
    final store = _RecordingStore(events)..refuseWrite = true;
    final sync = _RecordingSync(events);
    final api = _FakeLoginApi(events);
    final controller =
        _controller(store: store, repo: repo, api: api, sync: sync);
    addTearDown(controller.dispose);

    await controller.connect(_cred());

    expect(events, ['credential.save']);
    expect(sync.calls, 0, reason: '口令根本没写进去，再同步没有意义');
    expect(api.calls, 0);
  });

  test('②e GAP-1：同步抛异常也不许崩 —— 转成可见失败，仍然不认证', () async {
    final events = <String>[];
    final store = _RecordingStore(events);
    final api = _FakeLoginApi(events);
    final controller = _controller(
        store: store, repo: repo, api: api, sync: _ThrowingSync());
    addTearDown(controller.dispose);

    await controller.connect(_cred());

    expect(api.calls, 0);
    expect(controller.status, ConnectionStatus.error);
    expect(controller.lastError, contains('后端凭据写入异常'));
  });

  test('②f GAP-1：未接后端（sync = null，测试/预览）→ 跳过该步，行为与改造前一致',
      () async {
    final events = <String>[];
    final store = _RecordingStore(events);
    final api = _FakeLoginApi(events);
    final controller = _controller(store: store, repo: repo, api: api);
    addTearDown(controller.dispose);

    await controller.connect(_cred());

    expect(events, ['credential.save', 'login']);
    expect(api.calls, 1);
  });

  test('③ 写成功 → 恰好一次认证；④ 认证失败**不撤销**已保存的凭据', () async {
    final events = <String>[];
    final store = _RecordingStore(events);
    final api = _FakeLoginApi(events, kind: LoginOutcomeKind.failed);
    final controller = _controller(store: store, repo: repo, api: api);
    addTearDown(controller.dispose);

    await controller.connect(_cred());

    expect(api.calls, 1);
    expect(controller.status, ConnectionStatus.error);
    expect(store.vault[CredentialStore.loginTarget]?.password, kFakePassword,
        reason: '§七：这是用户当前明确提交的凭据，认证失败不自动删除');
    expect(store.saveCount, 1);
  });

  test('⑤ 明文口令不进长期 controller 状态（只留账号/学校）', () async {
    final events = <String>[];
    final store = _RecordingStore(events);
    final controller = _controller(
        store: store, repo: repo, api: _FakeLoginApi(events));
    addTearDown(controller.dispose);

    await controller.connect(_cred());

    expect(controller.credential?.account, 'student01');
    expect(controller.credential?.password, isEmpty,
        reason: '§八：长期状态不得持有明文口令');
  });

  test('⑥ 没有第二套凭据存储：settings.json 里没有口令字样', () async {
    final events = <String>[];
    final store = _RecordingStore(events);
    final controller = _controller(
        store: store, repo: repo, api: _FakeLoginApi(events));
    addTearDown(controller.dispose);

    await controller.connect(_cred());

    final files = <File>[];
    await for (final f in dir.list(recursive: true)) {
      if (f is File) files.add(f);
    }
    final raw = files.map((f) => f.readAsStringSync()).join('\n');
    expect(raw.contains(kFakePassword), isFalse);
    expect(raw.toLowerCase().contains('password'), isFalse);
    expect(raw.contains('student01'), isTrue,
        reason: '账号是非机密，应当随设置落盘（也证明设置文件确实写出来了）');
    expect(store.vault.keys.toList(), [CredentialStore.loginTarget],
        reason: '只允许写这一个条目');
  });

  test('⑦ §二十 反向审计：假口令不进 settings/logs/请求体/临时目录', () async {
    final events = <String>[];
    final store = _RecordingStore(events);
    final controller = _controller(
        store: store, repo: repo, api: _FakeLoginApi(events));
    addTearDown(controller.dispose);

    await controller.connect(_cred());

    // 日志（UI 内存日志）
    expect(controller.logs.any((l) => l.message.contains(kFakePassword)),
        isFalse);
    expect(controller.logs.any((l) => l.message.contains('password')), isFalse);
    // 设置文件 + 整个临时目录（任何文件里都不该出现明文）
    final hits = <String>[];
    await for (final f in dir.list(recursive: true)) {
      if (f is! File) continue;
      final text = await f.readAsString();
      if (text.contains(kFakePassword)) hits.add(f.path);
    }
    expect(hits, isEmpty, reason: '明文只允许存在于凭据库');
    expect(controller.lastError, isNull);
  });

  testWidgets('⑧ 提交后**立刻清空**口令输入框（账号保留）',
      timeout: const Timeout(Duration(seconds: 30)), (tester) async {
    final events = <String>[];
    final store = _RecordingStore(events);
    final controller = _controller(
        store: store, repo: repo, api: _FakeLoginApi(events));
    // ⚠ 不用 addTearDown：成功认证会起"延迟轮询"Timer，而 widget 测试的
    //   "仍有 Timer 未取消"断言发生在用例体内 —— 必须在体内显式 dispose。

    tester.view.physicalSize = const Size(800, 600);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    await tester.pumpWidget(_host(controller, const ConnectionPage()));
    await tester.pump();

    final fields = find.byType(TextFormField);
    expect(fields, findsNWidgets(2), reason: '账号 + 口令两个输入框');
    await tester.enterText(fields.at(0), 'student01');
    await tester.enterText(fields.at(1), kFakePassword);
    await tester.pump();

    await tester.tap(find.widgetWithText(FilledButton, '连接'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));

    final pwdField = tester.widget<TextFormField>(fields.at(1));
    final accountField = tester.widget<TextFormField>(fields.at(0));
    expect((pwdField.controller?.text ?? ''), isEmpty,
        reason: '§八：提交后立即清空口令，不留明文在表单里');
    expect(accountField.controller?.text, 'student01', reason: '账号保留');

    await tester.pumpWidget(const SizedBox.shrink());
    controller.dispose(); // 取消延迟轮询 Timer（见上面的注释）
  });

  test(
    '⑨ 真实 Win32 往返：写进凭据库 → 读回逐字一致 → 删干净（含明文不落盘）',
    skip: !(Platform.isWindows && Abi.current() == Abi.windowsX64)
        ? '仅 Windows x64 运行'
        : null,
    () async {
      const target = CredentialStore.loginTarget;
      final real = WindowsCredentialStore();
      final before = await real.read(target);
      addTearDown(() async {
        // 复原：把测试前那条放回去（没有就删掉测试写的那条）
        if (before != null) {
          await real.save(target,
              account: before.account, password: before.password);
        } else {
          await real.delete(target);
        }
      });

      final ok = await real.save(target,
          account: 'harness-student', password: kFakePassword);
      expect(ok, isTrue, reason: '真实 CredWriteW 应当成功');

      final read = await real.read(target);
      expect(read?.account, 'harness-student');
      expect(read?.password, kFakePassword);

      await real.delete(target);
      expect(await real.read(target), isNull);
    },
  );
}
