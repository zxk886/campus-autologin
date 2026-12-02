/// v1.1 GAP-12「网络状态必要字段补齐」的回归测试。
///
/// 补齐的是**后端早就真实下发、契约此前漏登记**的三个键：
///
/// | 键 | 真实语义 | 展示值 |
/// |---|---|---|
/// | `network.wifi` | 网卡状态**内部码**（`connected`/`disconnected`/`unknown`/`""`） | `wifi_text`（后端已翻好，界面不再映射） |
/// | `network.gateway` | 默认网关**原值**（读不到为空串） | `gateway_text`（读不到为「读不到」） |
/// | `network.detail` | 网络体检的**一句现场说明**（浅探测为空串） | GAP-12 起在 Devices 页显示 |
///
/// 纪律：**后端可能为空的值不许被界面编造** —— 空 → 既有空值规则「暂未获取」，
/// 绝不显示一个假的网关/假的"正常"。
library;

import 'package:campus_net/app/theme/app_theme.dart';
import 'package:campus_net/core/models/app_settings.dart';
import 'package:campus_net/core/models/backend_snapshot.dart';
import 'package:campus_net/core/services/backend_status_service.dart';
import 'package:campus_net/data/api/api_errors.dart';
import 'package:campus_net/data/api/dto/status_dto.dart';
import 'package:campus_net/data/services/mock_connection_service.dart';
import 'package:campus_net/data/services/mock_log_service.dart';
import 'package:campus_net/data/services/mock_network_service.dart';
import 'package:campus_net/presentation/controllers/app_controller.dart';
import 'package:campus_net/presentation/pages/devices/devices_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';

/// 深/浅两种真实形状（取自后端 `status_manager._collect_network` 的两条分支）。
Map<String, dynamic> _networkJson({required bool deep}) => deep
    ? {
        'wifi': 'connected',
        'wifi_text': '已连接',
        'ssid': 'CampusWiFi',
        'ip': '10.0.0.5',
        'dns': '通',
        'https': '通',
        'gateway': '10.0.0.1',
        'gateway_text': '10.0.0.1',
        'online': false,
        'verdict': 'auth-maybe-lost',
        'detail': 'WiFi/IP 正常但公网不可达（dns=通、https=不通）——疑似认证失效',
      }
    : {
        'wifi': '',
        'wifi_text': '未检测',
        'ssid': '未检测',
        'ip': '10.0.0.5',
        'dns': '未测',
        'https': '未测',
        'gateway': '10.0.0.1', // 网关深浅都真取
        'gateway_text': '10.0.0.1',
        'online': null,
        'verdict': '',
        'detail': '', // 浅探测本轮没体检
      };

class _FakeStatusService implements BackendStatusService {
  _FakeStatusService(this.payload);
  final Map<String, dynamic> payload;

  @override
  Future<BackendSnapshot> fetchStatus({bool deep = false}) async =>
      BackendSnapshot(
        deep: deep,
        ssid: payload['ssid'] as String,
        ip: payload['ip'] as String,
        wifiText: payload['wifi_text'] as String,
        online: payload['online'] as bool?,
        verdict: payload['verdict'] as String,
        detail: payload['detail'] as String,
        gateway: payload['gateway'] as String,
        dns: payload['dns'] as String,
        https: payload['https'] as String,
        portal: 'unknown',
        portalText: '',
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
        autostartOk: true,
        autostartText: '计划任务',
        autostartMode: 'task',
        ocrOk: true,
        ocrText: '可用',
        healthy: true,
        badItems: const [],
        generatedAt: null,
        latency: null,
        latencyMeasured: false,
      );

  @override
  Future<Duration> measureLatency() async => const Duration(milliseconds: 1);
}

AppController _controller(Map<String, dynamic> payload) => AppController(
      connectionService: MockConnectionService(),
      networkService: MockNetworkService(),
      logService: MockLogService(),
      backendStatus: _FakeStatusService(payload),
      initialSettings: AppSettings.defaults(),
    );

Widget _host(AppController c) => ChangeNotifierProvider<AppController>.value(
      value: c,
      child: MaterialApp(
        theme: buildTheme(dark: true),
        home: const Scaffold(
          backgroundColor: Colors.transparent,
          body: DevicesPage(),
        ),
      ),
    );

