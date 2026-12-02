/// v1.1 GAP-04「修改账号后不能继续拿旧密码认证」的回归测试。
///
/// ## 病根（实证）
///
/// `connect()` 的顺序是「写凭据库 → 凭据权威迁移 → 认证」，而
/// `_saveCredentialBeforeLogin()` 在**口令为空时直接跳过写入**、却**不区分
/// 账号有没有变**；于是 `_syncCredentialToAuthority()` 仍然会跑，而后端
/// `cmd_migrate_credential_authority` 的迁移来源正是**凭据库里那份旧凭据**
/// （`read_wincred()`），它还会把 `conf["username"]` 一起覆盖成旧账号。
/// ⇒ 用户改了账号、没给新口令，程序**静默地**继续用旧凭据认证，且毫无提示。
///
/// ## 本轮定的语义（凭据完整性原则）
///
///     username 与 password 必须来自**同一份当前有效凭据**；
///     「账号变了 + 没给新口令」⇒ 停下，让用户重新输入口令。
///     「账号没变 + 没给口令」⇒ 沿用已存凭据（不能误报）。
///
/// 变异验证（M1/M2/M3）见各条 reason —— 删掉实现就会红。
library;

import 'dart:io';

import 'package:campus_net/core/models/app_settings.dart';
import 'package:campus_net/core/models/connection_status.dart';
import 'package:campus_net/core/models/credential.dart';
import 'package:campus_net/core/models/login_outcome.dart';
import 'package:campus_net/core/services/credential_authority_sync.dart';
import 'package:campus_net/core/services/credential_store.dart';
import 'package:campus_net/core/services/login_api.dart';
import 'package:campus_net/core/services/settings_repository.dart';
import 'package:campus_net/data/services/mock_connection_service.dart';
import 'package:campus_net/data/services/mock_log_service.dart';
import 'package:campus_net/data/services/mock_network_service.dart';
import 'package:campus_net/presentation/controllers/app_controller.dart';
import 'package:flutter_test/flutter_test.dart';

/* ------------------------------------------------------------------ 替身 */

/// 记录读写的假凭据库（= WinCred `CampusLink/login`）。
class _RecordingStore implements CredentialStore {
  _RecordingStore({StoredCredential? stored}) : _stored = stored;

  StoredCredential? _stored;
  int saveCount = 0;
  int readCount = 0;
  bool failWrite = false;

  StoredCredential? get stored => _stored;

  @override
  Future<StoredCredential?> read(String target) async {
    readCount++;
    return _stored;
  }

  @override
  Future<bool> save(
    String target, {
    required String account,
    required String password,
  }) async {
    saveCount++;
    if (failWrite) return false;
    _stored = StoredCredential(account: account, password: password);
    return true;
  }

  @override
  Future<void> delete(String target) async => _stored = null;
}

/// 记录调用的假权威同步（= `--migrate-credential-authority`）。
class _RecordingSync implements CredentialAuthoritySync {
  int calls = 0;
  String? error;

  @override
  Future<String?> syncToAuthority() async {
    calls++;
    return error;
  }
}

/// 记录调用的假认证（= `POST /api/login`）。
class _RecordingLoginApi implements LoginApi {
  int calls = 0;
  bool ok = true;

  @override
  bool get disconnectSupported => false;

  @override
  Future<LoginOutcome> login({bool force = true}) async {
    calls++;
    return LoginOutcome(
      ok: ok,
      rc: ok ? 0 : 3,
      rcText: ok ? '完成' : '失败',
      force: force,
      lastResult: ok ? 'login-ok' : 'failed',
      kind: ok ? LoginOutcomeKind.success : LoginOutcomeKind.failed,
      watchRunning: true,
    );
  }
}

class _RecordingRepo implements SettingsRepository {
  AppSettings? saved;
  int saveCount = 0;

  @override
  Future<AppSettings> load() async => AppSettings.defaults();

  @override
  Future<void> save(AppSettings settings) async {
    saveCount++;
    saved = settings;
  }

  @override
  void saveSync(AppSettings settings) {
    saveCount++;
    saved = settings;
  }
}

AppController _controller({
  _RecordingStore? store,
  _RecordingSync? sync,
  _RecordingLoginApi? api,
  _RecordingRepo? repo,
  Credential? initial,
}) =>
    AppController(
      connectionService: MockConnectionService(),
      networkService: MockNetworkService(),
      logService: MockLogService(),
      settingsRepository: repo,
      credentialStore: store,
      credentialAuthoritySync: sync,
      loginApi: api,
      initialSettings: AppSettings.defaults(),
      initialCredential: initial,
    );

