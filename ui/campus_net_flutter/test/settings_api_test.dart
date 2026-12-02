/// Phase 2：`GET /api/config` 接入测试（**纯 test()，不混 testWidgets**）。
///
/// ⚠ 不混 widget 测试的原因见 `login_ui_test.dart` 顶部：只要文件里出现
/// `testWidgets`，整个 isolate 启用 `TestWidgetsFlutterBinding`，
/// 所有 `HttpClient` 会被拦成 400，纯 HTTP 用例会集体变红。
///
/// 覆盖：正常解析 / 多态 value（String·int·bool）/ 缺字段 / 类型错误 /
/// 后端不可用 / 凭据状态 / 不泄露明文 / 只发 GET（**不存在写请求**）/
/// 改 UI 轮询间隔不影响后端配置。
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:campus_net/data/api/api_client.dart';
import 'package:campus_net/data/services/mock_autostart_service.dart';
import 'package:campus_net/data/services/mock_connection_service.dart';
import 'package:campus_net/data/services/mock_log_service.dart';
import 'package:campus_net/data/services/mock_network_service.dart';
import 'package:campus_net/data/services/real_backend_config_service.dart';
import 'package:campus_net/presentation/controllers/app_controller.dart';
import 'package:flutter_test/flutter_test.dart';

/// 真实响应（取自 `evidence/api-contract-2026-10-05/config.json`，原样）。
const String kRealConfig = r'''
{"ok": true, "items": [{"key": "portal.url", "value": "http://218.26.145.168:8090", "source": "default", "source_text": "默认值", "flag": "--portal-url", "env": "CAMPUS_PORTAL_URL", "default_from": "constants.PORTAL_BASE", "doc": "门户基址"}, {"key": "watch.interval", "value": 5, "source": "default", "source_text": "默认值", "flag": "--interval", "env": "CAMPUS_WATCH_INTERVAL", "default_from": "constants.WATCH_INTERVAL", "doc": "守望轮询间隔（秒，最小 1）"}, {"key": "log.level", "value": "info", "source": "default", "source_text": "默认值", "flag": "--log-level", "env": "CAMPUS_LOG_LEVEL", "default_from": "constants.LOG_LEVEL", "doc": "日志级别"}, {"key": "database.path", "value": "", "source": "default", "source_text": "默认值", "flag": "--database-path", "env": "CAMPUS_DATABASE_PATH", "default_from": "constants.DB_NAME", "doc": "SQLite 库路径"}, {"key": "service.enabled", "value": true, "source": "default", "source_text": "默认值", "flag": "--service", "env": "CAMPUS_SERVICE_ENABLED", "default_from": "constants.SERVICE_ENABLED", "doc": "是否允许注册 Windows 服务"}], "credentials": {"configured": true, "has_username": true, "has_password": true, "dpapi_ok": true, "source_ip": "", "detail": "已配置"}, "note": "配置优先级：命令行 > 环境变量 > config.json > 默认值。本端点只读。本接口不返回任何凭据。"}
''';

/// 可配置的配置桩：默认返回真实样本；可注入缺失字段 / 类型错误 / 假凭据键。
class ConfigStub {
  ConfigStub(this.server);

  final HttpServer server;
  final List<String> paths = [];

  Map<String, dynamic>? bodyOverride;
  bool returnsNonJson = false;
  int? httpStatus;

  int get port => server.port;

  static Future<ConfigStub> start() async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    final stub = ConfigStub(server);
    server.listen((r) => unawaited(stub._dispatch(r)));
    return stub;
  }

  Future<void> _dispatch(HttpRequest req) async {
    paths.add('${req.method} ${req.uri.path}');
    await utf8.decoder.bind(req).join(); // 吃掉 body（GET 通常为空）
    final res = req.response
      ..headers.contentType = ContentType('application', 'json', charset: 'utf-8');

    if (httpStatus != null) {
      res
        ..statusCode = httpStatus!
        ..write(jsonEncode({'ok': false, 'code': 'internal', 'message': '服务内部错误'}));
      res.close();
      return;
    }
    if (returnsNonJson) {
      res.write('不是 JSON');
      res.close();
      return;
    }
    if (req.uri.path == '/api/config') {
      res.write(jsonEncode(bodyOverride ?? jsonDecode(kRealConfig)));
    } else {
      res
        ..statusCode = 404
        ..write(jsonEncode({'ok': false, 'code': 'not-found', 'message': 'no'}));
    }
    res.close();
  }

  Future<void> close() => server.close(force: true);
}

