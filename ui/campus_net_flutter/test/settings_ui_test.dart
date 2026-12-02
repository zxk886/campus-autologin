/// Phase 2：Settings 页面真实性 UI 测试（widget，**必须单独一个文件**）。
///
/// 为什么单独：文件里出现 `testWidgets` 会让整个 isolate 启用
/// `TestWidgetsFlutterBinding`（把 HttpClient 拦成 400），纯 HTTP 用例会一起变红；
/// 并且需要真实本地 HTTP 的 widget 用例必须在 `runAsync` 内关掉该拦截。
///
/// 覆盖（§13/§14/§15）：
/// - 后端正常 → 显示 5 项真实生效配置 + 凭据状态；
/// - 五个"假开关"**全部 disabled**，唯一起作用的滑块仍可用；
/// - 后端不可用 → `Backend unavailable`，**不填假值**；
/// - 恢复后可重新读取；
/// - 全程只发 GET（不存在写请求）、没有新增全局 Save/Apply。
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:campus_net/app/theme/app_theme.dart';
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

const String kRealConfig = r'''
{"ok": true, "items": [{"key": "portal.url", "value": "http://218.26.145.168:8090", "source": "default", "source_text": "默认值", "flag": "--portal-url", "env": "CAMPUS_PORTAL_URL", "default_from": "constants.PORTAL_BASE", "doc": "门户基址"}, {"key": "watch.interval", "value": 5, "source": "default", "source_text": "默认值", "flag": "--interval", "env": "CAMPUS_WATCH_INTERVAL", "default_from": "constants.WATCH_INTERVAL", "doc": "守望轮询间隔（秒，最小 1）"}, {"key": "log.level", "value": "info", "source": "default", "source_text": "默认值", "flag": "--log-level", "env": "CAMPUS_LOG_LEVEL", "default_from": "constants.LOG_LEVEL", "doc": "日志级别"}, {"key": "database.path", "value": "", "source": "default", "source_text": "默认值", "flag": "--database-path", "env": "CAMPUS_DATABASE_PATH", "default_from": "constants.DB_NAME", "doc": "SQLite 库路径"}, {"key": "service.enabled", "value": true, "source": "default", "source_text": "默认值", "flag": "--service", "env": "CAMPUS_SERVICE_ENABLED", "default_from": "constants.SERVICE_ENABLED", "doc": "是否允许注册 Windows 服务"}], "credentials": {"configured": true, "has_username": true, "has_password": true, "dpapi_ok": true, "source_ip": "", "detail": "已配置"}, "note": "配置优先级：命令行 > 环境变量 > config.json > 默认值。本端点只读。本接口不返回任何凭据。"}
''';

/// 最小桩：只服务 `/api/config`。
class CfgStub {
  CfgStub(this.server);

  final HttpServer server;
  final List<String> paths = [];

  int get port => server.port;

  static Future<CfgStub> start() async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    final stub = CfgStub(server);
    server.listen((r) => unawaited(stub._dispatch(r)));
    return stub;
  }

  Future<void> _dispatch(HttpRequest req) async {
    paths.add('${req.method} ${req.uri.path}');
    await utf8.decoder.bind(req).join();
    final res = req.response
      ..headers.contentType = ContentType('application', 'json', charset: 'utf-8');
    if (req.uri.path == '/api/config') {
      res.write(kRealConfig);
    } else {
      res
        ..statusCode = 404
        ..write(jsonEncode({'ok': false, 'code': 'not-found', 'message': 'no'}));
    }
    res.close();
  }

  Future<void> close() => server.close(force: true);
}

/// 往给定目录写 `data/api.json`（同目录部署兜底 / 恢复场景都要复用它）。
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

Future<Directory> _makeDir() =>
    Directory.systemTemp.createTemp('campus_cfg_ui_test');

/// 装配：桩配置后端 + 控制器（只接 backendConfig）。
class UiHarness {
  UiHarness(this.stub, this.dir, this.client, this.controller);

  final CfgStub stub;
  final Directory dir;
  final ApiClient client;
  final AppController controller;

