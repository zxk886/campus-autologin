/// ApiClient 测试：**全部用本地 `HttpServer` 桩**，不依赖校园网、不调真实后端。
///
/// 覆盖（对齐本轮任务书的测试清单）：
/// 地址发现（读 data/api.json）· GET 成功 · HTTP 错误 · 超时 · 畸形 JSON ·
/// 缺 api.json · 后端不可用（连接被拒）· 回环校验。
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:campus_net/data/api/api_client.dart';
import 'package:campus_net/data/api/api_endpoints.dart';
import 'package:campus_net/data/api/api_errors.dart';
import 'package:flutter_test/flutter_test.dart';

/// 一个最小后端桩：记录请求路径，行为由 [handler] 决定。
class ApiStub {
  ApiStub(this.server, this.paths);

  final HttpServer server;
  final List<String> paths;

  int get port => server.port;

  Future<void> close() => server.close(force: true);
}

/// 启动桩。[handler] **同步**调用（要延迟就在里面起 Future，别让 listen 阻塞）。
Future<ApiStub> startStub(void Function(HttpRequest req, List<String> paths) handler) async {
  final paths = <String>[];
  final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
  server.listen((req) {
    paths.add('${req.method} ${req.uri.path}');
    handler(req, paths);
  });
  return ApiStub(server, paths);
}

/// 回一个 JSON 响应。
void replyJson(HttpRequest req, Object body, {int status = 200}) {
  req.response
    ..statusCode = status
    ..headers.contentType = ContentType('application', 'json', charset: 'utf-8')
    ..write(jsonEncode(body));
  req.response.close();
}

/// 在临时目录里写一份 `data/api.json`（字段与后端真实发现文件一致）。
Future<Directory> writeDiscovery(int port, {String address = '127.0.0.1'}) async {
  final dir = await Directory.systemTemp.createTemp('campus_api_test');
  final data = Directory('${dir.path}${Platform.pathSeparator}data');
  await data.create(recursive: true);
  await File('${data.path}${Platform.pathSeparator}api.json').writeAsString(
    jsonEncode({
      'pid': pid,
      'port': port,
      'started_at': DateTime.now().millisecondsSinceEpoch ~/ 1000,
      'address': address,
      'prefix': '/api/',
      'auto_picked': true,
    }),
  );
  return dir;
}

ApiClient clientFor(Directory dir) => ApiClient(
      appDirectory: dir,
      environment: const {}, // 不读进程环境，测试可重复
      extraRoots: const [],
    );

