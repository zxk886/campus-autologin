import 'dart:io';

import 'package:campus_net/core/models/app_settings.dart';
import 'package:campus_net/core/services/settings_repository.dart';
import 'package:campus_net/data/services/file_settings_repository.dart';
import 'package:campus_net/data/services/mock_autostart_service.dart';
import 'package:campus_net/data/services/mock_connection_service.dart';
import 'package:campus_net/data/services/mock_log_service.dart';
import 'package:campus_net/data/services/mock_network_service.dart';
import 'package:campus_net/data/services/mock_scenario.dart';
import 'package:campus_net/presentation/controllers/app_controller.dart';
import 'package:flutter_test/flutter_test.dart';

/// 记录写入内容 / 次数 / 顺序的假仓储（可模拟慢写与失败）。
///
/// `writes` 是按**完成顺序**追加的，用来断言「最终持久化状态 = 最终内存状态」。
class _SpyRepository implements SettingsRepository {
  final List<AppSettings> writes = [];
  int asyncSaveCount = 0;
  int syncSaveCount = 0;
  bool failOnAsyncSave = false;
  bool failOnSyncSave = false;
  Duration writeDelay = Duration.zero;

  AppSettings? get last => writes.isEmpty ? null : writes.last;

  @override
  Future<AppSettings> load() async => AppSettings.defaults();

  @override
  Future<void> save(AppSettings settings) async {
    if (writeDelay > Duration.zero) {
      await Future<void>.delayed(writeDelay);
    }
    asyncSaveCount++;
    if (failOnAsyncSave) throw StateError('disk full (async)');
    writes.add(settings);
  }

  @override
  void saveSync(AppSettings settings) {
    syncSaveCount++;
    if (failOnSyncSave) throw StateError('disk full (sync)');
    writes.add(settings);
  }
}

AppController _controller(SettingsRepository repo) => AppController(
      connectionService: MockConnectionService(),
      networkService: MockNetworkService(),
      logService: MockLogService(),
      autostartService: MockAutostartService(),
      settingsRepository: repo,
      initialSettings: AppSettings.defaults(),
    );

