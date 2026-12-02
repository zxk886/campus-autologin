/// Campus Link · 后端发现加固的**纯 Dart 自检**（无需 flutter_test / 校园网）。
///
/// 为什么不是 `test/*.dart`：本仓只依赖 `flutter_test`，沙箱里 `dart test`
/// 拉不起 `package:test`；而本文件用 `dart run` 就能执行，正好也当成**编译校验**。
///
/// 覆盖任务书里 UI 侧的验收点：
/// - D1..D8 细分码可判定（不再一律"找不到后端地址"）；
/// - DISCOVERED ≠ CONNECTED：`data/api.json` 存在也要 `GET /api/` 握手才算连上；
/// - D5 陈旧发现文件（mtime 早于本次会话）与 D6（端口不通）能分开；
/// - 一个候选的 api.json 坏了不阻断后面的候选；
/// - UI **只读** api.json，失败不删后端的东西。
///
/// 用法：`dart run tool/discovery_selftest.dart`（退出码 0=全过）
library;

import 'dart:convert';
import 'dart:io';

import 'package:campus_net/data/api/api_client.dart';
import 'package:campus_net/data/api/api_discovery_diagnosis.dart';
import 'package:campus_net/data/api/api_endpoints.dart';
import 'package:campus_net/data/api/api_errors.dart';

int _pass = 0;
int _fail = 0;
final List<String> _fails = <String>[];

void check(String name, bool ok, [String note = '']) {
  if (ok) {
    _pass++;
    stdout.writeln('  [OK]   $name${note.isEmpty ? '' : '   $note'}');
  } else {
    _fail++;
    _fails.add(name);
    stdout.writeln('  [FAIL] $name   $note');
  }
}

Directory _tmp(String tag) =>
    Directory.systemTemp.createTempSync('ca_disc_selftest_$tag');

File _writeAj(Directory root, Map<String, Object?> body, {String? raw}) {
  final data = Directory('${root.path}${Platform.pathSeparator}data')
    ..createSync(recursive: true);
  final f = File('${data.path}${Platform.pathSeparator}api.json');
  f.writeAsStringSync(raw ?? jsonEncode(body));
  return f;
}

Map<String, Object?> _ajBody(int port, {int pid = 4242, String address = '127.0.0.1', String prefix = '/api/'}) =>
    <String, Object?>{'pid': pid, 'port': port, 'started_at': 1, 'address': address, 'prefix': prefix, 'auto_picked': true};

/// 起一个最小后端桩；返回 (server, 收到的路径列表)。
Future<(HttpServer, List<String>)> _stub(
    Map<String, Object?> Function(String path) body) async {
  final paths = <String>[];
  final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
  server.listen((req) {
    paths.add('${req.method} ${req.uri.path}');
    req.response
      ..statusCode = 200
      ..headers.contentType = ContentType('application', 'json', charset: 'utf-8')
      ..write(jsonEncode(body(req.uri.path)));
    req.response.close();
  });
  return (server, paths);
}

/// 取一个确实是空的本机端口：bind 再 close。
///
/// ⚠ 不能用 1/7 这类特权端口：Windows 对它们的拒连可能表现为**超时**
/// 而不是 ECONNREFUSED，会把 D6/D5 的判定测成 ApiTimeoutError（实测踩到）。
Future<int> _freePort() async {
  final s = await ServerSocket.bind(InternetAddress.loopbackIPv4, 0);
  final p = s.port;
  await s.close();
  return p;
}

/// 从任意 [ApiException] 取细分码（超时与拒连都要能取 —— 实测二者都会出现）。
DiscoveryStage? _stageOf(Object? e) {
  if (e is ApiDiscoveryError) return e.stage;
  if (e is ApiConnectionError) return e.stage;
  if (e is ApiTimeoutError) return e.stage;
  return null;
}

String _msgOf(Object? e) => e is ApiException ? e.userMessage : '';

