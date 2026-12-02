/// v1.1 GAP-01 + GAP-02「自动连接控制」：**真启停 + 真状态回写**的回归测试。
///
/// 本文件钉住三件在改造前**不成立**的事，防止退化：
///
/// 1. **开关真的启停守望**：`enable()` 必须真的发出 `--watch`（分离式），
///    `disable()` 必须真的执行 `--watch-stop` —— 不是只改一个本地 bool；
/// 2. **命令成功 ≠ 功能成功**：`enable()` 必须回读真实状态，拿不到
///    `watch_running` 就判失败（§十一）；`disable()` 必须看退出码语义 +
///    复核真实状态（§十三）；
/// 3. **失败不伪装**：控制器在失败时**不写意图**、界面不画成 ON/OFF（§十三/§十五）。
///
/// 变异验证（M1/M2/M3）见文件末尾的 `mutation` 说明 —— 三个测试各钉一个
/// 关键实现点，删掉实现就会红。
library;

import 'dart:io';

import 'package:campus_net/core/models/app_settings.dart';
import 'package:campus_net/core/models/backend_snapshot.dart';
import 'package:campus_net/core/models/connection_config.dart';
import 'package:campus_net/core/services/auto_connect_control_service.dart';
import 'package:campus_net/core/services/backend_failure.dart';
import 'package:campus_net/core/services/backend_status_service.dart';
import 'package:campus_net/core/services/settings_repository.dart';
import 'package:campus_net/data/services/mock_auto_connect_control_service.dart';
import 'package:campus_net/data/services/mock_connection_service.dart';
import 'package:campus_net/data/services/mock_log_service.dart';
import 'package:campus_net/data/services/mock_network_service.dart';
import 'package:campus_net/data/services/real_auto_connect_control_service.dart';
import 'package:campus_net/data/services/real_credential_purge_service.dart';
import 'package:campus_net/presentation/controllers/app_controller.dart';
import 'package:flutter_test/flutter_test.dart';

/* ------------------------------------------------------------------ 替身 */

class _RecordingRepository implements SettingsRepository {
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

/// 假后端状态源：可切换 `watch_running`，也可让它"整个后端不可达"。
class _FakeStatusService implements BackendStatusService {
  _FakeStatusService({this.watchRunning = false});

  bool watchRunning;
  BackendFailure? failure;

  @override
  Future<BackendSnapshot> fetchStatus({bool deep = false}) async {
    final f = failure;
    if (f != null) throw f;
    return _snapshot(watchRunning: watchRunning);
  }