Future<Directory> writeDiscovery(int port) async {
  final dir = await Directory.systemTemp.createTemp('campus_cfg_test');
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
  return dir;
}

ApiClient clientFor(Directory dir) => ApiClient(
      appDirectory: dir,
      environment: const {},
      extraRoots: const [],
    );

/// 一次装配：桩 + 真实配置服务 + 控制器。
class Harness {
  Harness(this.stub, this.dir, this.client, this.controller);

  final ConfigStub stub;
  final Directory dir;
  final ApiClient client;
  final AppController controller;

  static Future<Harness> start() async {
    final stub = await ConfigStub.start();
    final dir = await writeDiscovery(stub.port);
    final client = clientFor(dir);
    final controller = AppController(
      connectionService: MockConnectionService(),
      networkService: MockNetworkService(),
      logService: MockLogService(),
      autostartService: MockAutostartService(),
      backendConfig: RealBackendConfigService(client),
    );
    return Harness(stub, dir, client, controller);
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

void main() {
  group('/api/config 解析（真实样本）', () {
    test('正常解析：5 项、顺序固定、note 与凭据状态都在', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);

      await h.controller.refreshBackendConfig();

      expect(h.controller.backendConfigLoaded, isTrue);
      expect(h.controller.backendConfigError, isNull);
      final items = h.controller.backendConfigItems;
      expect(items.map((e) => e.key).toList(), [
        'portal.url',
        'watch.interval',
        'log.level',
        'database.path',
        'service.enabled',
      ]);
      expect(h.controller.backendConfigNote, contains('本端点只读'));

      final cred = h.controller.backendCredentials;
      expect(cred.configured, isTrue);
      expect(cred.hasUsername, isTrue);
      expect(cred.hasPassword, isTrue);
      expect(cred.dpapiOk, isTrue);
      expect(cred.detail, '已配置');
    });

    test('value 保持多态：String / int / bool（并只做显示格式化）', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);
      await h.controller.refreshBackendConfig();

      final byKey = {for (final i in h.controller.backendConfigItems) i.key: i};

      expect(byKey['portal.url']!.value, isA<String>());
      expect(byKey['portal.url']!.displayValue, 'http://218.26.145.168:8090');

      expect(byKey['watch.interval']!.value, isA<int>());
      expect(byKey['watch.interval']!.value, 5);
      expect(byKey['watch.interval']!.displayValue, '5');

      expect(byKey['service.enabled']!.value, isA<bool>());
      expect(byKey['service.enabled']!.displayValue, 'true');

      // 空串是"未设置" → 显示占位（不显示空白）
      expect(byKey['database.path']!.isEmptyValue, isTrue);
      expect(byKey['database.path']!.displayValue, '—');
    });

    test('缺字段 → ApiContractError（不兜底成默认值）', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);
      final body = jsonDecode(kRealConfig) as Map<String, dynamic>;
      ((body['items'] as List).first as Map).remove('source_text');
      h.stub.bodyOverride = body;

      await h.controller.refreshBackendConfig();