Future<void> main() async {
  stdout.writeln('== 1. 细分码词表 ==');
  check('D1..D8 八个码齐全', DiscoveryStage.values.length == 8);
  check(
      'code/symbol 唯一且形如 D1..D8',
      DiscoveryStage.values.map((s) => s.code).toSet().length == 8 &&
          DiscoveryStage.values.map((s) => s.symbol).toSet().length == 8 &&
          DiscoveryStage.values.every((s) => RegExp(r'^D[1-8]$').hasMatch(s.code)));
  check('apiReady 是唯一的 isReady', DiscoveryStage.values.where((s) => s.isReady).length == 1);
  check('标签订单 D7', DiscoveryStage.backendStarting.tag == '[D7 BACKEND_STARTING]');

  stdout.writeln('== 2. D1 / D2 / D7 的区分 ==');
  {
    final empty = _tmp('none');
    addTeardown(() => empty.deleteSync(recursive: true));
    Object? err;
    try {
      await const ApiEndpointLocator().locate(environment: const {}, extraRoots: <Directory>[]);
    } catch (e) {
      err = e;
    }
    check('候选全空 → D1 ROOT_NOT_FOUND',
        err is ApiDiscoveryError && err.stage == DiscoveryStage.rootNotFound,
        'stage=${err is ApiDiscoveryError ? err.stage : err}');
  }
  {
    final root = _tmp('plain');
    addTeardown(() => root.deleteSync(recursive: true));
    Object? err;
    try {
      await const ApiEndpointLocator().locate(environment: const {}, extraRoots: <Directory>[root]);
    } catch (e) {
      err = e;
    }
    check('普通空目录 → D2 API_JSON_NOT_FOUND',
        err is ApiDiscoveryError && err.stage == DiscoveryStage.discoveryFileMissing,
        'stage=${err is ApiDiscoveryError ? err.stage : err}');
    check('D2 异常带候选清单（可回溯试过哪些路径）',
        err is ApiDiscoveryError && err.candidates.length == 1 && !err.candidates.first.exists);
    check('D2 文案带细分标签',
        err is ApiDiscoveryError && err.userMessage.startsWith('[D2 API_JSON_NOT_FOUND]'));
  }
  {
    final root = _tmp('install');
    addTeardown(() => root.deleteSync(recursive: true));
    Directory('${root.path}${Platform.pathSeparator}src').createSync(recursive: true);
    File('${root.path}${Platform.pathSeparator}src${Platform.pathSeparator}autologin.py').writeAsStringSync('# 占位');
    Object? err;
    try {
      await const ApiEndpointLocator().locate(environment: const {}, extraRoots: <Directory>[root]);
    } catch (e) {
      err = e;
    }
    check('像后端安装目录但没 api.json → D7 BACKEND_STARTING（不是 D2）',
        err is ApiDiscoveryError && err.stage == DiscoveryStage.backendStarting,
        'stage=${err is ApiDiscoveryError ? err.stage : err}');
  }

  stdout.writeln('== 3. D4 文件不合法 / 坏候选不阻断后面的好候选 ==');
  {
    final root = _tmp('bad');
    addTeardown(() => root.deleteSync(recursive: true));
    _writeAj(root, const <String, Object?>{}, raw: '{"pid": 1, "port"');
    Object? err;
    try {
      await const ApiEndpointLocator().locate(environment: const {}, extraRoots: <Directory>[root]);
    } catch (e) {
      err = e;
    }
    check('半截 JSON → D4 API_JSON_INVALID',
        err is ApiDiscoveryError && err.stage == DiscoveryStage.discoveryFileInvalid,
        'stage=${err is ApiDiscoveryError ? err.stage : err}');
  }
  {
    final root = _tmp('loop');
    addTeardown(() => root.deleteSync(recursive: true));
    _writeAj(root, _ajBody(12345, address: '0.0.0.0'));
    Object? err;
    try {
      await const ApiEndpointLocator().locate(environment: const {}, extraRoots: <Directory>[root]);
    } catch (e) {
      err = e;
    }
    check('address 非回环 → D4', err is ApiDiscoveryError && err.stage == DiscoveryStage.discoveryFileInvalid);
  }
  {
    final badRoot = _tmp('bad2');
    final goodRoot = _tmp('good2');
    addTeardown(() => badRoot.deleteSync(recursive: true));
    addTeardown(() => goodRoot.deleteSync(recursive: true));
    _writeAj(badRoot, const <String, Object?>{}, raw: 'not json at all');
    final (server, _) = await _stub((p) => <String, Object?>{'ok': true});
    addTeardown(() => server.close(force: true));
    _writeAj(goodRoot, _ajBody(server.port));
    ApiEndpoint? ep;
    Object? err;
    try {
      ep = await const ApiEndpointLocator()
          .locate(environment: const {}, extraRoots: <Directory>[badRoot, goodRoot]);
    } catch (e) {
      err = e;
    }
    check('第一个候选 api.json 损坏、第二个可用 → 仍能发现（原实现会直接抛）',
        ep != null && ep.port == server.port, 'err=$err');
  }

  stdout.writeln('== 4. UI 只读：发现失败不删后端文件 ==');
  {
    final root = _tmp('ro');
    addTeardown(() => root.deleteSync(recursive: true));
    _writeAj(root, const <String, Object?>{}, raw: '{"port": ');
    final f = File('${root.path}${Platform.pathSeparator}data${Platform.pathSeparator}api.json');
    try {
      await const ApiEndpointLocator().locate(environment: const {}, extraRoots: <Directory>[root]);
    } catch (_) {}
    check('API_JSON_INVALID 之后文件仍在（UI 只读、不删除）', f.existsSync());
  }

  stdout.writeln('== 5. DISCOVERED ≠ CONNECTED（握手） ==');
  {
    final root = _tmp('hs');
    addTeardown(() => root.deleteSync(recursive: true));
    final (server, paths) = await _stub((p) => p == '/api/'
        ? <String, Object?>{'ok': true, 'name': 'campus-autologin-local-api', 'prefix': '/api/'}
        : <String, Object?>{'ok': true, 'network': <String, Object?>{}});
    addTeardown(() => server.close(force: true));
    _writeAj(root, _ajBody(server.port));
    final client = ApiClient(environment: const {}, extraRoots: <Directory>[root]);
    addTeardown(client.close);
    check('握手前 isConnected = false', client.isConnected == false);
    final ep = await client.ensureConnected();
    check('握手通过 → isConnected = true', client.isConnected == true && ep.port == server.port);
    await client.getJson('/api/status');
    check('握手只做一次（后续请求不重复握手）',
        paths.where((p) => p == 'GET /api/').length == 1, 'paths=$paths');
    check('握手在状态请求之前发生', paths.isNotEmpty && paths.first == 'GET /api/');
  }
  {
    final root = _tmp('hsbad');
    addTeardown(() => root.deleteSync(recursive: true));
    final (server, _) = await _stub((p) => <String, Object?>{'ok': true, 'name': 'not-this-backend', 'prefix': '/api/'});
    addTeardown(() => server.close(force: true));
    _writeAj(root, _ajBody(server.port));
    final client = ApiClient(environment: const {}, extraRoots: <Directory>[root]);
    addTeardown(client.close);
    Object? err;
    try {
      await client.ensureConnected();
    } catch (e) {
      err = e;
    }
    check('握手 name 不符 → D4（不是含糊的"找不到后端"）',
        err is ApiDiscoveryError && err.stage == DiscoveryStage.discoveryFileInvalid,
        'err=${err.runtimeType}:${err is ApiDiscoveryError ? err.stage : ''}');
    check('握手失败 → isConnected 仍为 false', client.isConnected == false);
  }

  stdout.writeln('== 6. D5 陈旧发现文件 vs D6 端口不通 ==');
  {
    final root = _tmp('stale');
    addTeardown(() => root.deleteSync(recursive: true));
    final deadPort = await _freePort();
    final f = _writeAj(root, _ajBody(deadPort));
    // mtime 早于本客户端实例的创建时刻
    f.setLastModifiedSync(DateTime.now().subtract(const Duration(days: 1)));
    final client = ApiClient(environment: const {}, extraRoots: <Directory>[root]);
    addTeardown(client.close);
    Object? err;
    try {
      await client.ensureConnected(timeout: const Duration(seconds: 2));
    } catch (e) {
      err = e;
    }
    check('陈旧 api.json + 端口不通 → D5 STALE_DISCOVERY',
        _stageOf(err) == DiscoveryStage.staleDiscovery,
        'err=${err.runtimeType} stage=${_stageOf(err)}');
    check('D5 文案带细分标签', _msgOf(err).startsWith('[D5 STALE_DISCOVERY]'), _msgOf(err));
  }
  {
    final root = _tmp('fresh');
    addTeardown(() => root.deleteSync(recursive: true));
    final deadPort = await _freePort();
    final client = ApiClient(environment: const {}, extraRoots: <Directory>[root]);
    addTeardown(client.close);
    _writeAj(root, _ajBody(deadPort)); // 写在客户端创建之后 ⇒ 不是陈旧文件
    Object? err;
    try {
      await client.ensureConnected(timeout: const Duration(seconds: 2));
    } catch (e) {
      err = e;
    }
    check('刚写的 api.json + 端口不通 → D6 ENDPOINT_UNREACHABLE',
        _stageOf(err) == DiscoveryStage.endpointUnreachable,
        'err=${err.runtimeType} stage=${_stageOf(err)}');
  }

  stdout.writeln('== 7. 并发读×写：读侧重试必须吸收掉共享冲突 ==');
  {
    final root = _tmp('race');
    addTeardown(() => root.deleteSync(recursive: true));
    final data = Directory('${root.path}${Platform.pathSeparator}data')
      ..createSync(recursive: true);
    final aj = File('${data.path}${Platform.pathSeparator}api.json');
    aj.writeAsStringSync(jsonEncode(_ajBody(44444)));

    // 阶段 A：**现实量级**（1 个读者，读者读一次就丢句柄）——读写都必须 0 失败。
    final a = await _racePhase(aj, asyncReaders: 1, rawReader: false, writes: 300);
    check('现实量级并发（1 读者 / 300 轮替换）：读 0 失败 且 写 0 失败',
        a.readFailures == 0 && a.writeFailures == 0,
        'reads=${a.reads} readFail=${a.readFailures} '
        'writeRetries=${a.writeRetries} writeFail=${a.writeFailures}');

    // 阶段 B：**对抗性压力**（3 读者约 10 万次读）—— 只对"读"下断言。
    // 说明：这个强度远超任何真实界面（真界面每次发现才读一次）；
    //       写侧在这种极端压力下仍可能耗尽有界预算，故**只报不判定**，
    //       写侧的权威验证在 Python 侧 T2（真实 write_json_atomic × 敌意读者）。
    final b = await _racePhase(aj, asyncReaders: 3, rawReader: true, writes: 400);
    check('对抗性压力（3 读者 / 400 轮替换）：读侧生产代码 0 失败',
        b.readFailures == 0,
        'reads=${b.reads} readFail=${b.readFailures} '
        '${b.errors.isEmpty ? '' : b.errors}');
    check('该压力场景确实制造出共享冲突（不是空转）', b.writeRetries > 0,
        'writeRetries=${b.writeRetries} / 400 轮；'
        '写侧同预算下 writeFail=${b.writeFailures}（信息性，不作判定）');
  }

  stdout.writeln('\n===== DISCOVERY SELFTEST =====');
  stdout.writeln('  pass=$_pass fail=$_fail');
  for (final f in _fails) {
    stdout.writeln('  FAILED: $f');
  }
  for (final fn in _cleanup) {
    try {
      fn();
    } catch (_) {}
  }
  exit(_fail == 0 ? 0 : 1);
}