  @override
  Future<Duration> measureLatency() async => const Duration(milliseconds: 5);
}

BackendSnapshot _snapshot({required bool watchRunning}) => BackendSnapshot(
      deep: false,
      ssid: 'CampusWiFi',
      ip: '10.0.0.5',
      wifiText: 'WiFi 已连接',
      online: true,
      verdict: 'online',
      detail: '',
      gateway: '10.0.0.1',
      dns: '未测',
      https: '未测',
      portal: 'known',
      portalText: '已识别',
      lastResult: 'online',
      lastResultText: '已在线',
      lastLoginAt: null,
      loginCount: 0,
      lastError: '',
      watchRunning: watchRunning,
      watchPhase: watchRunning ? 'NOT_CAMPUS' : 'STOPPED',
      watchStale: false,
      dbOk: true,
      dbText: 'ok',
      autostartOk: true,
      autostartText: '已注册',
      autostartMode: 'task',
      ocrOk: true,
      ocrText: '可用',
      healthy: true,
      badItems: const [],
      generatedAt: DateTime(2026, 10, 7, 12),
      latency: null,
      latencyMeasured: false,
    );

AppController _controller({
  SettingsRepository? repo,
  AutoConnectControlService? autoConnect,
  BackendStatusService? status,
}) =>
    AppController(
      connectionService: MockConnectionService(),
      networkService: MockNetworkService(),
      logService: MockLogService(),
      settingsRepository: repo,
      backendStatus: status,
      autoConnectControl: autoConnect,
    );

/* ------------------------------------------------------- 真实实现的定位夹具 */

late Directory _tmp;

/// 造一个"像后端安装目录"的临时根（判据 = 含 `src/autologin.py`）。
Future<Directory> _makeFakeRoot({
  bool withVenv = true,
  bool venvWindowless = true,
  String? hint,
}) async {
  final sep = Platform.pathSeparator;
  final root = Directory('${_tmp.path}${sep}root');
  await Directory('${root.path}${sep}src').create(recursive: true);
  await File('${root.path}${sep}src${sep}autologin.py').writeAsString('pass');
  if (withVenv) {
    final scripts = Directory('${root.path}$sep.venv${sep}Scripts');
    await scripts.create(recursive: true);
    await File('${scripts.path}${sep}python.exe').writeAsString('');
    if (venvWindowless) {
      await File('${scripts.path}${sep}pythonw.exe').writeAsString('');
    }
  }
  if (hint != null) {
    final data = Directory('${root.path}${sep}data');
    await data.create(recursive: true);
    await File('${data.path}${sep}python_path.txt').writeAsString(hint);
  }
  return root;
}

void main() {
  setUp(() async {
    _tmp = await Directory.systemTemp.createTemp('ac_ctrl_');
  });

  tearDown(() async {
    if (_tmp.existsSync()) await _tmp.delete(recursive: true);
  });

  /* ================================================================ 服务 */

  group('RealAutoConnectControlService · 开（--watch）', () {
    test('已在跑 → 幂等成功，**不启动第二个守望**', () async {
      final root = await _makeFakeRoot();
      var started = 0;
      final service = RealAutoConnectControlService(
        backendRoot: root,
        watcherProbe: () async => true, // 真实状态：在跑
        starter: (inv) async => started++,
      );

      expect(await service.enable(), isNull);
      expect(started, 0, reason: '已经在跑就不该再起一个 —— 重复开启必须幂等');
    });

    test('未在跑 → **真的发出启动命令**，argv 逐字固定且用无窗口解释器', () async {
      final root = await _makeFakeRoot();
      AutoConnectInvocation? seen;
      var probes = 0;
      final service = RealAutoConnectControlService(
        backendRoot: root,
        // 头两次"后端还没起来"（null = 未知），之后真实状态出现
        watcherProbe: () async => ++probes >= 3,
        starter: (inv) async => seen = inv,
        pollInterval: const Duration(milliseconds: 1),
        readyTimeout: const Duration(seconds: 5),
      );

      expect(await service.enable(), isNull);

      final inv = seen!;
      expect(inv.workingDirectory, root.path);
      expect(inv.arguments.first, '-E');
      expect(inv.arguments[1],
          '${root.path}${Platform.pathSeparator}src${Platform.pathSeparator}autologin.py');
      expect(inv.arguments.sublist(2), RealAutoConnectControlService.enableArguments);
      expect(RealAutoConnectControlService.enableArguments, ['--watch']);
      expect(inv.environment, {'CAMPUS_AUTOLOGIN_ROOT': root.path});
      // 守望会长期驻留 → 必须用无窗口版，别在用户桌面上留个黑框
      expect(seen!.executable.toLowerCase(), endsWith('pythonw.exe'));
    });

    test('命令发出但守望始终没出现 → **判失败**（命令成功 ≠ 功能成功）', () async {
      final root = await _makeFakeRoot();
      var started = 0;
      final service = RealAutoConnectControlService(
        backendRoot: root,
        watcherProbe: () async => false, // 后端可达，但守望不在跑
        starter: (inv) async => started++,
        pollInterval: const Duration(milliseconds: 1),
        readyTimeout: const Duration(milliseconds: 30),
      );

      final error = await service.enable();

      expect(started, 1, reason: '命令发出去了');
      expect(error, isNotNull, reason: '但守望没出现 ⇒ 必须报失败，绝不能当成功');
      expect(error, contains('未确认'));
    });

    test('场景 D：后端**正在启动**（状态未知）不会被误判为失败，出现即成功', () async {
      final root = await _makeFakeRoot();
      var ready = false;
      final service = RealAutoConnectControlService(
        backendRoot: root,
        watcherProbe: () async => ready ? true : null, // null = 未知（不是"确定停了"）
        starter: (inv) async {
          // 模拟"解释器冷启动"：命令发出去之后一段时间后端才可用
          Future<void>.delayed(const Duration(milliseconds: 10), () => ready = true);
        },
        pollInterval: const Duration(milliseconds: 2),
        readyTimeout: const Duration(seconds: 5),
      );

      expect(await service.enable(), isNull);
    });

    test('找不到后端根 / 解释器 → 如实报错，且**不启动任何进程**', () async {
      var started = 0;
      final missing = RealAutoConnectControlService(
        backendRoot: Directory('${_tmp.path}${Platform.pathSeparator}empty'),
        environment: const <String, String>{},
        appDirectory: Directory('${_tmp.path}${Platform.pathSeparator}empty'),
        watcherProbe: () async => false,
        starter: (inv) async => started++,
        pollInterval: const Duration(milliseconds: 1),
        readyTimeout: const Duration(milliseconds: 10),
      );
      final noRoot = await missing.enable();
      expect(noRoot, contains('找不到后端安装目录'));
      expect(started, 0);

      final root = await _makeFakeRoot(withVenv: false); // 无 .venv、无 python_path.txt
      final noInterpreter = RealAutoConnectControlService(
        backendRoot: root,
        watcherProbe: () async => false,
        starter: (inv) async => started++,
        pollInterval: const Duration(milliseconds: 1),
        readyTimeout: const Duration(milliseconds: 10),
      );
      final noPy = await noInterpreter.enable();
      expect(noPy, contains('找不到后端解释器'));
      expect(started, 0, reason: '定位失败就一个进程都不许起');
    });
  });

  group('RealAutoConnectControlService · 关（--watch-stop）', () {
    test('RC_OK → 成功；命令是逐字固定的 --watch-stop，用**控制台版**解释器', () async {
      final root = await _makeFakeRoot();
      AutoConnectInvocation? seen;
      final service = RealAutoConnectControlService(
        backendRoot: root,
        watcherProbe: () async => false, // 停完复核：不在跑
        runner: (inv) async {
          seen = inv;
          return const AutoConnectProcessResult(
              exitCode: WatchStopExitCodes.ok, timedOut: false);
        },
      );

      expect(await service.disable(), isNull);

      expect(seen!.arguments.sublist(2), ['--watch-stop']);
      expect(RealAutoConnectControlService.disableArguments, ['--watch-stop']);
      expect(seen!.executable.toLowerCase(), endsWith('python.exe'));
      expect(seen!.executable.toLowerCase(), isNot(endsWith('pythonw.exe')),
          reason: '这条命令要读退出码 → 必须控制台版');
      expect(seen!.timeout.inSeconds, greaterThan(0));
    });

    test('RC_SKIPPED（本来就没跑）→ **幂等成功**，不报错', () async {
      final root = await _makeFakeRoot();
      final service = RealAutoConnectControlService(
        backendRoot: root,
        watcherProbe: () async => false,
        runner: (inv) async => const AutoConnectProcessResult(
            exitCode: WatchStopExitCodes.skipped, timedOut: false),
      );

      expect(await service.disable(), isNull,
          reason: '项目语义 D6：没事可做 ≠ 失败');
    });

    test('RC_FAILED → 返回原因（守望可能还在跑，绝不伪装成已停）', () async {
      final root = await _makeFakeRoot();
      final service = RealAutoConnectControlService(
        backendRoot: root,
        watcherProbe: () async => true,
        runner: (inv) async => const AutoConnectProcessResult(
            exitCode: WatchStopExitCodes.failed, timedOut: false),
      );

      final error = await service.disable();
      expect(error, isNotNull);
      expect(error, contains('退出码 3'));
      expect(error, contains('可能仍在运行'));
    });

    test('未知退出码 / 超时 → 都判失败', () async {
      final root = await _makeFakeRoot();
      Future<String?> run(AutoConnectProcessResult r) =>
          RealAutoConnectControlService(
            backendRoot: root,
            watcherProbe: () async => true,
            runner: (inv) async => r,
          ).disable();

      expect(await run(const AutoConnectProcessResult(exitCode: 99, timedOut: false)),
          contains('未知退出码 99'));
      expect(await run(const AutoConnectProcessResult(exitCode: -1, timedOut: true)),
          contains('超时'));
    });

    test('退出码说成功、但复核仍报在跑 → **判失败**（复核判据不能省）', () async {
      final root = await _makeFakeRoot();
      final service = RealAutoConnectControlService(
        backendRoot: root,
        watcherProbe: () async => true, // 真实状态：还在跑
        runner: (inv) async => const AutoConnectProcessResult(
            exitCode: WatchStopExitCodes.ok, timedOut: false),
      );

      final error = await service.disable();
      expect(error, contains('在运行'), reason: '复核说还在跑就必须报失败');
    });

    test('后端随守望一起消失（不可达）→ 视为已停（生产形态的预期现象）', () async {
      final root = await _makeFakeRoot();
      final service = RealAutoConnectControlService(
        backendRoot: root,
        // 停完 API 随之消失 = 生产常态，探针给"未知"而不是"还在跑"
        watcherProbe: () async => null,
        runner: (inv) async => const AutoConnectProcessResult(
            exitCode: WatchStopExitCodes.ok, timedOut: false),
      );

      expect(await service.disable(), isNull);
    });

    test('python_path.txt 记的是 pythonw.exe → 开沿用无窗口版，关归一化成控制台版', () async {
      final root = await _makeFakeRoot(withVenv: false);
      final sep = Platform.pathSeparator;
      final tools = Directory('${_tmp.path}${sep}pytools');
      await tools.create(recursive: true);
      final pyw = '${tools.path}${sep}pythonw.exe';
      await File(pyw).writeAsString('');
      await File('${tools.path}${sep}python.exe').writeAsString('');
      final data = Directory('${root.path}${sep}data');
      await data.create(recursive: true);
      await File('${data.path}${sep}python_path.txt').writeAsString(pyw);

      AutoConnectInvocation? enableSeen;
      await RealAutoConnectControlService(
        backendRoot: root,
        watcherProbe: () async => false,
        starter: (inv) async => enableSeen = inv,
        pollInterval: const Duration(milliseconds: 1),
        readyTimeout: const Duration(milliseconds: 10),
      ).enable();

      AutoConnectInvocation? disableSeen;
      await RealAutoConnectControlService(
        backendRoot: root,
        watcherProbe: () async => false,
        runner: (inv) async {
          disableSeen = inv;
          return const AutoConnectProcessResult(
              exitCode: WatchStopExitCodes.ok, timedOut: false);
        },
      ).disable();

      expect(enableSeen!.executable, pyw);
      expect(disableSeen!.executable, '${tools.path}${sep}python.exe',
          reason: 'pythonw.exe 必须归一化成同目录的控制台版');
    });
  });

  /* ============================================================== 控制器 */

  group('AppController · 自动连接（意图 vs 真实状态）', () {
    test('ON 成功：真实状态与意图**同时**落到 ON，并写盘', () async {
      final repo = _RecordingRepository();
      final mock = MockAutoConnectControlService();
      final controller = _controller(repo: repo, autoConnect: mock);
      addTearDown(controller.dispose);

      expect(controller.autoConnectOn, isFalse, reason: '还没同步到 → 按 OFF 显示');
      expect(controller.autoConnectKnown, isFalse);

      expect(await controller.setAutoConnect(true), isTrue);

      expect(mock.enableCalls, 1);
      expect(controller.autoConnectOn, isTrue);
      expect(controller.autoConnectKnown, isTrue);
      expect(controller.autoConnectError, isNull);
      await controller.flushSettings();
      expect(repo.saved?.connection.autoConnect, isTrue,
          reason: '成功之后才写意图（先验证、后持久化）');
    });

    test('ON 失败：**不写意图、不画成 ON**，失败原因可见（M3 判据）', () async {
      final repo = _RecordingRepository();
      final mock = MockAutoConnectControlService(enableError: '守望启动命令已发出，但未确认它在运行');
      final controller = _controller(repo: repo, autoConnect: mock);
      addTearDown(controller.dispose);

      expect(await controller.setAutoConnect(true), isFalse);

      expect(controller.autoConnectOn, isFalse, reason: '失败绝不能显示 ON');
      expect(controller.autoConnectError, isNotNull, reason: '失败必须可见');
      expect(controller.config.autoConnect, isFalse, reason: '失败不得写意图');
      await controller.flushSettings();
      expect(repo.saved?.connection.autoConnect ?? false, isFalse,
          reason: '失败后仍保存 ON 就是 GAP-01 的假成功');
      expect(controller.logs.any((l) => l.message.contains('失败')), isTrue,
          reason: '失败要留痕（既有日志通道）');
    });

    test('OFF 成功：停到 OFF 并写意图', () async {
      final repo = _RecordingRepository();
      final mock = MockAutoConnectControlService(running: true);
      final controller = _controller(repo: repo, autoConnect: mock);
      addTearDown(controller.dispose);
      await controller.setAutoConnect(true); // 先真的开到 ON
      expect(controller.autoConnectOn, isTrue);

      expect(await controller.setAutoConnect(false), isTrue);

      expect(mock.disableCalls, 1);
      expect(controller.autoConnectOn, isFalse);
      await controller.flushSettings();
      expect(repo.saved?.connection.autoConnect, isFalse);
    });

    test('OFF 失败：**保持真实 ON**，不伪装成 OFF（§十三）', () async {
      final repo = _RecordingRepository();
      final failing = MockAutoConnectControlService(
          running: true, disableError: '停止守望失败（后端退出码 3）：守望可能仍在运行');
      final controller = AppController(
        connectionService: MockConnectionService(),
        networkService: MockNetworkService(),
        logService: MockLogService(),
        settingsRepository: repo,
        backendStatus: _FakeStatusService(watchRunning: true),
        autoConnectControl: failing,
        initialSettings: AppSettings.defaults().copyWith(
          connection: const ConnectionConfig(autoConnect: true), // 意图本来就开着
        ),
      );
      addTearDown(controller.dispose);
      await controller.refreshBackendStatus(); // 真实状态：在跑
      expect(controller.autoConnectOn, isTrue);

      expect(await controller.setAutoConnect(false), isFalse);

      expect(failing.disableCalls, 1, reason: '真的去停过（不是只改本地）');
      expect(controller.autoConnectOn, isTrue, reason: '没停掉就不能显示 OFF');
      expect(controller.config.autoConnect, isTrue, reason: '意图也不该被改成 false');
      expect(controller.autoConnectError, isNotNull);
      await controller.flushSettings();
      expect(repo.saved?.connection.autoConnect, isTrue,
          reason: '失败后写 false 同样是假成功');
    });

    test('幂等：ON → ON 不重复启动；OFF → OFF 不重复执行', () async {
      final mock = MockAutoConnectControlService();
      final controller = _controller(autoConnect: mock);
      addTearDown(controller.dispose);

      await controller.setAutoConnect(true);
      await controller.setAutoConnect(true);
      expect(mock.enableCalls, 1, reason: '重复开启不得产生第二个守望');

      await controller.setAutoConnect(false);
      await controller.setAutoConnect(false);
      expect(mock.disableCalls, 1, reason: '重复关闭按幂等处理，不反复打后端');
    });

    test('过渡中重复点击被拒（防叠加第二次启停）', () async {
      final mock = MockAutoConnectControlService(
          enableDelay: const Duration(milliseconds: 20));
      final controller = _controller(autoConnect: mock);
      addTearDown(controller.dispose);

      final first = controller.setAutoConnect(true);
      final second = await controller.setAutoConnect(true); // 过渡中
      expect(second, isFalse);
      expect(await first, isTrue);
      expect(mock.enableCalls, 1);
      expect(controller.autoConnectBusy, isFalse);
    });

    test('未接真实后端（Mock / 预览）：退回"只改本地配置"的老路径', () async {
      final repo = _RecordingRepository();
      final controller = _controller(repo: repo); // autoConnectControl == null
      addTearDown(controller.dispose);

      expect(await controller.setAutoConnect(true), isTrue);
      expect(controller.autoConnectOn, isTrue);
      await controller.flushSettings();
      expect(repo.saved?.connection.autoConnect, isTrue);
    });

    test('toggleAutoConnect 按**真实状态**取反（不是按本地意图）', () async {
      final mock = MockAutoConnectControlService();
      final controller = _controller(autoConnect: mock);
      addTearDown(controller.dispose);

      await controller.toggleAutoConnect();
      expect(controller.autoConnectOn, isTrue);
      await controller.toggleAutoConnect();
      expect(controller.autoConnectOn, isFalse);
    });
  });

  /* ============================================================== 场景 */

  group('场景：UI 状态 == 真实守望状态', () {
    test('启动恢复：意图 ON 但守望没跑 → 显示 OFF（读真实状态，不读本地 bool）', () async {
      final status = _FakeStatusService(watchRunning: false);
      final controller = AppController(
        connectionService: MockConnectionService(),
        networkService: MockNetworkService(),
        logService: MockLogService(),
        backendStatus: status,
        autoConnectControl: MockAutoConnectControlService(),
        initialSettings: AppSettings.defaults().copyWith(
          connection: const ConnectionConfig(autoConnect: true), // 用户意图：开
        ),
      );
      addTearDown(controller.dispose);

      await controller.refreshBackendStatus();

      expect(controller.config.autoConnect, isTrue, reason: '意图仍在（配置里）');
      expect(controller.autoConnectOn, isFalse, reason: '但真实状态是没跑 → 必须显示 OFF');
    });

    test('启动恢复：意图 OFF 但守望在跑 → 显示 ON（真实状态优先）', () async {
      final controller = AppController(
        connectionService: MockConnectionService(),
        networkService: MockNetworkService(),
        logService: MockLogService(),
        backendStatus: _FakeStatusService(watchRunning: true),
        autoConnectControl: MockAutoConnectControlService(running: true),
      );
      addTearDown(controller.dispose);

      await controller.refreshBackendStatus();
      expect(controller.autoConnectOn, isTrue);
    });

    test('场景 A：守望已在跑，用户再点 ON → 不启动第二个守望', () async {
      final status = _FakeStatusService(watchRunning: true);
      final mock = MockAutoConnectControlService(running: true);
      final controller = AppController(
        connectionService: MockConnectionService(),
        networkService: MockNetworkService(),
        logService: MockLogService(),
        backendStatus: status,
        autoConnectControl: mock,
      );
      addTearDown(controller.dispose);

      await controller.refreshBackendStatus();
      expect(controller.autoConnectOn, isTrue);

      expect(await controller.setAutoConnect(true), isTrue);
      expect(mock.enableCalls, 0, reason: '已经在跑就该直接幂等返回');
    });

    test('场景 B：守望被外部 kill → 刷新后回到真实 OFF（不能永远 ON）', () async {
      final status = _FakeStatusService(watchRunning: true);
      final controller = AppController(
        connectionService: MockConnectionService(),
        networkService: MockNetworkService(),
        logService: MockLogService(),
        backendStatus: status,
        autoConnectControl: MockAutoConnectControlService(running: true),
      );
      addTearDown(controller.dispose);

      await controller.refreshBackendStatus();
      expect(controller.autoConnectOn, isTrue);

      // 外部 kill：生产形态下 API 随守望一起没了 → 后端不可达
      status.failure = CredentialPurgeFailure('连接被拒绝（后端没在跑）');
      await controller.refreshBackendStatus();

      expect(controller.autoConnectOn, isFalse, reason: '真实状态回落，不许停在 ON');
    });

    test('场景 C：CLI 起不来（找不到后端）→ 显示真实失败，不假成功', () async {
      final mock = MockAutoConnectControlService(
          enableError: '找不到后端安装目录（需要含 src/autologin.py 的目录）');
      final controller = _controller(autoConnect: mock);
      addTearDown(controller.dispose);

      expect(await controller.setAutoConnect(true), isFalse);
      expect(controller.autoConnectOn, isFalse);
      expect(controller.autoConnectError, contains('找不到后端安装目录'));
    });

    test('OFF → ON → OFF → ON 全链路可反复', () async {
      final repo = _RecordingRepository();
      final mock = MockAutoConnectControlService();
      final controller = _controller(repo: repo, autoConnect: mock);
      addTearDown(controller.dispose);

      expect(await controller.setAutoConnect(true), isTrue);
      expect(controller.autoConnectOn, isTrue);
      expect(await controller.setAutoConnect(false), isTrue);
      expect(controller.autoConnectOn, isFalse);
      expect(await controller.setAutoConnect(true), isTrue);
      expect(controller.autoConnectOn, isTrue);

      expect(mock.enableCalls, 2);
      expect(mock.disableCalls, 1);
      await controller.flushSettings();
      expect(repo.saved?.connection.autoConnect, isTrue);
    });
  });

  /* ====================================================== 生产装配检查 */

  group('生产对象图：不得含 Mock', () {
    test('main.dart 注入真实实现，且不引用 Mock 实现', () {
      final main = File('lib/main.dart').readAsStringSync();
      expect(main.contains('RealAutoConnectControlService'), isTrue);
      expect(main.contains('MockAutoConnectControlService'), isFalse,
          reason: '生产对象图里躺着假实现，就是 GAP-01 的假成功原样回来');
      expect(main.contains('autoConnectControl: autoConnectControl'), isTrue,
          reason: '必须真的注入控制器，不能只造一个对象不用');
    });
  });
}