      expect(h.controller.backendConfigLoaded, isFalse);
      expect(h.controller.backendConfigItems, isEmpty);
      expect(h.controller.backendConfigError, startsWith('Invalid response'));
    });

    test('类型错误（value 整个 items 不是数组）→ Invalid response', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);
      final body = jsonDecode(kRealConfig) as Map<String, dynamic>;
      body['items'] = 'oops';
      h.stub.bodyOverride = body;

      await h.controller.refreshBackendConfig();

      expect(h.controller.backendConfigLoaded, isFalse);
      expect(h.controller.backendConfigError, startsWith('Invalid response'));
    });

    test('后端不可用 → Backend unavailable（且不填假值）', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);
      await h.stub.close();

      await h.controller.refreshBackendConfig();

      expect(h.controller.backendConfigLoaded, isFalse);
      expect(h.controller.backendConfigItems, isEmpty);
      expect(h.controller.backendConfigError, startsWith('Backend unavailable'));
    });

    test('HTTP 500 → Server error', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);
      h.stub.httpStatus = 500;

      await h.controller.refreshBackendConfig();

      expect(h.controller.backendConfigError, startsWith('Server error'));
      expect(h.controller.backendConfigItems, isEmpty);
    });

    test('畸形 JSON → Invalid response', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);
      h.stub.returnsNonJson = true;

      await h.controller.refreshBackendConfig();

      expect(h.controller.backendConfigError, startsWith('Invalid response'));
    });
  });

  group('凭据安全', () {
    test('后端即使多给敏感键，也不会进入 UI 模型', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);
      final body = jsonDecode(kRealConfig) as Map<String, dynamic>;
      // 假想后端"多给"了敏感字段（真实实现不会）→ UI 必须完全忽略
      (body['credentials'] as Map)['password'] = 'hunter2';
      (body['credentials'] as Map)['username'] = 'student01';
      h.stub.bodyOverride = body;

      await h.controller.refreshBackendConfig();

      final dumped = h.controller.backendCredentials.toString() +
          h.controller.backendConfigItems.map((e) => e.toString()).join() +
          h.controller.backendConfigNote;
      expect(dumped.contains('hunter2'), isFalse, reason: '明文口令不得进入 UI 模型');
      expect(dumped.contains('student01'), isFalse, reason: '明文用户名不得进入 UI 模型');
      // 模型里也没有 source_ip 这种诊断字段
      expect(dumped.contains('source_ip'), isFalse);
    });
  });

  group('只读 & 不干扰后端（§8/§15）', () {
    test('全程只发 GET：不存在任何写请求', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);

      await h.controller.refreshBackendConfig();
      await h.controller.refreshBackendConfig(); // 再来一次

      expect(h.stub.paths, everyElement(startsWith('GET ')));
      expect(h.stub.paths.where((p) => p.startsWith('POST')), isEmpty);
      expect(h.stub.paths.where((p) => p.startsWith('PUT')), isEmpty);
      expect(h.stub.paths.where((p) => p.startsWith('PATCH')), isEmpty);
    });

    test('改 UI 轮询间隔不会动后端配置（watch.interval 仍是 5）', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);

      await h.controller.refreshBackendConfig();
      final before = h.controller.backendConfigItems
          .firstWhere((i) => i.key == 'watch.interval')
          .value;

      // 用户把 UI 检测间隔从 10 改到 60（真实生效：只影响 UI 轮询）
      h.controller.updateConfig(h.controller.config.copyWith(checkIntervalSec: 60));
      expect(h.controller.config.checkIntervalSec, 60);

      await h.controller.refreshBackendConfig();
      final after = h.controller.backendConfigItems
          .firstWhere((i) => i.key == 'watch.interval')
          .value;

      expect(after, before, reason: '后端 watch.interval 不受 UI 设置影响');
      expect(after, 5);
      expect(h.stub.paths, everyElement(startsWith('GET ')),
          reason: '改 UI 设置不得触发任何写请求');
    });

    test('并发刷新被合并（不会每次 rebuild 都打后端）', () async {
      final h = await Harness.start();
      addTearDown(h.dispose);

      await Future.wait([
        h.controller.refreshBackendConfig(),
        h.controller.refreshBackendConfig(),
        h.controller.refreshBackendConfig(),
      ]);

      expect(h.stub.paths.length, 1, reason: '三连调用应合并成一次请求');
    });
  });
}
