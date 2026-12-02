/// Campus Link · 后端发现探针（Discovery Probe）
///
/// 用途：在**隔离复现**里用**真实**的生产发现代码（[ApiEndpointLocator] +
/// [ApiClient]）跑一次或多次"发现 → 握手"，把每一步的**可诊断事实**打成一行 JSON，
/// 交给编排器（`campus-autologin/tests/discovery/discovery_smoke.py`）汇总。
///
/// 为什么不用 `dart test`：本仓只有 `flutter_test`，`dart test` 跑不起来；
/// 而发现逻辑本身是纯 `dart:io`（不依赖 Flutter），所以用 `dart run` 直接驱动
/// 生产类，比"在测试里再写一份等价逻辑"更接近真值。
///
/// 用法：
///   `dart run tool/discovery_probe.dart <root> [--plan=0,15,30,60]`
///   `[--timeout-ms=10000] [--backend-alive=0|1] [--label=xxx]`
///
/// 输出：stdout 一行 `@@PROBE@@ {json}`（便于编排器从任何杂音里取出）。
/// 退出码：0 = 至少一次成功；1 = 全部失败；2 = 参数错误。
///
/// ⚠ 只读：本探针**绝不**写/删 `data/api.json`（契约：Backend owns api.json）。
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:campus_net/data/api/api_client.dart';
import 'package:campus_net/data/api/api_endpoints.dart';
import 'package:campus_net/data/api/api_errors.dart';

/// api.json 的**只读快照**（用于把失败细分到 D1..D4）。
Map<String, dynamic> snapshotDiscoveryFile(Directory root) {
  final sep = Platform.pathSeparator;
  final dataDir = Directory('${root.path}${sep}data');
  final file = File('${dataDir.path}${sep}api.json');
  final out = <String, dynamic>{
    'root': root.path,
    'root_exists': root.existsSync(),
    'data_dir_exists': dataDir.existsSync(),
    'api_json_path': file.path,
    'api_json_exists': file.existsSync(),
    'read_ok': false,
    'raw_len': 0,
    'raw_head': '',
    'parse_ok': false,
    'is_map': false,
    'mtime_ms': 0,
    'address': '',
    'port': 0,
    'prefix': '',
    'pid': null,
    'started_at': null,
    'parse_error': '',
  };
  if (out['api_json_exists'] != true) return out;
  try {
    out['mtime_ms'] = file.lastModifiedSync().millisecondsSinceEpoch;
    final bytes = file.readAsBytesSync();
    out['raw_len'] = bytes.length;
    final raw = utf8.decode(bytes, allowMalformed: true);
    out['raw_head'] = raw.length > 240 ? raw.substring(0, 240) : raw;
    out['read_ok'] = true;
    final Object? decoded = jsonDecode(raw);
    out['parse_ok'] = true;
    if (decoded is Map) {
      out['is_map'] = true;
      final j = decoded.cast<String, dynamic>();
      out['address'] = '${j['address'] ?? ''}';
      out['port'] = j['port'] is num
          ? (j['port'] as num).toInt()
          : (int.tryParse('${j['port']}') ?? 0);
      out['prefix'] = '${j['prefix'] ?? ''}';
      out['pid'] = j['pid'] is num
          ? (j['pid'] as num).toInt()
          : int.tryParse('${j['pid']}');
      out['started_at'] = j['started_at'] is num
          ? (j['started_at'] as num).toInt()
          : int.tryParse('${j['started_at']}');
    }
  } on FormatException catch (e) {
    out['parse_error'] = 'FormatException: ${e.message}';
  } on FileSystemException catch (e) {
    out['parse_error'] = 'FileSystemException: ${e.message}';
    out['read_ok'] = false;
  }
  return out;
}

/// 一次"发现 → 握手"。
///
/// 走的是**生产路径**：`ApiClient.getJson('/api/')` 会 `endpoint()`（= 真发现）
/// 再发真请求。失败按 `ApiException` 的分类落到 `error_kind`。
Future<Map<String, dynamic>> attempt(
  Directory root, {
  required Duration timeout,
  required bool backendAlive,
}) async {
  final snap = snapshotDiscoveryFile(root);
  final row = <String, dynamic>{
    'snapshot': snap,
    'backend_alive': backendAlive,
    'ok': false,
    'error_kind': null,
    'error_message': '',
    'http_status': null,
    'endpoint': null,
    'elapsed_ms': 0,
  };
  final client = ApiClient(
    extraRoots: <Directory>[root],
    environment: const <String, String>{},
  );
  final sw = Stopwatch()..start();
  try {
    final json = await client.getJson('/api/', timeout: timeout);
    sw.stop();
    row['ok'] = true;
    row['http_status'] = 200;
    row['server_name'] = '${json['name'] ?? ''}';
    row['server_prefix'] = '${json['prefix'] ?? ''}';
    final ep = client.endpointOrNull;
    row['endpoint'] = ep == null
        ? null
        : {
            'address': ep.address,
            'port': ep.port,
            'prefix': ep.prefix,
            'pid': ep.pid,
            'source': ep.source,
          };
    row['elapsed_ms'] = sw.elapsedMilliseconds;
    return row;
  } on ApiException catch (e) {
    sw.stop();
    row['error_kind'] = e.runtimeType.toString();
    row['error_message'] = e.message;
    row['http_status'] = e.statusCode;
    row['elapsed_ms'] = sw.elapsedMilliseconds;
    return row;
  } catch (e) {                                        // noqa: 兜底，绝不让探针崩
    sw.stop();
    row['error_kind'] = 'Unexpected:${e.runtimeType}';
    row['error_message'] = e.toString();
    row['elapsed_ms'] = sw.elapsedMilliseconds;
    return row;
  } finally {
    client.close();
  }
}