void main() {
  group('地址发现', () {
    test('读 data/api.json（动态端口，不硬编码）', () async {
      final stub = await startStub((req, _) => replyJson(req, {'ok': true}));
      addTearDown(stub.close);
      final dir = await writeDiscovery(stub.port);
      addTearDown(() => dir.delete(recursive: true));

      final client = clientFor(dir);
      addTearDown(client.close);
      final ep = await client.endpoint();

      expect(ep.port, stub.port);
      expect(ep.address, '127.0.0.1');
      expect(ep.prefix, '/api/');
      expect(ep.baseUrl, 'http://127.0.0.1:${stub.port}/api/');
    });

    test('缺 api.json → ApiDiscoveryError（= Backend Unavailable 语义）', () async {
      final dir = await Directory.systemTemp.createTemp('campus_api_empty');
      addTearDown(() => dir.delete(recursive: true));

      final client = clientFor(dir);
      addTearDown(client.close);
      await expectLater(
        client.getJson('/api/status'),
        throwsA(isA<ApiDiscoveryError>()),
      );
    });

    test('非回环 address → 拒绝', () async {
      final dir = await writeDiscovery(12345, address: '0.0.0.0');
      addTearDown(() => dir.delete(recursive: true));

      final client = clientFor(dir);
      addTearDown(client.close);
      await expectLater(
        client.getJson('/api/status'),
        throwsA(isA<ApiDiscoveryError>()),
      );
    });

    test('CAMPUS_LINK_API_URL 也可以（必须是回环）', () async {
      const locator = ApiEndpointLocator();
      final ep = await locator.locate(
        environment: const {'CAMPUS_LINK_API_URL': 'http://127.0.0.1:14420/api/'},
        extraRoots: const [],
      );
      expect(ep.port, 14420);

      await expectLater(
        locator.locate(
          environment: const {'CAMPUS_LINK_API_URL': 'http://10.0.0.9:14420/api/'},
          extraRoots: const [],
        ),
        throwsA(isA<ApiDiscoveryError>()),
      );
    });
  });

  group('请求与错误分类', () {
    test('GET 成功 → 解析成 Map', () async {
      final stub = await startStub((req, _) => replyJson(req, {
            'ok': true,
            'name': 'campus-autologin-local-api',
            'prefix': '/api/',
          }));
      addTearDown(stub.close);
      final dir = await writeDiscovery(stub.port);
      addTearDown(() => dir.delete(recursive: true));

      final client = clientFor(dir);
      addTearDown(client.close);

      final json = await client.getJson('/api/');
      expect(json['name'], 'campus-autologin-local-api');
      expect(stub.paths, ['GET /api/']);
    });

    test('HTTP 4xx + 标准错误体 → ApiHttpError（带 code/message）', () async {
      final stub = await startStub((req, _) => replyJson(
            req,
            {'ok': false, 'code': 'not-found', 'message': '没有这个端点'},
            status: 404,
          ));
      addTearDown(stub.close);
      final dir = await writeDiscovery(stub.port);
      addTearDown(() => dir.delete(recursive: true));

      final client = clientFor(dir);
      addTearDown(client.close);

      final Object? err = await client.getJson('/api/nope').then<Object?>(
            (v) => v,
            onError: (Object e) => e,
          );
      expect(err, isA<ApiHttpError>());
      final http = err! as ApiHttpError;
      expect(http.statusCode, 404);
      expect(http.code, 'not-found');
      expect(http.message, '没有这个端点');
    });

    test('超时 → ApiTimeoutError', () async {
      final stub = await startStub((req, _) {
        // 故意慢：超过客户端给的 80ms 超时
        unawaited(Future<void>.delayed(
          const Duration(milliseconds: 500),
          () => replyJson(req, {'ok': true}),
        ));
      });
      addTearDown(stub.close);
      final dir = await writeDiscovery(stub.port);
      addTearDown(() => dir.delete(recursive: true));

      final client = clientFor(dir);
      addTearDown(client.close);

      await expectLater(
        client.getJson('/api/status', timeout: const Duration(milliseconds: 80)),
        throwsA(isA<ApiTimeoutError>()),
      );
    });

    test('畸形 JSON → ApiDecodeError', () async {
      final stub = await startStub((req, _) {
        req.response
          ..statusCode = 200
          ..write('这不是 JSON');
        req.response.close();
      });
      addTearDown(stub.close);
      final dir = await writeDiscovery(stub.port);
      addTearDown(() => dir.delete(recursive: true));

      final client = clientFor(dir);
      addTearDown(client.close);

      await expectLater(
        client.getJson('/api/status'),
        throwsA(isA<ApiDecodeError>()),
      );
    });

    test('后端不可用（连接被拒）→ ApiConnectionError，且会作废地址缓存', () async {
      final stub = await startStub((req, _) => replyJson(req, {'ok': true}));
      final dir = await writeDiscovery(stub.port);
      addTearDown(() => dir.delete(recursive: true));

      final client = clientFor(dir);
      addTearDown(client.close);

      // 先成功一次（缓存地址）
      await client.getJson('/api/status');
      expect(client.endpointOrNull, isNotNull);

      // 关掉后端：下次请求应报"后端不可用"，并把缓存地址作废
      // （端口是内核分配的 → 后端重启会换端口 → 必须重新发现）
      await stub.close();
      await expectLater(
        client.getJson('/api/status'),
        throwsA(isA<ApiConnectionError>()),
      );
      expect(client.endpointOrNull, isNull);
    });
  });
}
