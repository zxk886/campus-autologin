/// v1.1 GAP-03「状态回写滞后 / 退避状态缺失」的回归测试。
///
/// 钉住三件改造前**不成立**的事：
///
/// 1. **`online == null` 不是 offline，也不能无条件保留旧 connected**
///    —— 后端浅探测（`?deep=0`）下 `network.online` **恒为 null**，语义是
///    "本轮没做网络探测"（`status_manager._collect_network` 注释写明"未测量"）。
///    所以：既不许强转 false（会把健康会话每 10 秒判成断线），
///    也不许拿它当"什么都没发生"把上一轮的 connected 永久保留。
/// 2. **`watch_phase` 必须被真实消费**：守望说"正在认证"→ connecting；
///    说"在等退避 / 不在校园网 / 离线 / 失败"→ **撤销 connected**。
/// 3. **只有"测量"能上调**：`SUCCESS`/`ONLINE` 是 state 里的历史结果，
///    不得拿来断言"现在在线"（否则就是拿上一次成功状态当现状）。
///
/// 变异验证（M1/M2/M3）见各条测试的 reason —— 删掉实现就会红。
library;

import 'package:campus_net/core/models/app_settings.dart';
import 'package:campus_net/core/models/backend_snapshot.dart';
import 'package:campus_net/core/models/connection_status.dart';
import 'package:campus_net/core/models/credential.dart';
import 'package:campus_net/core/models/login_outcome.dart';
import 'package:campus_net/core/services/backend_failure.dart';
import 'package:campus_net/core/services/backend_status_service.dart';
import 'package:campus_net/core/services/login_api.dart';
import 'package:campus_net/data/services/mock_connection_service.dart';
import 'package:campus_net/data/services/mock_log_service.dart';
import 'package:campus_net/data/services/mock_network_service.dart';
import 'package:campus_net/data/services/real_credential_purge_service.dart';
import 'package:campus_net/presentation/controllers/app_controller.dart';
import 'package:campus_net/presentation/controllers/network_ui_state.dart';
import 'package:flutter_test/flutter_test.dart';

/* ------------------------------------------------------------------ 替身 */

/// 按脚本回放的假状态源（同一个测试里要喂**状态序列**）。
class _ScriptedStatusService implements BackendStatusService {
  _ScriptedStatusService(this.script);

  final List<BackendSnapshot> script;
  BackendFailure? failure;
  int calls = 0;

  @override
  Future<BackendSnapshot> fetchStatus({bool deep = false}) async {
    final f = failure;
    if (f != null) throw f;
    final s = script[calls < script.length ? calls : script.length - 1];
    calls++;
    return s;
  }

  @override
  Future<Duration> measureLatency() async => const Duration(milliseconds: 1);
}

/// 后端快照夹具。默认 = **浅探测**（`deep=false` ⇒ `online` 恒 null），
/// 这与生产里每 ≥10 秒一次的轮询形态一致。
BackendSnapshot _snap({
  bool? online,
  bool deep = false,
  bool watchRunning = true,
  String watchPhase = '',
  bool watchStale = false,
  String lastResult = '',
  String lastResultText = '',
  String detail = '',
}) =>
    BackendSnapshot(
      deep: deep,
      ssid: deep ? 'CampusWiFi' : '未检测',
      ip: '10.0.0.5',
      wifiText: 'WiFi 已连接',
      online: online,
      verdict: '',
      detail: detail,
      gateway: '10.0.0.1',
      dns: deep ? '通' : '未测',
      https: deep ? '通' : '未测',
      portal: 'unknown',
      portalText: '未检测',
      lastResult: lastResult,
      lastResultText: lastResultText,
      lastLoginAt: null,
      loginCount: 0,
      lastError: '',
      watchRunning: watchRunning,
      watchPhase: watchPhase,
      watchStale: watchStale,
      dbOk: true,
      dbText: 'ok',
      autostartOk: true,
      autostartText: '已注册',
      autostartMode: 'task',
      ocrOk: true,
      ocrText: '可用',
      healthy: true,
      badItems: const [],
      generatedAt: DateTime(2026, 10, 8, 9),
      latency: null,
      latencyMeasured: false,
    );

