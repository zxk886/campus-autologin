import 'dart:convert';

import 'package:campus_net/app/close_behavior.dart';
import 'package:campus_net/core/models/app_settings.dart';
import 'package:campus_net/core/models/connection_config.dart';
import 'package:campus_net/core/models/connection_status.dart';
import 'package:campus_net/core/models/credential.dart';
import 'package:campus_net/core/services/credential_store.dart';
import 'package:campus_net/core/services/settings_repository.dart';
import 'package:campus_net/data/services/mock_autostart_service.dart';
import 'package:campus_net/data/services/mock_connection_service.dart';
import 'package:campus_net/data/services/mock_log_service.dart';
import 'package:campus_net/data/services/mock_network_service.dart';
import 'package:campus_net/data/services/mock_scenario.dart';
import 'package:campus_net/presentation/controllers/app_controller.dart';
import 'package:flutter_test/flutter_test.dart';

/// 记录写入次数的假仓储（可模拟写入失败）。
class _RecordingRepository implements SettingsRepository {
  AppSettings? saved;
  int saveCount = 0;
  bool failOnSave = false;
  AppSettings loadResult = AppSettings.defaults();

  @override
  Future<AppSettings> load() async => loadResult;

  @override
  Future<void> save(AppSettings settings) async {
    saveCount++;
    if (failOnSave) throw StateError('disk full');
    saved = settings;
  }

  @override
  void saveSync(AppSettings settings) {
    saveCount++;
    if (failOnSave) throw StateError('disk full');
    saved = settings;
  }
}

class _FakeCredentialStore implements CredentialStore {
  final Map<String, StoredCredential> vault = {};
  int saveCount = 0;
  bool failOnSave = false;

  @override
  Future<StoredCredential?> read(String target) async => vault[target];

  @override
  Future<bool> save(
    String target, {
    required String account,
    required String password,
  }) async {
    saveCount++;
    if (failOnSave) throw StateError('vault locked');
    vault[target] = StoredCredential(account: account, password: password);
    return true;
  }

  @override
  Future<void> delete(String target) async => vault.remove(target);
}

AppController _controller({
  SettingsRepository? repo,
  CredentialStore? store,
  AppSettings? initial,
  Credential? credential,
}) =>
    AppController(
      connectionService: MockConnectionService(),
      networkService: MockNetworkService(),
      logService: MockLogService(),
      autostartService: MockAutostartService(),
      settingsRepository: repo,
      credentialStore: store,
      initialSettings: initial,
      initialCredential: credential,
    );

Credential _cred(String password) => Credential(
      school: '测试大学',
      account: 'student01',
      password: password,
      autoLogin: true,
    );