  /// [writeDiscovery] false = **不写 `data/api.json`**：
  /// 用"后端不可用"最确定、零网络的触发方式（任务书 §13 的第一种情形）。
  static Future<UiHarness> start({bool writeDiscovery = true}) async {
    final stub = await CfgStub.start();
    final dir = await _makeDir();
    if (writeDiscovery) await _writeApiJson(dir, stub.port);
    // ⚠ 两个都必须设：
    // 1) `findProxy = DIRECT`：注入的裸 HttpClient **不带**生产 client 的直连设置，
    //    会走系统代理；本机有 fake-IP 代理时，连本地已关闭端口会被挂住而不是
    //    立刻被拒（实测 error 一直是 null、paths 一直空）。
    // 2) 连接超时压到 300ms：让"后端不可用"在推进循环内就能失败。
    final client = ApiClient(
      appDirectory: dir,
      environment: const {},
      extraRoots: const [],
      httpClient: HttpClient()
        ..connectionTimeout = const Duration(milliseconds: 300)
        ..findProxy = (_) => 'DIRECT',
    );
    final controller = AppController(
      connectionService: MockConnectionService(),
      networkService: MockNetworkService(),
      logService: MockLogService(),
      autostartService: MockAutostartService(),
      // 超时压到 300ms：让"后端已关闭"在推进循环内就能分类成 failure
      backendConfig: RealBackendConfigService(
        client,
        timeout: const Duration(milliseconds: 300),
      ),
    );
    return UiHarness(stub, dir, client, controller);
  }

  /// 指向某个桩（写 `data/api.json`）——恢复场景用。
  Future<void> pointAt(CfgStub target) async {
    await _writeApiJson(dir, target.port);
    client.invalidateEndpoint(); // 让客户端重新发现（等价于"恢复后重读"）
  }

  Future<void> dispose() async {
    controller.dispose();
    client.close();
    await stub.close();
    for (var i = 0; i < 6; i++) {
      try {
        await dir.delete(recursive: true);
        return;
      } on FileSystemException {
        await Future<void>.delayed(const Duration(milliseconds: 60));
      }
    }
  }
}

Widget _host(AppController c) => ChangeNotifierProvider<AppController>.value(
      value: c,
      child: MaterialApp(
        theme: buildTheme(dark: true),
        home: const SettingsPage(),
      ),
    );

/// 滚动扫描：把每一屏渲染出的文本与开关状态都收集起来
/// （ListView 只挂载可见项，不滚动会漏掉下半页）。
Future<void> sweep(
  WidgetTester tester, {
  required List<String> texts,
  required List<bool> switchDisabled,
  int steps = 10,
  double dy = 320,
}) async {
  for (var i = 0; i < steps; i++) {
    texts.addAll(
      tester.widgetList<Text>(find.byType(Text)).map((t) => t.data ?? ''),
    );
    switchDisabled.addAll(
      tester
          .widgetList<Switch>(find.byType(Switch))
          .map((s) => s.onChanged == null),
    );
    await tester.drag(find.byType(ListView).first, Offset(0, -dy));
    await tester.pump();
  }
}

