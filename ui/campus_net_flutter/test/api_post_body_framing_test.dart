/// 回归测试：**`POST` 的请求体必须走 `Content-Length`，绝不能是 chunked**。
///
/// ## 为什么钉死这条（2026-10-06 v1.0.1 手工验收时实测的缺陷）
///
/// 后端是 Python `http.server`，`_parse()` **只按 `Content-Length` 读体**
/// （`campus-autologin/src/api/server.py`：`int(self.headers.get("Content-Length") or 0)`
/// → `self.rfile.read(length)`），**不认 `Transfer-Encoding: chunked`**。
///
/// 而 dart:io 的 `HttpClientRequest` 在**未设 `contentLength`** 时会自动改走
/// chunked —— 于是 `POST /api/login` 的 14 字节 `{"force":true}` 一个字节都没被
/// 消费，残留在 keep-alive 连接上被当成"下一条请求行"（后端日志实测：
/// `api code 400, message Bad request syntax ('E')`，`E` 就是 0xE = 14 的
/// 块长度行），连接协议从此错位；客户端把错位响应喂给 dart:io 的解析器，
/// 抛 `HttpException("Invalid request method")`（该文案是解析器对"响应流不以
/// 状态行开头"的措辞），界面于是挂上
/// `Backend unavailable — 本地后端连接异常：Invalid request method`
/// —— 而**认证其实已经成功**（后端日志同期有"登录成功，网络已恢复 ✓"）。
///
/// ## 为什么用**裸 socket**而不是 `HttpServer` 桩
///
/// dart:io 的 `HttpServer` 自己会解码 chunked（它俩是同一套实现），用它做桩
/// 时"chunked 也能把 body 读全"，缺陷会被掩盖。裸 socket 看到的是**线上原始
/// 字节**，能直接断言帧格式本身。
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:campus_net/data/api/api_client.dart';
import 'package:flutter_test/flutter_test.dart';

/// 与后端发现文件同形的 `data/api.json`。
Future<Directory> _writeDiscovery(int port) async {
  final dir = await Directory.systemTemp.createTemp('campus_post_wire');
  final data = Directory('${dir.path}${Platform.pathSeparator}data');
  await data.create(recursive: true);
  await File('${data.path}${Platform.pathSeparator}api.json').writeAsString(
    jsonEncode({
      'pid': pid,
      'port': port,
      'started_at': DateTime.now().millisecondsSinceEpoch ~/ 1000,
      'address': '127.0.0.1',
      'prefix': '/api/',
      'auto_picked': true,
    }),
  );
  return dir;
}

/// 裸 socket 桩：记下客户端发来的**原始字节**，再回一个最小合法响应。
class _RawStub {
  _RawStub(this.server);

  final ServerSocket server;
  final Completer<String> raw = Completer<String>();

  static Future<_RawStub> start() async {
    final server = await ServerSocket.bind(InternetAddress.loopbackIPv4, 0);
    final stub = _RawStub(server);
    server.listen((socket) {
      final buf = <int>[];
      socket.listen(buf.addAll, onDone: () {});
      // 回环 + 极小载荷：给 400ms 收全，然后记字节、回响应、收连接。
      Timer(const Duration(milliseconds: 400), () {
        if (!stub.raw.isCompleted) {
          stub.raw.complete(utf8.decode(buf, allowMalformed: true));
        }
        const body = '{"ok":true}';
        socket.write('HTTP/1.1 200 OK\r\n'
            'Content-Type: application/json; charset=utf-8\r\n'
            'Content-Length: ${body.length}\r\n'
            'Connection: close\r\n'
            '\r\n'
            '$body');
        unawaited(socket.flush().whenComplete(socket.destroy));
      });
    });
    return stub;
  }
}

void main() {
  test('POST 请求体走 Content-Length，绝不发 Transfer-Encoding: chunked', () async {
    final stub = await _RawStub.start();
    addTearDown(() => stub.server.close());
    final dir = await _writeDiscovery(stub.server.port);
    addTearDown(() => dir.delete(recursive: true));

    final client = ApiClient(
      appDirectory: dir,
      environment: const {}, // 不读进程环境，测试可重复
      extraRoots: const [],
    );
    addTearDown(client.close);

    // 与 UI 真实登录请求同形：`{"force":true}` = 14 字节（0xE）
    const payload = {'force': true};
    final json = await client.postJson('/api/login', payload);
    expect(json['ok'], isTrue);

    final onWire = await stub.raw.future;
    final head = onWire.split('\r\n\r\n').first.toLowerCase();

    expect(head, startsWith('post /api/login http/1.1'));
    expect(
      head,
      contains('content-length: ${utf8.encode(jsonEncode(payload)).length}'),
      reason: '后端只按 Content-Length 读体；缺了它 body 会残留成"下一条请求行"',
    );
    expect(
      head,
      isNot(contains('transfer-encoding')),
      reason: 'chunked 会被后端忽略（Python http.server 不解析），连接协议错位',
    );
    // body 真在线上，且未使用块长度行（0xE = 14）
    expect(onWire, contains('{"force":true}'));
    expect(onWire, isNot(contains('\r\ne\r\n')));
  });

  test('对照：GET 不带 body，不该出现任何 Content-Length/Transfer-Encoding 帧', () async {
    final stub = await _RawStub.start();
    addTearDown(() => stub.server.close());
    final dir = await _writeDiscovery(stub.server.port);
    addTearDown(() => dir.delete(recursive: true));

    final client = ApiClient(
      appDirectory: dir,
      environment: const {},
      extraRoots: const [],
    );
    addTearDown(client.close);

    await client.getJson('/api/status', query: const {'deep': 'false'});
    final onWire = (await stub.raw.future).toLowerCase();

    expect(onWire, startsWith('get /api/status?deep=false http/1.1'));
    expect(onWire, isNot(contains('transfer-encoding')));
    expect(onWire, isNot(contains('content-length:')));
  });
}