AppController _controller(BackendStatusService status) => AppController(
      connectionService: MockConnectionService(),
      networkService: MockNetworkService(),
      logService: MockLogService(),
      backendStatus: status,
      initialSettings: AppSettings.defaults(),
    );

/// 判定函数的直测快捷方式。
ConnectionStatus _resolve({
  bool? online,
  bool watchRunning = true,
  bool watchStale = false,
  String watchPhase = '',
  ConnectionStatus current = ConnectionStatus.disconnected,
  ConnectionStatus lastMeasured = ConnectionStatus.disconnected,
}) =>
    NetworkUiStateResolver.statusFromBackend(
      online: online,
      watchRunning: watchRunning,
      watchStale: watchStale,
      watchPhase: watchPhase,
      current: current,
      lastMeasured: lastMeasured,
    );

void main() {
  /* ================================================ 判定表（纯函数直测） */

  group('statusFromBackend · 判定表', () {
    test('Test A：online=true + watch 在跑 → connected（唯一能上调的证据）', () {
      expect(
        _resolve(online: true, watchPhase: BackendWatchPhase.authenticating),
        ConnectionStatus.connected,
        reason: '本轮真的探测到公网可达 —— 即使守望说"正在认证"也以测量为准',
      );
    });

    test('Test B：online=false → disconnected（测量证据优先于一切）', () {
      expect(
        _resolve(
          online: false,
          watchPhase: BackendWatchPhase.success,
          current: ConnectionStatus.connected,
          lastMeasured: ConnectionStatus.connected,
        ),
        ConnectionStatus.disconnected,
      );
    });

    test('Test D：AUTHENTICATING / STARTING → connecting（真实过渡态）', () {
      expect(_resolve(watchPhase: BackendWatchPhase.authenticating),
          ConnectionStatus.connecting);
      expect(_resolve(watchPhase: BackendWatchPhase.starting),
          ConnectionStatus.connecting);
    });

    test('Test E：WAITING_BACKOFF → 不可能是 connected（有反证）', () {
      expect(
        _resolve(
          watchPhase: BackendWatchPhase.waitingBackoff,
          current: ConnectionStatus.connected,
          lastMeasured: ConnectionStatus.connected,
        ),
        ConnectionStatus.disconnected,
        reason: '守望上一次尝试没成功、正在等下一次 ⇒ 不得继续显示"已连接"',
      );
    });

    test('其余"非成功"阶段同样撤销 connected；认证中优先于它们', () {
      for (final phase in <String>[
        BackendWatchPhase.notCampus,
        BackendWatchPhase.networkUnknown,
        BackendWatchPhase.offline,
        BackendWatchPhase.failed,
        BackendWatchPhase.unconfirmed,
      ]) {
        expect(_resolve(watchPhase: phase, current: ConnectionStatus.connected),
            ConnectionStatus.disconnected,
            reason: '$phase 是"当前没连上"的证据');
      }
    });

    test('SUCCESS / ONLINE 是**历史结果**：不得抬成 connected（§三）', () {
      expect(
        _resolve(
          watchPhase: BackendWatchPhase.success,
          current: ConnectionStatus.disconnected,
          lastMeasured: ConnectionStatus.disconnected,
        ),
        ConnectionStatus.disconnected,
        reason: 'state 里"上次认证成功"不能当"现在在线"的证据',
      );
      expect(
        _resolve(
          watchPhase: BackendWatchPhase.online,
          current: ConnectionStatus.disconnected,
          lastMeasured: ConnectionStatus.disconnected,
        ),
        ConnectionStatus.disconnected,
      );
    });

    test('无当下守望证据（没在跑 / 心跳过期）→ 保持已知结论，不凭空断言', () {
      // 冷启动：什么都不知道 → 不可能是 connected
      expect(_resolve(online: null, watchRunning: false), ConnectionStatus.disconnected);
      // 已知在线 + 守望因用户关掉自动连接而停：**没有反证** → 不伪造断开
      expect(
        _resolve(
          online: null,
          watchRunning: false,
          current: ConnectionStatus.connected,
          lastMeasured: ConnectionStatus.connected,
        ),
        ConnectionStatus.connected,
      );
      // 心跳过期（守望活着但循环卡住）⇒ 阶段不是当下的 ⇒ 不算证据
      expect(
        _resolve(
          watchPhase: BackendWatchPhase.waitingBackoff,
          watchStale: true,
          current: ConnectionStatus.connected,
          lastMeasured: ConnectionStatus.connected,
        ),
        ConnectionStatus.connected,
      );
      expect(
        _resolve(
          watchPhase: BackendWatchPhase.authenticating,
          watchStale: true,
          current: ConnectionStatus.disconnected,
        ),
        ConnectionStatus.disconnected,
        reason: '过期阶段连"过渡态"都不算',
      );
    });

    test('过渡态撤回：阶段消失后不继续停在 connecting，回到最近一次测量', () {
      expect(
        _resolve(
          watchPhase: '', // 守望刚起、还没写心跳
          current: ConnectionStatus.connecting,
          lastMeasured: ConnectionStatus.connected,
        ),
        ConnectionStatus.connected,
      );
    });

    test('unknown 阶段字符串 → 当作"没有新证据"（不猜）', () {
      expect(
        _resolve(watchPhase: 'SOMETHING_NEW', current: ConnectionStatus.connected,
            lastMeasured: ConnectionStatus.connected),
        ConnectionStatus.connected,
      );
    });

    test('error 态不被阶段推断覆盖（登录失败原因不许被顶掉）', () {
      expect(
        _resolve(
          watchPhase: BackendWatchPhase.offline,
          current: ConnectionStatus.error,
          lastMeasured: ConnectionStatus.connected,
        ),
        ConnectionStatus.error,
        reason: '登录失败后控制器会立刻浅探测一次；浅探测 online=null，'
            '若阶段能覆盖 error，用户就看不到失败原因了',
      );
    });
  });

  /* ================================================== 控制器（端到端回写） */

  group('AppController · 状态回写', () {
    test('Test A/B：测量证据直接决定状态', () async {
      final status = _ScriptedStatusService([
        _snap(online: true, deep: true, watchPhase: BackendWatchPhase.online),
        _snap(
          online: false,
          deep: true,
          lastResult: 'failed',
          lastResultText: '认证失败（账号或密码错误）',
        ),
      ]);
      final controller = _controller(status);
      addTearDown(controller.dispose);

      await controller.refreshBackendStatus(deep: true);
      expect(controller.status, ConnectionStatus.connected);
      expect(controller.online, isTrue);

      await controller.refreshBackendStatus(deep: true);
      expect(controller.status, ConnectionStatus.disconnected);
      expect(controller.online, isFalse);
      expect(controller.lastError, contains('认证失败'),
          reason: 'online=false 时把后端给的真实原因带进 lastError');
    });

    test('Test C：online=null + 守望在退避 → **不再**保留旧的 connected（M1 判据）', () async {
      final status = _ScriptedStatusService([
        _snap(online: true, deep: true, watchPhase: BackendWatchPhase.online),
        // 此后是浅探测：online 恒为 null（后端 ?deep=0 的构造性 null）
        _snap(watchPhase: BackendWatchPhase.waitingBackoff, lastResult: 'failed'),
      ]);
      final controller = _controller(status);
      addTearDown(controller.dispose);

      await controller.refreshBackendStatus(deep: true);
      expect(controller.status, ConnectionStatus.connected, reason: '先建立"已连接"');

      await controller.refreshBackendStatus(); // 浅探测
      expect(controller.status, isNot(ConnectionStatus.connected),
          reason: 'M1 判据：守望在等退避 = 上一次尝试没成功 ⇒ '
              'online=null **不得**无条件保留旧 connected');
      expect(controller.status, ConnectionStatus.disconnected);
      expect(controller.online, isTrue,
          reason: '⚠ 探针值本身仍保留最近一次测量（浅探测不覆盖）—— 被推翻的是**状态**');
    });

    test('Test C2：online=null 且无任何当下证据 → 不**新造** connected（冷启动）', () async {
      final status = _ScriptedStatusService([
        _snap(watchRunning: false), // 守望没跑、没测过、没有阶段
      ]);
      final controller = _controller(status);
      addTearDown(controller.dispose);

      await controller.refreshBackendStatus();
      expect(controller.status, ConnectionStatus.disconnected,
          reason: '没有任何证据时不能显示"已连接"');
      expect(controller.online, isNull, reason: '也确实没测过');
    });

    test('Test D/E：AUTHENTICATING → connecting；WAITING_BACKOFF → 撤销 connected', () async {
      final status = _ScriptedStatusService([
        _snap(online: true, deep: true),
        _snap(watchPhase: BackendWatchPhase.authenticating),
        _snap(watchPhase: BackendWatchPhase.waitingBackoff, lastResult: 'failed'),
      ]);
      final controller = _controller(status);
      addTearDown(controller.dispose);

      await controller.refreshBackendStatus(deep: true);
      expect(controller.status, ConnectionStatus.connected);

      await controller.refreshBackendStatus();
      expect(controller.status, ConnectionStatus.connecting,
          reason: '守望正在认证 = 真实过渡态（Dashboard/托盘会显示"连接中"）');

      await controller.refreshBackendStatus();
      expect(controller.status, ConnectionStatus.disconnected);
    });

    test('Test F：connected → waiting_backoff → connected 能正确恢复', () async {
      final status = _ScriptedStatusService([
        _snap(online: true, deep: true),
        _snap(watchPhase: BackendWatchPhase.waitingBackoff, lastResult: 'failed'),
        _snap(watchPhase: BackendWatchPhase.authenticating),
        _snap(watchPhase: BackendWatchPhase.success, lastResult: 'login-ok'),
      ]);
      final controller = _controller(status);
      addTearDown(controller.dispose);

      await controller.refreshBackendStatus(deep: true);
      expect(controller.status, ConnectionStatus.connected);

      await controller.refreshBackendStatus();
      expect(controller.status, ConnectionStatus.disconnected, reason: '退避中');

      await controller.refreshBackendStatus();
      expect(controller.status, ConnectionStatus.connecting, reason: '重新认证中');

      await controller.refreshBackendStatus();
      expect(controller.status, ConnectionStatus.connected,
          reason: '守望认证成功收尾 → 回到已连接（否则会永远卡在"连接中"）');
    });

    test('Test G：外部停掉守望（watch_running true→false）→ 不伪造断开，也回写真实值', () async {
      final status = _ScriptedStatusService([
        _snap(online: true, deep: true),
        _snap(watchRunning: false, watchPhase: BackendWatchPhase.online),
      ]);
      final controller = _controller(status);
      addTearDown(controller.dispose);

      await controller.refreshBackendStatus(deep: true);
      expect(controller.status, ConnectionStatus.connected);
      expect(controller.watchRunning, isTrue);
      expect(controller.autoConnectOn, isTrue, reason: 'GAP-01：开关读真实守望状态');

      await controller.refreshBackendStatus();
      expect(controller.watchRunning, isFalse);
      expect(controller.autoConnectOn, isFalse,
          reason: 'GAP-01/02 兼容：守望停了 → 自动连接开关显示真实 OFF');
      expect(controller.status, ConnectionStatus.connected,
          reason: '守望停 ≠ 校园网断（没有反证就不许伪造断开）—— 随后一次深探测才是判据');
    });

    test('健康会话不抖动：connected 之后连续浅探测（phase=ONLINE）仍 connected', () async {
      final status = _ScriptedStatusService([
        _snap(online: true, deep: true),
        _snap(watchPhase: BackendWatchPhase.online),
        _snap(watchPhase: BackendWatchPhase.online),
        _snap(watchPhase: BackendWatchPhase.online),
      ]);
      final controller = _controller(status);
      addTearDown(controller.dispose);

      await controller.refreshBackendStatus(deep: true);
      for (var i = 0; i < 3; i++) {
        await controller.refreshBackendStatus();
        expect(controller.status, ConnectionStatus.connected,
            reason: '浅探测带 null 是**构造性**的，不能把健康会话判成断线');
      }
    });

    test('Test H：Backend unavailable 行为不回归', () async {
      final status = _ScriptedStatusService([_snap(online: true, deep: true)]);
      final controller = _controller(status);
      addTearDown(controller.dispose);

      await controller.refreshBackendStatus(deep: true);
      expect(controller.status, ConnectionStatus.connected);

      status.failure = CredentialPurgeFailure('连接被拒绝（后端没在跑）');
      await controller.refreshBackendStatus();

      expect(controller.backendAvailable, isFalse);
      expect(controller.status, ConnectionStatus.error);
      expect(controller.lastError, startsWith('Backend unavailable'));
      expect(controller.ip, 'Not available', reason: '陈旧运行时值必须一起清掉');
      expect(controller.online, isNull);
    });

    test('error 态不被浅探测的阶段推断顶掉（失败原因留在界面上）', () async {
      final status = _ScriptedStatusService([
        _snap(watchPhase: BackendWatchPhase.offline, lastResult: 'failed'),
      ]);
      final controller = _controller(status);
      addTearDown(controller.dispose);

      // 造一个"刚刚认证失败"的 error 态（与 _connectViaBackend 的收尾一致）
      final api = _FakeFailingLogin();
      final c2 = AppController(
        connectionService: MockConnectionService(),
        networkService: MockNetworkService(),
        logService: MockLogService(),
        backendStatus: status,
        loginApi: api,
      );
      addTearDown(c2.dispose);
      await c2.connect(_cred());
      expect(c2.status, ConnectionStatus.error);
      final reason = c2.lastError;
      expect(reason, isNotNull);

      // 浅探测到达（online=null，守望阶段=OFFLINE）
      await c2.refreshBackendStatus();
      expect(c2.status, ConnectionStatus.error,
          reason: '守望阶段是推断证据，不得抹掉"刚刚登录失败"这个事实');
      expect(c2.lastError, reason, reason: '失败原因必须还在');
      expect(controller.status, ConnectionStatus.disconnected);
    });

    test('三处入口读同一个状态源（状态只有一个生产者）', () async {
      final status = _ScriptedStatusService([
        _snap(watchPhase: BackendWatchPhase.waitingBackoff, lastResult: 'failed'),
      ]);
      final controller = _controller(status);
      addTearDown(controller.dispose);

      await controller.refreshBackendStatus();
      // Dashboard / Sidebar / Tray 都走 NetworkUiStateResolver.resolve(status)
      final ui = NetworkUiStateResolver.resolve(controller.status);
      expect(ui.state, NetworkUiState.disconnected);
      expect(ui.trayLabel, '未连接');
      expect(ui.subtitle, 'No campus network');
    });
  });
}

/* ------------------------------------------------- 登录失败的替身（error 态） */

class _FakeFailingLogin implements LoginApi {
  @override
  bool get disconnectSupported => false;

  @override
  Future<LoginOutcome> login({bool force = true}) async => const LoginOutcome(
        ok: false,
        rc: 3,
        rcText: '认证失败（账号或密码错误）',
        force: true,
        lastResult: 'failed',
        kind: LoginOutcomeKind.failed,
        watchRunning: true,
      );
}

Credential _cred() => const Credential(
      school: '测试学校',
      account: 'student01',
      password: 'bad-password',
      autoLogin: false,
    );