void main() {
  group('DTO 解析：三个补齐的键', () {
    test('深探测：wifi / gateway / detail 都解析出来', () {
      final dto = NetworkDto.fromJson(_networkJson(deep: true));

      expect(dto.wifi, 'connected', reason: '内部码原样透传（界面用 wifi_text 显示）');
      expect(dto.gateway, '10.0.0.1');
      expect(dto.detail, contains('疑似认证失效'));
      // 既有字段一个都没动
      expect(dto.wifiText, '已连接');
      expect(dto.detail, isNot(contains('未检测')));
    });

    test('浅探测：三位都按"本轮没测/占位"给值，不抛、不造假', () {
      final dto = NetworkDto.fromJson(_networkJson(deep: false));

      expect(dto.wifi, isEmpty, reason: '浅探测下发空串（不是编造的 connected）');
      expect(dto.detail, isEmpty, reason: '浅探测本轮没体检 → 空，不是"没问题"');
      expect(dto.gateway, '10.0.0.1', reason: '网关深浅都真取');
      expect(dto.online, isNull, reason: '三态保留（未测）');
    });

    test('键缺失（契约漂移）→ **响亮报错**，不静默变空串', () {
      // 读取器是严格的：除显式可空字段（`online` / `probe_ms`）外，
      // 缺键/值为 null 一律抛 `ApiContractError` —— 结构问题要报红，
      // 不能"少一格"或"显示空"（那是静默漂移）。
      expect(() => NetworkDto.fromJson(const <String, dynamic>{}),
          throwsA(isA<ApiContractError>()));
    });
  });

  group('控制器：把 detail 带进界面状态', () {
    test('深探测 → 保留后端那句说明；既有字段不受影响', () async {
      final controller = _controller(_networkJson(deep: true));
      addTearDown(controller.dispose);

      await controller.refreshBackendStatus(deep: true);

      expect(controller.detail, contains('疑似认证失效'));
      expect(controller.gateway, '10.0.0.1');
      expect(controller.dns, '通');
      expect(controller.wifiText, '已连接');
    });

    test('浅探测 → detail 为空（界面据此显示「暂未获取」，不编造）', () async {
      final controller = _controller(_networkJson(deep: false));
      addTearDown(controller.dispose);

      await controller.refreshBackendStatus();

      expect(controller.detail, isEmpty);
      expect(controller.gateway, '10.0.0.1', reason: '网关不因浅探测而丢');
    });
  });

  group('Devices 页：显示诊断细节（含空值规则）', () {
    testWidgets('有细节 → 显示后端原文', (tester) async {
      final controller = _controller(_networkJson(deep: true));
      addTearDown(controller.dispose);
      await controller.refreshBackendStatus(deep: true);

      tester.view.physicalSize = const Size(800, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      await tester.pumpWidget(_host(controller));
      await tester.pump();

      expect(find.text('诊断细节'), findsOneWidget);
      expect(find.textContaining('疑似认证失效'), findsWidgets);
    });

    testWidgets('浅探测（空值）→ 显示「暂未获取」，**不**编造', (tester) async {
      final controller = _controller(_networkJson(deep: false));
      addTearDown(controller.dispose);
      await controller.refreshBackendStatus();

      tester.view.physicalSize = const Size(800, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      await tester.pumpWidget(_host(controller));
      await tester.pump();

      expect(find.text('诊断细节'), findsOneWidget);
      expect(find.textContaining('暂未获取'), findsWidgets);
      // 网关是真值，仍按真值显示（证明"空值规则"只作用于空的那一项）
      expect(find.text('10.0.0.1'), findsWidgets);
    });

    testWidgets('既有行一个都没少（状态 / SSID / WiFi / 网关 / DNS）', (tester) async {
      final controller = _controller(_networkJson(deep: true));
      addTearDown(controller.dispose);
      await controller.refreshBackendStatus(deep: true);

      tester.view.physicalSize = const Size(800, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      await tester.pumpWidget(_host(controller));
      await tester.pump();

      for (final title in <String>[
        '状态',
        '诊断细节',
        'SSID',
        'WiFi',
        '本机 IP',
        '网关',
        'DNS',
        '延迟',
        '最近连接',
      ]) {
        expect(find.text(title), findsOneWidget, reason: '缺了行：$title');
      }
    });
  });
}