/// 收尾清理（自检脚本必须不留垃圾）。
final List<void Function()> _cleanup = <void Function()>[];
void addTeardown(void Function() fn) => _cleanup.add(fn);

/// 一次"并发读写"压测的统计。
class RaceStats {
  RaceStats(this.reads, this.readFailures, this.rawFailures, this.writeRetries,
      this.writeFailures, this.errors);

  final int reads;
  final int readFailures;
  final int rawFailures;
  final int writeRetries;
  final int writeFailures;
  final List<String> errors;
}

/// 压测：`asyncReaders` 个读者走**生产读路径**（[ApiEndpointLocator.parseDiscoveryFileAsync]），
/// 可选一个裸读者作对照；写者用 `<tmp> + rename` 复刻后端的发布方式，
/// 重试预算与后端一致（3 层外层 × 8 次内层 + 0.15/0.30 s 退避）。
Future<RaceStats> _racePhase(
  File aj, {
  required int asyncReaders,
  required bool rawReader,
  required int writes,
}) async {
  var stop = false;
  var reads = 0;
  var readFailures = 0;
  var rawFailures = 0;
  var writeRetries = 0;
  var writeFailures = 0;
  final errors = <String>[];
  final fs = <Future<void>>[];

  for (var i = 0; i < asyncReaders; i++) {
    fs.add(() async {
      var guard = 0;
      while (!stop && guard++ < 400000) {
        reads++;
        try {
          await ApiEndpointLocator.parseDiscoveryFileAsync(aj);
        } on ApiDiscoveryError catch (e) {
          readFailures++;
          if (errors.length < 5) errors.add('${e.stage}: ${e.message}');
        }
        await Future<void>.delayed(Duration.zero);
      }
    }());
  }
  if (rawReader) {
    fs.add(() async {
      var guard = 0;
      while (!stop && guard++ < 400000) {
        try {
          jsonDecode(aj.readAsStringSync());
        } on FileSystemException {
          rawFailures++;
        } on FormatException {
          rawFailures++;
        }
        await Future<void>.delayed(Duration.zero);
      }
    }());
  }

  for (var i = 0; i < writes; i++) {
    final tmp = File('${aj.path}.$i.tmp');
    tmp.writeAsStringSync(
        jsonEncode(_ajBody(44444 + (i % 2), pid: 1000 + (i % 2))));
    var done = false;
    for (var outer = 0; outer < 3 && !done; outer++) {
      if (outer > 0) {
        await Future<void>.delayed(Duration(milliseconds: 150 * outer));
      }
      for (var t = 0; t < 8 && !done; t++) {
        try {
          tmp.renameSync(aj.path);
          done = true;
        } on FileSystemException {
          writeRetries++;
          await Future<void>.delayed(const Duration(milliseconds: 5));
        }
      }
    }
    if (!done) writeFailures++;
    await Future<void>.delayed(Duration.zero);
  }

  stop = true;
  await Future.wait(fs);
  return RaceStats(
      reads, readFailures, rawFailures, writeRetries, writeFailures, errors);
}
