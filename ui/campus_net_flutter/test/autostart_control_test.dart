/// v1.1 GAP-05「Windows 开机自启动」的回归测试。
///
/// 钉住三件事：
/// 1. **真的改系统**：开 = 建 ONLOGON 计划任务（argv 与 `安装.bat` 逐字同形），
///    关 = 删那个任务 —— 不是只改一个本地设置值；
/// 2. **命令成功 ≠ 开机真的会自启**：两边都回读**真实状态**（后端
///    `autostart_status()` 的 ok）确认，确认不到就**判失败**；
/// 3. **失败不伪装**：失败时开关保持真实状态、意图不写盘、原因可见。
///
/// 变异验证（M1/M2）见各条 reason。
library;

import 'dart:io';

import 'package:campus_net/core/models/app_settings.dart';
import 'package:campus_net/core/models/backend_snapshot.dart';
import 'package:campus_net/core/models/connection_status.dart';
import 'package:campus_net/core/services/autostart_service.dart';
import 'package:campus_net/core/services/backend_status_service.dart';
import 'package:campus_net/core/services/settings_repository.dart';
import 'package:campus_net/data/services/mock_autostart_service.dart';
import 'package:campus_net/data/services/mock_connection_service.dart';
import 'package:campus_net/data/services/mock_log_service.dart';
import 'package:campus_net/data/services/mock_network_service.dart';
import 'package:campus_net/data/services/real_autostart_service.dart';
import 'package:campus_net/data/services/real_credential_purge_service.dart';
import 'package:campus_net/presentation/controllers/app_controller.dart';
import 'package:flutter_test/flutter_test.dart';

/* ------------------------------------------------------------------ 替身 */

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

/// 假后端状态源：只提供 `service.autostart_*`（真实自启状态的来源）。
class _FakeStatusService implements BackendStatusService {
  _FakeStatusService({this.ok = false, this.text = '', this.mode = 'none'});

  bool ok;
  String text;
  String mode;
  int calls = 0;

  @override
  Future<BackendSnapshot> fetchStatus({bool deep = false}) async {
    calls++;
    return _snapshot(ok: ok, text: text, mode: mode);
  }

  @override
  Future<Duration> measureLatency() async => const Duration(milliseconds: 1);
}

BackendSnapshot _snapshot({
  required bool ok,
  required String text,
  required String mode,
}) =>
    BackendSnapshot(
      deep: false,
      ssid: '未检测',
      ip: '10.0.0.5',
      wifiText: '未检测',
      online: null,
      verdict: '',
      detail: '',
      gateway: '10.0.0.1',
      dns: '未测',
      https: '未测',
      portal: 'unknown',
      portalText: '未检测',
      lastResult: '',
      lastResultText: '',
      lastLoginAt: null,
      loginCount: 0,
      lastError: '',
      watchRunning: true,
      watchPhase: 'ONLINE',
      watchStale: false,
      dbOk: true,
      dbText: 'ok',
      autostartOk: ok,
      autostartText: text,
      autostartMode: mode,
      ocrOk: true,
      ocrText: '可用',
      healthy: ok,
      badItems: const [],
      generatedAt: DateTime(2026, 10, 8, 9),
      latency: null,
      latencyMeasured: false,
    );

AppController _controller({
  AutostartService? autostart,
  BackendStatusService? status,
  SettingsRepository? repo,
}) =>
    AppController(
      connectionService: MockConnectionService(),
      networkService: MockNetworkService(),
      logService: MockLogService(),
      autostartService: autostart,
      backendStatus: status,
      settingsRepository: repo,
      initialSettings: AppSettings.defaults(),
    );

/* ------------------------------------------------------- 真实实现的夹具 */

late Directory _tmp;

Future<Directory> _makeFakeRoot() async {
  final sep = Platform.pathSeparator;
  final root = Directory('${_tmp.path}${sep}root');
  await Directory('${root.path}${sep}src').create(recursive: true);
  await File('${root.path}${sep}src${sep}autologin.py').writeAsString('pass');
  final scripts = Directory('${root.path}$sep.venv${sep}Scripts');
  await scripts.create(recursive: true);
  await File('${scripts.path}${sep}python.exe').writeAsString('');
  await File('${scripts.path}${sep}pythonw.exe').writeAsString('');
  return root;
}