void main() {
  setUp(() => MockScenario.current = MockScenario.normal);

  group('save pending → flush', () {
    test('1) 修改后立即 flush：同步落盘，不等待 400ms 防抖', () {
      final repo = _SpyRepository();
      final controller = _controller(repo);

      controller.updateTextContrast(0.6);
      expect(repo.writes, isEmpty); // 防抖窗口内尚未写盘

      controller.flushSettingsSync(); // 退出：同步 flush
      expect(repo.syncSaveCount, 1);
      expect(repo.last!.textContrast, 0.6); // 立刻可读，无需等待

      controller.dispose();
      expect(repo.writes.length, 1); // dispose 不产生重复写入
    });

    test('2) 多次快速修改后只保存最终值', () {
      final repo = _SpyRepository();
      final controller = _controller(repo);

      for (final v in [0.1, 0.3, 0.5, 0.7, 0.9]) {
        controller.updateTextContrast(v);
      }
      controller.flushSettingsSync();

      expect(repo.writes.length, 1); // 合并为一次
      expect(repo.last!.textContrast, closeTo(0.9, 1e-9));
      controller.dispose();
    });

    test('3) 已经 debounce 落盘后再 flush：无变化 → 不重复写入', () async {
      final repo = _SpyRepository();
      final controller = _controller(repo);

      controller.updateTextContrast(0.5);
      await Future<void>.delayed(const Duration(milliseconds: 600));
      expect(repo.asyncSaveCount, 1);

      controller.flushSettingsSync();
      controller.dispose();
      expect(repo.writes.length, 1); // 未产生第二次写入
    });

    test('4) 保存失败：不抛出、内存不回滚，恢复后可补写', () async {
      // 异步立即保存与同步退出 flush 都失败
      final repo = _SpyRepository()
        ..failOnAsyncSave = true
        ..failOnSyncSave = true;
      final controller = _controller(repo);

      controller.updateNickname('验收昵称');
      await Future<void>.delayed(Duration.zero); // 让异步立即保存跑完（失败）
      expect(() => controller.flushSettingsSync(), returnsNormally);
      expect(repo.writes, isEmpty);
      expect(controller.nickname, '验收昵称'); // 内存状态不受影响

      // 失败不会污染「已落盘」标记 → 之后仍能补写成功
      repo
        ..failOnAsyncSave = false
        ..failOnSyncSave = false;
      controller.flushSettingsSync();
      expect(repo.last!.nickname, '验收昵称');
      controller.dispose();
    });

    test('4b) 异步保存失败：同样不抛出且可重试', () async {
      final repo = _SpyRepository()..failOnAsyncSave = true;
      final controller = _controller(repo);

      controller.updateTextContrast(0.33);
      await Future<void>.delayed(const Duration(milliseconds: 600));
      expect(repo.writes, isEmpty);

      repo.failOnAsyncSave = false;
      controller.flushSettingsSync();
      expect(repo.last!.textContrast, closeTo(0.33, 1e-9));
      controller.dispose();
    });

    test('5) 退出生命周期：dispose 补齐挂起写入，且计时器不再触发', () async {
      final repo = _SpyRepository();
      final controller = _controller(repo);

      controller.updateTextContrast(0.95); // 防抖挂起
      controller.dispose(); // 退出

      expect(repo.writes.length, 1);
      expect(repo.last!.textContrast, closeTo(0.95, 1e-9));

      await Future<void>.delayed(const Duration(milliseconds: 600));
      expect(repo.writes.length, 1); // 已 dispose：计时器不会再写
    });

    test('6) 超过防抖窗口后关闭：内容一致 → 不重复写入', () async {
      final repo = _SpyRepository();
      final controller = _controller(repo);

      controller.updateTextContrast(0.7);
      await Future<void>.delayed(const Duration(milliseconds: 600));
      expect(repo.asyncSaveCount, 1);

      controller.flushSettingsSync(); // 关闭
      controller.dispose();
      expect(repo.writes.length, 1);
    });

    test('7) 保存任务正在执行时关闭：不丢最终值、不回退、不抛出', () async {
      // 慢写：模拟「异步写尚未完成就退出」
      final repo = _SpyRepository()
        ..writeDelay = const Duration(milliseconds: 300);
      final controller = _controller(repo);

      controller.updateTextContrast(0.45);
      await Future<void>.delayed(const Duration(milliseconds: 450)); // 已进入写
      expect(repo.writes, isEmpty); // 慢写还没完成

      controller.flushSettingsSync(); // 关闭：同步写最终值
      expect(repo.last!.textContrast, closeTo(0.45, 1e-9));

      await Future<void>.delayed(const Duration(milliseconds: 500)); // 慢写完成
      // 最终持久化状态 == 最终内存状态（旧写入不会把结果回退）
      expect(repo.last!.textContrast, closeTo(controller.textContrast, 1e-9));
      controller.dispose();
    });

    test('8) 无仓储（降级）：flush 安全空操作', () {
      final controller = AppController(
        connectionService: MockConnectionService(),
        networkService: MockNetworkService(),
        logService: MockLogService(),
        autostartService: MockAutostartService(),
      );
      controller.updateTextContrast(0.4);
      expect(() => controller.flushSettingsSync(), returnsNormally);
      controller.dispose();
    });
  });

  group('真实文件仓储（退出 → 重启）', () {
    late Directory dir;

    setUp(() async {
      dir = await Directory.systemTemp.createTemp('campus_flush_test');
    });

    tearDown(() async {
      if (await dir.exists()) await dir.delete(recursive: true);
    });

    File settingsFile() =>
        File('${dir.path}${Platform.pathSeparator}settings.json');

    test('save() 内部为同步原子写 → 不存在「写入中」竞态窗口', () async {
      final repo = FileSettingsRepository(baseDirectory: dir);
      final future = repo.save(AppSettings.defaults().copyWith(nickname: 'Sync'));

      // 尚未 await，文件已经写好：证明写入是同步完成的
      expect(settingsFile().existsSync(), isTrue);
      expect(settingsFile().readAsStringSync().contains('Sync'), isTrue);
      expect(dir.listSync().where((e) => e.path.endsWith('.tmp')), isEmpty);
      await future;
    });

    test('滑杆改动 → 立即 flush（模拟点 X 退出）→ 重新 load 得到最终值', () async {
      final repo = FileSettingsRepository(baseDirectory: dir);
      final controller = AppController(
        connectionService: MockConnectionService(),
        networkService: MockNetworkService(),
        logService: MockLogService(),
        autostartService: MockAutostartService(),
        settingsRepository: repo,
        initialSettings: AppSettings.defaults(),
      );

      controller.updateTextContrast(0.77); // 防抖挂起（< 400ms 就退出）
      controller.flushSettingsSync(); // 退出兜底

      final reloaded = await repo.load(); // 等价「重新启动」
      expect(reloaded.textContrast, closeTo(0.77, 1e-9));
      controller.dispose();
    });

    test('超过防抖窗口后退出：文件内容与内存一致且无 .tmp 残留', () async {
      final repo = FileSettingsRepository(baseDirectory: dir);
      final controller = AppController(
        connectionService: MockConnectionService(),
        networkService: MockNetworkService(),
        logService: MockLogService(),
        autostartService: MockAutostartService(),
        settingsRepository: repo,
        initialSettings: AppSettings.defaults(),
      );

      controller.updateNickname('防抖后退出');
      await Future<void>.delayed(const Duration(milliseconds: 600));
      controller.flushSettingsSync();
      controller.dispose();

      final reloaded = await repo.load();
      expect(reloaded.nickname, '防抖后退出');
      expect(dir.listSync().where((e) => e.path.endsWith('.tmp')), isEmpty);
    });
  });
}