void main() {
  setUp(() => MockScenario.current = MockScenario.normal);
  tearDown(() {
    MockScenario.current = MockScenario.normal;
    CloseBehavior.instance.toTray = true; // 全局单例复位
  });

  group('启动恢复', () {
    test('initialSettings 在构造期生效（首帧即最终值）', () {
      final controller = _controller(
        repo: _RecordingRepository(),
        initial: AppSettings.defaults().copyWith(
          closeToTray: false,
          nickname: '小张',
          textContrast: 0.4,
          connection: const ConnectionConfig(autoConnect: true),
          background: const BackgroundSettings(
            imagePath: 'assets/images/background/background.jpg',
            isAsset: true,
            alignmentX: -0.3,
            alignmentY: 0.1,
            scale: 1.25,
            overlayOpacity: 0.12,
            enabled: true,
            autoFocus: false,
          ),
        ),
      );
      addTearDown(controller.dispose);

      expect(controller.nickname, '小张');
      expect(controller.displayName, '小张');
      expect(controller.textContrast, 0.4);
      expect(controller.config.autoConnect, isTrue);
      expect(controller.background.scale, 1.25);
      expect(controller.background.alignment.x, closeTo(-0.3, 1e-9));
      expect(controller.background.autoFocus, isFalse);
      // 关闭行为写入 app 层单例
      expect(CloseBehavior.instance.toTray, isFalse);
    });

    test('背景图文件不存在 → 安全降级为默认背景（不崩溃）', () {
      final controller = _controller(
        repo: _RecordingRepository(),
        initial: AppSettings.defaults().copyWith(
          background: const BackgroundSettings(
            imagePath: r'C:\definitely\missing\image.png',
            isAsset: false,
            alignmentX: 0,
            alignmentY: 0,
            scale: 1.0,
            overlayOpacity: 0.1,
            enabled: true,
            autoFocus: true,
          ),
        ),
      );
      addTearDown(controller.dispose);

      expect(controller.background.imagePath, BackgroundSettings.defaults.imagePath);
      expect(controller.background.isAsset, isTrue);
    });

    test('initialCredential 直接可用（无需重新输入）', () {
      final controller = _controller(
        repo: _RecordingRepository(),
        credential: _cred('secret'),
      );
      addTearDown(controller.dispose);
      expect(controller.credential?.account, 'student01');
      expect(controller.credential?.password, 'secret');
    });
  });

  group('设置更新 → 持久化', () {
    test('离散设置（昵称 / 开关）立即保存', () async {
      final repo = _RecordingRepository();
      final controller = _controller(repo: repo);
      addTearDown(controller.dispose);

      controller.updateNickname('新昵称');
      await Future<void>.delayed(Duration.zero);
      expect(repo.saved?.nickname, '新昵称');

      controller.updateConfig(const ConnectionConfig(autoConnect: true));
      await Future<void>.delayed(Duration.zero);
      expect(repo.saved?.connection.autoConnect, isTrue);
    });

    test('滑杆类连续设置：防抖合并为一次写入，且写入最后值', () async {
      final repo = _RecordingRepository();
      final controller = _controller(repo: repo);
      addTearDown(controller.dispose);

      for (var i = 1; i <= 10; i++) {
        controller.updateTextContrast(i / 10);
      }
      expect(repo.saveCount, 0); // 拖动期间不写盘

      await Future<void>.delayed(const Duration(milliseconds: 600));
      expect(repo.saveCount, 1); // 合并为一次
      expect(repo.saved?.textContrast, closeTo(1.0, 1e-9));
    });

    test('内存状态立即更新，持久化异步完成', () async {
      final repo = _RecordingRepository();
      final controller = _controller(repo: repo);
      addTearDown(controller.dispose);

      controller.updateNickname('立刻可见');
      expect(controller.nickname, '立刻可见'); // 不等待磁盘
      await Future<void>.delayed(Duration.zero);
      expect(repo.saved?.nickname, '立刻可见');
    });

    test('保存失败 → 内存状态保持，不抛出', () async {
      final repo = _RecordingRepository()..failOnSave = true;
      final controller = _controller(repo: repo);
      addTearDown(controller.dispose);

      controller.updateNickname('disk-full');
      await Future<void>.delayed(Duration.zero);

      expect(controller.nickname, 'disk-full'); // 体验不受影响
      expect(repo.saveCount, 1);
    });

    test('关闭行为变化 → 自动落盘', () async {
      final repo = _RecordingRepository();
      final controller = _controller(repo: repo);
      addTearDown(controller.dispose);

      CloseBehavior.instance.toTray = false;
      await Future<void>.delayed(Duration.zero);
      expect(repo.saved?.closeToTray, isFalse);
    });

    test('无仓储（降级模式）→ 全部操作正常且不抛出', () async {
      final controller = _controller();
      addTearDown(controller.dispose);
      controller.updateNickname('no-repo');
      controller.updateTextContrast(0.3);
      await controller.flushSettings();
      expect(controller.nickname, 'no-repo');
    });
  });

  group('凭据：密码不进 settings.json / 不进日志', () {
    test('登录成功 → 账号进 settings.json，密码进凭据库', () async {
      final repo = _RecordingRepository();
      final store = _FakeCredentialStore();
      final controller = _controller(repo: repo, store: store);
      addTearDown(controller.dispose);

      await controller.connect(_cred('secret-123'));

      expect(controller.status, ConnectionStatus.connected);
      // settings.json 侧：有账号、无密码
      final json = jsonEncode(repo.saved!.toJson());
      expect(repo.saved!.account, 'student01');
      expect(repo.saved!.school, '测试大学');
      expect(json.contains('secret-123'), isFalse);
      expect(json.toLowerCase().contains('password'), isFalse);
      // 凭据库侧：密码已写入
      expect(store.saveCount, 1);
      expect(store.vault[CredentialStore.loginTarget]?.password, 'secret-123');
      // 日志侧：任何一行都不含密码
      expect(controller.logs.any((l) => l.message.contains('secret-123')), isFalse);
    });

    test('登录失败 → **保留**刚写入的最新凭据（不自动删除）', () async {
      final repo = _RecordingRepository();
      final store = _FakeCredentialStore();
      final controller = _controller(repo: repo, store: store);
      addTearDown(controller.dispose);

      await controller.connect(_cred('error')); // Mock 失败场景

      expect(controller.status, ConnectionStatus.error);
      // §七：凭据在**认证之前**就已写入（后端要从那里读），认证失败**不撤销**它 ——
      // 那是用户当前明确提交的凭据，下次 Connect 会用新输入覆盖。
      expect(store.saveCount, 1);
      expect(store.vault[CredentialStore.loginTarget]?.password, 'error');
      expect(repo.saved?.account, 'student01');
    });

    test('凭据库写不进去 → **不发起认证**，并给出 Unable to save credentials', () async {
      final repo = _RecordingRepository();
      final store = _FakeCredentialStore()..failOnSave = true;
      final controller = _controller(repo: repo, store: store);
      addTearDown(controller.dispose);

      await controller.connect(_cred('secret-456'));

      // §六：继续认证只会让后端读到旧口令 → 用户看到"登录失败"、真因却是没保存。
      expect(controller.status, ConnectionStatus.error);
      expect(controller.lastError, startsWith('Unable to save credentials'));
      expect(controller.status, isNot(ConnectionStatus.connected));
    });
  });
}