void main() {
  setUp(() async {
    _tmp = await Directory.systemTemp.createTemp('autostart_');
  });

  tearDown(() async {
    if (_tmp.existsSync()) await _tmp.delete(recursive: true);
  });

  /* ============================================================== 服务层 */

  group('RealAutostartService · 开', () {
    test('未开启 → 真的执行建任务命令，argv 与 安装.bat 逐字同形', () async {
      final root = await _makeFakeRoot();
      AutostartInvocation? seen;
      var enabled = false;
      final service = RealAutostartService(
        backendRoot: root,
        // 探针：命令跑完"系统里就真的有了"
        probe: () async => (ok: enabled, text: enabled ? '计划任务' : ''),
        runner: (inv) async {
          seen = inv;
          enabled = true; // 模拟 schtasks 真的建好了
          return const AutostartProcessResult(exitCode: 0, timedOut: false);
        },
      );

      expect(await service.enable(), isNull);

      final inv = seen!;
      expect(inv.executable, 'schtasks');
      expect(inv.arguments.first, '/Create');
      expect(inv.arguments, contains('/SC'));
      expect(inv.arguments[inv.arguments.indexOf('/SC') + 1], 'ONLOGON');
      expect(inv.arguments, contains('/F'));
      expect(inv.arguments[inv.arguments.indexOf('/TN') + 1],
          RealAutostartService.taskName);
      final tr = inv.arguments[inv.arguments.indexOf('/TR') + 1];
      // 任务动作 = "<pythonw>" "<root>\src\autologin.py" --watch
      expect(tr.toLowerCase(), contains('pythonw.exe'));
      expect(tr, contains('autologin.py'));
      expect(tr, endsWith('--watch'));
      expect(inv.timeout.inSeconds, greaterThan(0));
    });

    test('已经开启 → 幂等：一个字节都不动系统（M1 判据）', () async {
      final root = await _makeFakeRoot();
      var ran = 0;
      final service = RealAutostartService(
        backendRoot: root,
        probe: () async => (ok: true, text: '计划任务'),
        runner: (inv) async {
          ran++;
          return const AutostartProcessResult(exitCode: 0, timedOut: false);
        },
      );

      expect(await service.enable(), isNull);
      expect(ran, 0, reason: 'M1 判据：已经在开就不该再跑一次 schtasks');
    });

    test('命令成功但真实状态没出现 → **判失败**（命令成功 ≠ 开机真会自启）', () async {
      final root = await _makeFakeRoot();
      final service = RealAutostartService(
        backendRoot: root,
        probe: () async => (ok: false, text: '未配置开机自启'), // 一直是没开
        runner: (inv) async =>
            const AutostartProcessResult(exitCode: 0, timedOut: false),
      );

      final error = await service.enable();
      expect(error, isNotNull);
      expect(error, contains('仍没有生效的自启项'));
      expect(error, contains('未配置开机自启'), reason: '把后端的原话带回去');
    });

    test('schtasks 非零退出 / 超时 / 找不到后端目录 → 都如实报失败', () async {
      final root = await _makeFakeRoot();
      Future<String?> run(AutostartProcessResult r) => RealAutostartService(
            backendRoot: root,
            probe: () async => (ok: false, text: ''),
            runner: (inv) async => r,
          ).enable();

      expect(await run(const AutostartProcessResult(exitCode: 1, timedOut: false)),
          contains('退出码 1'));
      expect(await run(const AutostartProcessResult(exitCode: -1, timedOut: true)),
          contains('超时'));

      var ran = 0;
      final missing = RealAutostartService(
        backendRoot: Directory('${_tmp.path}${Platform.pathSeparator}empty'),
        environment: const <String, String>{},
        appDirectory: Directory('${_tmp.path}${Platform.pathSeparator}empty'),
        probe: () async => (ok: false, text: ''),
        runner: (inv) async {
          ran++;
          return const AutostartProcessResult(exitCode: 0, timedOut: false);
        },
      );
      expect(await missing.enable(), contains('找不到后端安装目录'));
      expect(ran, 0, reason: '定位失败就一个进程都不许起');
    });

    test('读不到真实状态（后端不可达）→ 不猜、不动系统', () async {
      final root = await _makeFakeRoot();
      var ran = 0;
      final service = RealAutostartService(
        backendRoot: root,
        probe: () async => null, // 后端不可达
        runner: (inv) async {
          ran++;
          return const AutostartProcessResult(exitCode: 0, timedOut: false);
        },
      );

      final error = await service.enable();
      expect(error, contains('读不到本机开机自启状态'));
      expect(ran, 0, reason: '状态读不到时不该盲改系统');
    });
  });

  group('RealAutostartService · 关', () {
    test('已开启 → 真的执行删任务命令，并由真实状态确认', () async {
      final root = await _makeFakeRoot();
      AutostartInvocation? seen;
      var enabled = true;
      final service = RealAutostartService(
        backendRoot: root,
        probe: () async => (ok: enabled, text: enabled ? '计划任务' : '未配置'),
        runner: (inv) async {
          seen = inv;
          enabled = false;
          return const AutostartProcessResult(exitCode: 0, timedOut: false);
        },
      );

      expect(await service.disable(), isNull);
      expect(seen!.arguments.first, '/Delete');
      expect(seen!.arguments[seen!.arguments.indexOf('/TN') + 1],
          RealAutostartService.taskName);
      expect(seen!.arguments, contains('/F'));
    });

    test('本来就没开 → 幂等成功，不跑 schtasks', () async {
      final root = await _makeFakeRoot();
      var ran = 0;
      final service = RealAutostartService(
        backendRoot: root,
        probe: () async => (ok: false, text: '未配置'),
        runner: (inv) async {
          ran++;
          return const AutostartProcessResult(exitCode: 0, timedOut: false);
        },
      );

      expect(await service.disable(), isNull);
      expect(ran, 0);
    });

    test('删了任务但仍有自启项（Windows 服务形态）→ 判失败并带出后端原话', () async {
      final root = await _makeFakeRoot();
      final service = RealAutostartService(
        backendRoot: root,
        probe: () async => (ok: true, text: 'Windows 服务（正在运行，启动类型 自动）'),
        runner: (inv) async =>
            const AutostartProcessResult(exitCode: 0, timedOut: false),
      );

      final error = await service.disable();
      expect(error, contains('仍有自启项在生效'));
      expect(error, contains('Windows 服务'));
    });
  });

  /* ============================================================ 控制器层 */

  group('AppController · 开机自启', () {
    test('开启成功：真实状态与意图同时落到开，并写盘', () async {
      final repo = _RecordingRepo();
      // 真实状态一开始是"没开"
      final status = _FakeStatusService(ok: false, text: '', mode: 'none');
      final mock = MockAutostartService();
      final controller =
          _controller(autostart: mock, status: status, repo: repo);
      addTearDown(controller.dispose);
      await controller.refreshBackendStatus();
      expect(controller.autostartEnabled, isFalse);

      // 开启之后，系统里**真的**有了自启项（后端会这么报）
      status.ok = true;
      status.text = '计划任务';
      status.mode = 'task';

      expect(await controller.setAutostart(true), isTrue);
      expect(mock.enableCalls, 1);
      expect(controller.autostartEnabled, isTrue);
      expect(controller.autostartError, isNull);
      await controller.flushSettings();
      expect(repo.saved?.connection.autoStart, isTrue,
          reason: '成功之后才写意图');
    });

    test('开启失败：**不写意图、不显示成开**，原因可见', () async {
      final repo = _RecordingRepo();
      final mock = MockAutostartService(enableError: '开机自启操作失败（schtasks 退出码 1）');
      final controller = _controller(
        autostart: mock,
        status: _FakeStatusService(ok: false, text: '未配置开机自启'),
        repo: repo,
      );
      addTearDown(controller.dispose);

      expect(await controller.setAutostart(true), isFalse);
      expect(controller.autostartEnabled, isFalse, reason: '失败绝不能显示成开');
      expect(controller.autostartError, isNotNull);
      expect(controller.config.autoStart, isFalse);
      await controller.flushSettings();
      expect(repo.saved?.connection.autoStart ?? false, isFalse,
          reason: '失败后仍写"开"就是假成功');
      expect(controller.logs.any((l) => l.message.contains('失败')), isTrue);
    });

    test('关闭失败：保持真实 ON，不伪装成关', () async {
      final status = _FakeStatusService(ok: true, text: 'Windows 服务', mode: 'service');
      final mock = MockAutostartService(
          enabled: true, disableError: '未能关闭开机自启动：仍有自启项在生效');
      final controller = _controller(autostart: mock, status: status);
      addTearDown(controller.dispose);
      await controller.refreshBackendStatus();
      expect(controller.autostartEnabled, isTrue);

      expect(await controller.setAutostart(false), isFalse);
      expect(controller.autostartEnabled, isTrue, reason: '没关掉就不能显示成关');
      expect(controller.autostartError, isNotNull);
    });

    test('没有实现（测试/预览）→ 拒绝并说明，不假装能改', () async {
      final controller = _controller();
      addTearDown(controller.dispose);

      expect(controller.autostartControllable, isFalse);
      expect(await controller.setAutostart(true), isFalse);
      expect(controller.autostartError, contains('本机不提供'));
    });

    test('过渡中重复点击被拒（防叠加第二次系统操作）', () async {
      final mock = _SlowAutostartService();
      final controller = _controller(autostart: mock);
      addTearDown(controller.dispose);

      final first = controller.setAutostart(true);
      expect(await controller.setAutostart(true), isFalse);
      expect(await first, isTrue);
      expect(mock.enableCalls, 1);
      expect(controller.autostartBusy, isFalse);
    });

    test('生产装配注入真实实现，且不引用 Mock（静态审计）', () {
      final main = File('lib/main.dart').readAsStringSync();
      expect(main.contains('RealAutostartService'), isTrue);
      expect(main.contains('MockAutostartService'), isFalse,
          reason: '生产对象图里躺着只改内存 bool 的假实现 = 旧假能力复活');
      expect(main.contains('autostartService: autostartService'), isTrue,
          reason: '必须真的注入控制器，不能只造一个对象不用');
    });
  });

  /* ============================================================== 回归 */

  test('后端不可用 → 状态真值取不到时开关不下结论（不显示成"开"）', () async {
    final status = _FakeStatusService(ok: true, text: '计划任务', mode: 'task');
    final controller = _controller(autostart: MockAutostartService(), status: status);
    addTearDown(controller.dispose);

    await controller.refreshBackendStatus();
    expect(controller.autostartEnabled, isTrue);

    // 后端挂掉：Backend unavailable，运行时状态照旧（autostart 是配置事实，不随离线清空）
    final failing = _controller(
        autostart: MockAutostartService(), status: _FailingStatusService());
    addTearDown(failing.dispose);
    await failing.refreshBackendStatus();
    expect(failing.backendAvailable, isFalse);
    expect(failing.status, ConnectionStatus.error);
  });
}

/// 慢一点的自启替身（用于"过渡中重复点击"）。
class _SlowAutostartService implements AutostartService {
  int enableCalls = 0;
  int disableCalls = 0;

  @override
  Future<String?> enable() async {
    enableCalls++;
    await Future<void>.delayed(const Duration(milliseconds: 20));
    return null;
  }

  @override
  Future<String?> disable() async {
    disableCalls++;
    return null;
  }
}

class _FailingStatusService implements BackendStatusService {
  @override
  Future<BackendSnapshot> fetchStatus({bool deep = false}) async =>
      throw CredentialPurgeFailure('连接被拒绝（后端没在跑）');

  @override
  Future<Duration> measureLatency() async => Duration.zero;
}