/// 提交用的凭据（口令可为空 = 用户没重新输入）。
Credential _submit({required String account, required String password}) =>
    Credential(
      school: '测试学校',
      account: account,
      password: password,
      autoLogin: false,
    );

/// 全程**不留任何内部细节**的文案要求（§十六）。
void expectNoInternalLeak(String? message) {
  final text = (message ?? '').toLowerCase();
  for (final leak in <String>['wincred', 'dpapi', 'credentialstore', 'config.json']) {
    expect(text.contains(leak), isFalse, reason: '错误文案不得暴露内部安全细节');
  }
}

void main() {
  /* ------------------------------------------------- G4-1：账号变 + 空口令 */

  test('G4-1：账号改了、口令为空 → 不写凭据库、不迁移、不认证，并提示重新输入密码', () async {
    final store = _RecordingStore(
      stored: const StoredCredential(account: 'old-account', password: 'old-pwd'),
    );
    final sync = _RecordingSync();
    final api = _RecordingLoginApi();
    final repo = _RecordingRepo();
    final controller = _controller(
      store: store,
      sync: sync,
      api: api,
      repo: repo,
      // 启动恢复出来的凭据（口令已被 §八 清空，账号仍是当前生效的那个）
      initial: _submit(account: 'old-account', password: ''),
    );
    addTearDown(controller.dispose);

    await controller.connect(_submit(account: 'new-account', password: ''));

    expect(store.saveCount, 0, reason: 'M1 判据：没有新口令就不许写凭据库');
    expect(sync.calls, 0, reason: 'M1 判据：更不许拿旧凭据去刷权威位置');
    expect(api.calls, 0, reason: 'M2 判据：绝不能用"新账号 + 旧口令"发起认证');
    expect(controller.status, ConnectionStatus.error);
    expect(controller.lastError, isNotNull);
    expect(controller.lastError, contains('重新输入密码'));
    expectNoInternalLeak(controller.lastError);
    // 界面不该把新账号记成"已生效"：既没落 settings，也没进内存凭据
    expect(repo.saved?.account ?? '', isNot('new-account'));
    expect(controller.credential?.account, 'old-account');
    // 凭据库原封不动（没有被"新账号 + 旧口令"覆盖）
    expect(store.stored!.account, 'old-account');
    expect(store.stored!.password, 'old-pwd');
  });

  test('G4-5：任何"新账号 + 空口令"的重复提交都不会拼出新账号+旧口令，也不会认证', () async {
    final store = _RecordingStore(
      stored: const StoredCredential(account: 'a', password: 'p'),
    );
    final api = _RecordingLoginApi();
    final sync = _RecordingSync();
    final controller = _controller(
      store: store,
      api: api,
      sync: sync,
      initial: _submit(account: 'a', password: ''),
    );
    addTearDown(controller.dispose);

    for (final account in <String>['b', 'c', 'd']) {
      await controller.connect(_submit(account: account, password: ''));
      // 存储里永远不该出现 (新账号, 旧口令) 这种组合
      expect('${store.stored!.account}|${store.stored!.password}', 'a|p');
    }
    expect(api.calls, 0);
    expect(sync.calls, 0);
  });

  test('G4-7：根本没有可用凭据 + 空口令 → 同样停下（没有可复用的完整凭据）', () async {
    final store = _RecordingStore(); // 凭据库空
    final api = _RecordingLoginApi();
    final sync = _RecordingSync();
    final controller = _controller(store: store, api: api, sync: sync);
    addTearDown(controller.dispose);

    await controller.connect(_submit(account: 'a', password: ''));

    expect(store.saveCount, 0);
    expect(sync.calls, 0);
    expect(api.calls, 0);
    expect(controller.status, ConnectionStatus.error);
    expect(controller.lastError, contains('重新输入密码'));
  });

  /* ------------------------------------------- G4-2 / G4-4：给了口令就照走 */

  test('G4-2：新账号 + 新口令 → 写凭据库 + 权威同步 + 用新凭据认证', () async {
    final store = _RecordingStore(
      stored: const StoredCredential(account: 'old-account', password: 'old-pwd'),
    );
    final sync = _RecordingSync();
    final api = _RecordingLoginApi();
    final controller = _controller(
      store: store,
      sync: sync,
      api: api,
      initial: _submit(account: 'old-account', password: ''),
    );
    addTearDown(controller.dispose);

    await controller.connect(_submit(account: 'new-account', password: 'new-pwd'));

    expect(store.saveCount, 1);
    expect(store.stored!.account, 'new-account');
    expect(store.stored!.password, 'new-pwd');
    expect(sync.calls, 1, reason: '完整的新凭据才允许刷进权威位置');
    expect(api.calls, 1);
    expect(controller.status, ConnectionStatus.connected);
    expect(controller.credential?.account, 'new-account');
  });

  test('G4-4：账号没变、只改口令 → GAP-1 原行为不回归', () async {
    final store = _RecordingStore(
      stored: const StoredCredential(account: 'a', password: 'old-pwd'),
    );
    final sync = _RecordingSync();
    final api = _RecordingLoginApi();
    final controller = _controller(store: store, sync: sync, api: api);
    addTearDown(controller.dispose);

    await controller.connect(_submit(account: 'a', password: 'new-pwd'));

    expect(store.saveCount, 1);
    expect(store.stored!.password, 'new-pwd');
    expect(sync.calls, 1, reason: 'GAP-1：新口令必须刷进 config DPAPI 权威位置');
    expect(api.calls, 1);
    expect(controller.status, ConnectionStatus.connected);
  });

  /* --------------------------------------- G4-3：空口令 + 账号未变 → 不误报 */

  test('G4-3：账号未变 + 口令为空 + 已存有效凭据 → 沿用现有凭据，不误报', () async {
    final store = _RecordingStore(
      stored: const StoredCredential(account: 'a', password: 'p'),
    );
    final sync = _RecordingSync();
    final api = _RecordingLoginApi();
    final controller = _controller(
      store: store,
      sync: sync,
      api: api,
      // 快捷连接路径：内存凭据的口令在认证成功后被清空（§八）
      initial: _submit(account: 'a', password: ''),
    );
    addTearDown(controller.dispose);

    await controller.connect(_submit(account: 'a', password: ''));

    expect(store.saveCount, 0, reason: '没有新口令 → 不重复写凭据库');
    expect(sync.calls, 1, reason: '仍走既有同步（后端里那份已是目标状态 ⇒ 幂等）');
    expect(api.calls, 1, reason: '账号没变 ⇒ 继续认证，不能误报"请重新输入密码"');
    expect(controller.status, ConnectionStatus.connected);
    expect(controller.lastError, isNull);
  });

  /* --------------------------------------------------- G4-6：同步失败不认证 */

  test('G4-6：权威同步失败 → 绝不发起认证（GAP-1 语义不回归）', () async {
    final store = _RecordingStore(
      stored: const StoredCredential(account: 'a', password: 'old-pwd'),
    );
    final sync = _RecordingSync()..error = '写入 config.json 失败（配置写锁被占用）';
    final api = _RecordingLoginApi();
    final controller = _controller(store: store, sync: sync, api: api);
    addTearDown(controller.dispose);

    await controller.connect(_submit(account: 'a', password: 'new-pwd'));

    expect(store.saveCount, 1);
    expect(sync.calls, 1);
    expect(api.calls, 0, reason: 'M3 判据：同步失败仍去认证 = 用旧口令认证');
    expect(controller.status, ConnectionStatus.error);
    expect(controller.lastError, contains('Unable to save credentials'));
  });

  test('凭据库写入失败 → 同样不认证（既有硬化不回归）', () async {
    final store = _RecordingStore()..failWrite = true;
    final sync = _RecordingSync();
    final api = _RecordingLoginApi();
    final controller = _controller(store: store, sync: sync, api: api);
    addTearDown(controller.dispose);

    await controller.connect(_submit(account: 'a', password: 'p'));

    expect(store.saveCount, 1);
    expect(sync.calls, 0);
    expect(api.calls, 0);
    expect(controller.status, ConnectionStatus.error);
  });

  test('停在"凭据不完整"时不会卡住后续重试（可再次提交完整凭据）', () async {
    final store = _RecordingStore(
      stored: const StoredCredential(account: 'a', password: 'p'),
    );
    final sync = _RecordingSync();
    final api = _RecordingLoginApi();
    final controller = _controller(store: store, sync: sync, api: api);
    addTearDown(controller.dispose);

    await controller.connect(_submit(account: 'b', password: ''));
    expect(controller.loginInFlight, isFalse, reason: '不能把界面永久卡在认证中');
    expect(api.calls, 0);

    await controller.connect(_submit(account: 'b', password: 'p2'));
    expect(api.calls, 1);
    expect(controller.status, ConnectionStatus.connected);
    expect(store.stored!.account, 'b');
    expect(store.stored!.password, 'p2');
  });

  /* --------------------------------------------------------- 静态审计（§二十一） */

  test('启动装配不留"settings 账号 + 凭据库口令"的组合路径', () {
    final main = File('lib/main.dart').readAsStringSync();
    expect(
      main.contains('stored.account.isEmpty ? initialSettings.account'),
      isFalse,
      reason: '账号与口令必须同源；这条回退会拼出「新账号 + 旧口令」',
    );
    expect(main.contains('account: stored.account'), isTrue,
        reason: '恢复出来的凭据必须直接使用凭据库里那份账号');
  });
}