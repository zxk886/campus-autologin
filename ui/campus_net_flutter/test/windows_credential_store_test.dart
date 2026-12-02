import 'dart:convert';
import 'dart:ffi';
import 'dart:io';

import 'package:campus_net/core/models/app_settings.dart';
import 'package:campus_net/core/models/credential.dart';
import 'package:campus_net/core/services/credential_store.dart';
import 'package:campus_net/data/services/mock_autostart_service.dart';
import 'package:campus_net/data/services/mock_connection_service.dart';
import 'package:campus_net/data/services/mock_log_service.dart';
import 'package:campus_net/data/services/mock_network_service.dart';
import 'package:campus_net/data/services/mock_scenario.dart';
import 'package:campus_net/data/services/windows_credential_store.dart';
import 'package:campus_net/core/services/settings_repository.dart';
import 'package:campus_net/presentation/controllers/app_controller.dart';
import 'package:flutter_test/flutter_test.dart';

/// 仅在本机具备 Windows 凭据管理器能力时运行（x64）。
bool get _supported => Platform.isWindows && Abi.current() == Abi.windowsX64;

/// 测试专用 target：不污染应用真实登录项，跑完即删。
const String _testTarget = 'CampusLink/unittest-credential';

class _MemoryRepository implements SettingsRepository {
  AppSettings? saved;
  @override
  Future<AppSettings> load() async => AppSettings.defaults();
  @override
  Future<void> save(AppSettings settings) async => saved = settings;
  @override
  void saveSync(AppSettings settings) => saved = settings;
}

void main() {
  tearDownAll(() async {
    if (_supported) {
      await WindowsCredentialStore().delete(_testTarget);
      await WindowsCredentialStore().delete(CredentialStore.loginTarget);
    }
  });

  group('WindowsCredentialStore（真实系统凭据管理器）', () {
    test('save → read → overwrite → delete', () async {
      if (!_supported) return;
      final store = WindowsCredentialStore();
      await store.delete(_testTarget); // 确保初始干净

      expect(await store.read(_testTarget), isNull);

      await store.save(_testTarget, account: 'student01', password: 'p@ss-密码-01');
      var read = await store.read(_testTarget);
      expect(read, isNotNull);
      expect(read!.account, 'student01');
      expect(read.password, 'p@ss-密码-01');

      // 覆盖写入
      await store.save(_testTarget, account: 'student02', password: 'new-secret');
      read = await store.read(_testTarget);
      expect(read!.account, 'student02');
      expect(read.password, 'new-secret');

      // 删除
      await store.delete(_testTarget);
      expect(await store.read(_testTarget), isNull);
    });

    test('读取不存在的 target → null（不抛出）', () async {
      if (!_supported) return;
      expect(await WindowsCredentialStore().read('CampusLink/no-such-entry'), isNull);
    });

    test('删除不存在的 target → 静默处理（不抛出）', () async {
      if (!_supported) return;
      await expectLater(
        WindowsCredentialStore().delete('CampusLink/no-such-entry'),
        completes,
      );
    });

    test('跨实例可读回（模拟「退出 → 重启」后的恢复）', () async {
      if (!_supported) return;
      await WindowsCredentialStore().save(
        _testTarget,
        account: 'student01',
        password: 'persisted-secret',
      );

      // 新的实例 + 重新初始化 FFI 绑定（等价于进程重启后的读取路径）
      WindowsCredentialStore.resetForTest();
      final restored = await WindowsCredentialStore().read(_testTarget);
      expect(restored?.account, 'student01');
      expect(restored?.password, 'persisted-secret');

      await WindowsCredentialStore().delete(_testTarget);
    });
  });

  group('端到端：密码只进凭据库', () {
    test('登录成功 → 密码在系统凭据库，settings.json 与日志均无密码', () async {
      if (!_supported) return;
      MockScenario.current = MockScenario.normal;
      addTearDown(() => MockScenario.current = MockScenario.normal);

      final repo = _MemoryRepository();
      final controller = AppController(
        connectionService: MockConnectionService(),
        networkService: MockNetworkService(),
        logService: MockLogService(),
        autostartService: MockAutostartService(),
        settingsRepository: repo,
        credentialStore: WindowsCredentialStore(),
      );
      addTearDown(controller.dispose);

      const password = 'real-secret-9527';
      await controller.connect(Credential(
        school: '测试大学',
        account: 'student01',
        password: password,
        autoLogin: true,
      ));

      // 1) settings.json 侧
      final json = jsonEncode(repo.saved!.toJson());
      expect(repo.saved!.account, 'student01');
      expect(json.contains(password), isFalse);
      expect(json.toLowerCase().contains('password'), isFalse);

      // 2) 系统凭据库侧（真实 API 读回）
      final stored = await WindowsCredentialStore().read(CredentialStore.loginTarget);
      expect(stored?.account, 'student01');
      expect(stored?.password, password);

      // 3) 日志侧
      expect(controller.logs.any((l) => l.message.contains(password)), isFalse);
    });
  });
}