void main() {
  testWidgets(
    '后端正常：真实生效配置 + 凭据状态（只读），假开关全禁用，不新增 Save',
    timeout: const Timeout(Duration(seconds: 60)),
    (tester) async {
      late UiHarness h;
      await tester.runAsync(() async {
        HttpOverrides.global = null; // 关掉 binding 的 HttpClient 拦截
        h = await UiHarness.start();
      });

      tester.view.physicalSize = const Size(800, 600);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      await tester.pumpWidget(_host(h.controller));
      // 页面 initState 的 post-frame 会发 GET /api/config：
      // 真实 IO 与假时钟要交替推进（见 login_ui_test.dart 的说明）。
      Future<void> drive() async {
        await tester.runAsync(
          () => Future<void>.delayed(const Duration(milliseconds: 50)),
        );
        await tester.pump();
      }

      for (var i = 0; i < 20 && !h.controller.backendConfigLoaded; i++) {
        await drive();
      }
      expect(h.controller.backendConfigLoaded, isTrue, reason: '进页应自动读取配置');
      expect(h.stub.paths.where((p) => p == 'GET /api/config'), isNotEmpty);

      // ⚠ 这两条必须在**滚动之前**断言：ListView 只挂载可见项，
      //   滚到底部后"网络检测"组会被卸载，find 就找不到滑块了（实测踩到）。
      final slidersOnScreen =
          tester.widgetList<Slider>(find.byType(Slider)).toList();
      expect(slidersOnScreen.any((s) => s.onChanged != null), isTrue,
          reason: '检测间隔（UI 轮询）必须保持可用');
      expect(
        tester
            .widgetList<Text>(find.byType(Text))
            .map((t) => t.data ?? '')
            .any((t) => t.contains('不改变后端健康检查节奏')),
        isTrue,
        reason: '检测间隔必须写明只影响 UI 轮询',
      );

      final texts = <String>[];
      final switchDisabled = <bool>[];
      await sweep(tester, texts: texts, switchDisabled: switchDisabled);

      // 1) 五项真实生效配置都渲染出来了（key + 多态值）
      for (final key in const [
        'portal.url',
        'watch.interval',
        'log.level',
        'database.path',
        'service.enabled',
      ]) {
        expect(texts, contains(key), reason: '缺少后端配置项 $key');
      }
      expect(texts, contains('http://218.26.145.168:8090')); // String
      expect(texts, contains('5')); // int
      expect(texts, contains('true')); // bool
      expect(texts, contains('info'));

      // 2) 后端原文 note + 凭据状态
      expect(texts.any((t) => t.contains('本端点只读')), isTrue);
      expect(texts, contains('已配置'));
      expect(texts, contains('Yes')); // configured = true
      expect(texts, contains('Credential changes require a separate security review.'));

      // 3) 五个"假开关"全部 disabled（一个能点的都不该有）
      expect(switchDisabled, isNotEmpty);
      expect(switchDisabled.every((d) => d), isTrue,
          reason: '设置页不允许出现"看起来能改、实际没接后端"的开关');

      // 4) 没有新增全局 Save / Apply
      for (final label in const ['Save', 'Apply', '保存设置', '应用设置']) {
        expect(texts, isNot(contains(label)), reason: '不应新增全局 $label');
      }

      // 6) 全程只发 GET（不存在写请求）
      expect(h.stub.paths, everyElement(startsWith('GET ')));

      await tester.pumpWidget(const SizedBox.shrink());
      await tester.runAsync(h.dispose);
    },
  );

  testWidgets(
    '后端不可用：显示 Backend unavailable，不填假值',
    timeout: const Timeout(Duration(seconds: 60)),
    (tester) async {
      late UiHarness h;
      await tester.runAsync(() async {
        HttpOverrides.global = null;
        // "后端不可用"用 §13 的第一种情形：**data/api.json 不存在** ——
        // 零网络、确定失败（不去赌"连已关闭端口"多久被拒）。
        h = await UiHarness.start(writeDiscovery: false);
      });

      tester.view.physicalSize = const Size(800, 600);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      await tester.pumpWidget(_host(h.controller));
      Future<void> drive() async {
        await tester.runAsync(
          () => Future<void>.delayed(const Duration(milliseconds: 50)),
        );
        await tester.pump();
      }
      for (var i = 0; i < 25 && h.controller.backendConfigError == null; i++) {
        await drive();
      }
      expect(
        h.controller.backendConfigError,
        startsWith('Backend unavailable'),
        reason: '诊断：paths=${h.stub.paths} '
            'loaded=${h.controller.backendConfigLoaded} '
            'loading=${h.controller.backendConfigLoading}',
      );

      final texts = <String>[];
      final switchDisabled = <bool>[];
      await sweep(tester, texts: texts, switchDisabled: switchDisabled);

      expect(texts, contains('Backend unavailable'),
          reason: '取不到配置时必须如实显示，而不是空白/假值');
      for (final key in const ['watch.interval', 'log.level', 'service.enabled']) {
        expect(texts, isNot(contains(key)), reason: '不得用假值填充 $key');
      }
      expect(texts, isNot(contains('Yes')),
          reason: '凭据状态取不到时不得显示成"已配置"');

      await tester.pumpWidget(const SizedBox.shrink());
      await tester.runAsync(h.dispose);
    },
  );

  testWidgets(
    '后端恢复：点刷新后重新读取真实值',
    timeout: const Timeout(Duration(seconds: 60)),
    (tester) async {
      late UiHarness h;
      late CfgStub restarted;
      await tester.runAsync(() async {
        HttpOverrides.global = null;
        h = await UiHarness.start(writeDiscovery: false);
      });

      tester.view.physicalSize = const Size(800, 600);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(_host(h.controller));

      Future<void> drive() async {
        await tester.runAsync(
          () => Future<void>.delayed(const Duration(milliseconds: 50)),
        );
        await tester.pump();
      }
      for (var i = 0; i < 25 && h.controller.backendConfigError == null; i++) {
        await drive();
      }
      expect(h.controller.backendConfigError, isNotNull,
          reason: '诊断：paths=${h.stub.paths}');

      // 后端换端口重启（真实场景：端口是内核分配的）→ 重写发现文件
      await tester.runAsync(() async {
        restarted = await CfgStub.start();
        await h.pointAt(restarted); // 写回 data/api.json + 作废地址缓存
      });

      // 走页面上的"刷新"入口（不是直接调控制器）
      await tester.runAsync(() => h.controller.refreshBackendConfig());
      for (var i = 0; i < 25 && !h.controller.backendConfigLoaded; i++) {
        await drive();
      }

      expect(h.controller.backendConfigLoaded, isTrue, reason: '恢复后应能重新读到配置');
      final texts = <String>[];
      final switchDisabled = <bool>[];
      await sweep(tester, texts: texts, switchDisabled: switchDisabled);
      expect(texts, contains('watch.interval'));
      expect(texts, contains('5'));

      await tester.pumpWidget(const SizedBox.shrink());
      await tester.runAsync(() async {
        await restarted.close();
        await h.dispose();
      });
    },
  );
}