/// 把（快照 + 结果 + 进程状态）映射到任务书的 D1..D8 细分码。
///
/// D5（STALE_DISCOVERY）需要跨次比较（旧 pid/port/started_at），
/// 由编排器补；本函数只在"单次可判定"的范围内给码。
String classify(Map<String, dynamic> row) {
  final snap = row['snapshot'] as Map<String, dynamic>;
  final alive = row['backend_alive'] as bool;
  final ok = row['ok'] as bool;
  final kind = row['error_kind'] as String?;

  if (ok) return 'D8_API_READY';

  if (!(snap['root_exists'] as bool)) return 'D1_ROOT_NOT_FOUND';
  if (!(snap['api_json_exists'] as bool)) {
    // 后端进程在跑但发现文件还没落地 = 正在启动；否则就是"文件确实不在"
    return alive ? 'D7_BACKEND_STARTING' : 'D2_API_JSON_NOT_FOUND';
  }
  if (!(snap['read_ok'] as bool)) return 'D3_API_JSON_READ_FAILED';
  if (!(snap['parse_ok'] as bool) || !(snap['is_map'] as bool)) {
    return 'D4_API_JSON_INVALID';
  }
  // 文件本身结构完好 → 失败只能出在"发现校验"或"连接"上
  if (kind == 'ApiDiscoveryError') return 'D4_API_JSON_INVALID';
  if (kind == 'ApiTimeoutError') return 'D6_ENDPOINT_UNREACHABLE';
  if (kind == 'ApiDecodeError' || kind == 'ApiContractError') {
    return 'D4_API_JSON_INVALID';
  }
  return 'D6_ENDPOINT_UNREACHABLE';
}

Future<void> main(List<String> args) async {
  if (args.isEmpty) {
    stderr.writeln('usage: discovery_probe.dart <root> [--plan=0,15,30,60] '
        '[--timeout-ms=10000] [--backend-alive=0|1] [--label=x]');
    exit(2);
  }
  final root = Directory(args.first);
  var plan = <double>[0];
  var timeout = const Duration(seconds: 10);
  var backendAlive = false;
  var label = '';
  for (final a in args.skip(1)) {
    if (a.startsWith('--plan=')) {
      plan = a
          .substring('--plan='.length)
          .split(',')
          .map((s) => double.tryParse(s.trim()) ?? 0)
          .toList();
    } else if (a.startsWith('--timeout-ms=')) {
      timeout = Duration(
          milliseconds: int.tryParse(a.substring('--timeout-ms='.length)) ?? 10000);
    } else if (a.startsWith('--backend-alive=')) {
      backendAlive = a.substring('--backend-alive='.length) == '1';
    } else if (a.startsWith('--label=')) {
      label = a.substring('--label='.length);
    }
  }

  final t0 = DateTime.now().millisecondsSinceEpoch;
  final rows = <Map<String, dynamic>>[];
  var firstSuccess = -1;
  var waitedMs = 0;

  for (var i = 0; i < plan.length; i++) {
    if (i > 0 && plan[i] > 0) {
      final gap = (plan[i] * 1000).round() - waitedMs;
      if (gap > 0) {
        await Future<void>.delayed(Duration(milliseconds: gap));
        waitedMs += gap;
      }
    }
    final r = await attempt(root, timeout: timeout, backendAlive: backendAlive);
    r['index'] = i;
    r['t_wall_ms'] = DateTime.now().millisecondsSinceEpoch;
    r['t_ms_from_start'] = DateTime.now().millisecondsSinceEpoch - t0;
    r['planned_gap_s'] = plan[i];
    r['d_code'] = classify(r);
    rows.add(r);
    if (r['ok'] == true && firstSuccess < 0) {
      firstSuccess = i;
      // 生产 UI 是持续轮询的：一旦连上就停 —— 这里也停，便于量首连时延。
      break;
    }
    // 只在第一次失败后继续按 plan 重试；plan 里给了 0 表示"紧接着再试一次"
  }

  final out = <String, dynamic>{
    'label': label,
    'root': root.path,
    'started_ms': t0,
    'plan': plan,
    'attempts': rows,
    'first_success_index': firstSuccess,
    'first_success_t_ms': firstSuccess >= 0
        ? DateTime.now().millisecondsSinceEpoch - t0
        : null,
    'recovered': firstSuccess >= 0,
  };
  stdout.writeln('@@PROBE@@ ${jsonEncode(out)}');
  exit(firstSuccess >= 0 ? 0 : 1);
}
