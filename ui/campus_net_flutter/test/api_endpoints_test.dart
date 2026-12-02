import 'dart:convert';
import 'dart:io';

import 'package:campus_net/data/api/api_endpoints.dart';
import 'package:campus_net/data/api/api_errors.dart';
import 'package:flutter_test/flutter_test.dart';

/// 发布形态的地址发现（2026-10-05 发布审计发现并修复的关键路径）。
///
/// 历史缺陷：生产 `ApiClient()` 是**无参**构造，`appDirectory`/`extraRoots` 恒为
/// null → "同目录/上一级兜底"从未生效，交付出去的 exe 只能靠环境变量找后端。
/// 现在生产改传 `extraRoots: defaultBackendRootCandidates()`（exe 目录 + 上一级），
/// 本文件把这条"绿色目录部署"的发现路径钉住，防止再退化回"只能靠环境变量"。
void main() {
  test('defaultBackendRootCandidates = [exe 目录, 上一级]，都是绝对目录', () {
    final exe = File(Platform.resolvedExecutable).parent;
    final roots = defaultBackendRootCandidates();
    expect(roots.length, 2);
    expect(roots[0].path, exe.path);
    expect(roots[1].path, exe.parent.path);
    expect(roots.every((d) => d.path.isNotEmpty && d.path != '.'), isTrue);
  });

  test('仅靠 extraRoots 就能发现 data/api.json（绿色目录部署的核心）', () async {
    final tmp = await Directory.systemTemp.createTemp('ca_endpoint_');
    final data = Directory('${tmp.path}${Platform.pathSeparator}data')
      ..createSync(recursive: true);
    File('${data.path}${Platform.pathSeparator}api.json').writeAsStringSync(
      jsonEncode({
        'pid': 1,
        'port': 9999,
        'started_at': 0,
        'address': '127.0.0.1',
        'prefix': '/api/',
        'auto_picked': true,
      }),
    );

    final ep = await const ApiEndpointLocator().locate(
      environment: const {},
      extraRoots: [tmp],
    );
    expect(ep.port, 9999);
    expect(ep.address, '127.0.0.1');
    expect(ep.baseUrl, contains(':9999'));

    await tmp.delete(recursive: true);
  });

  test('extraRoots 为空且无环境变量 → 抛 ApiDiscoveryError（不假装有后端）', () async {
    await expectLater(
      const ApiEndpointLocator().locate(environment: const {}, extraRoots: const []),
      throwsA(isA<ApiDiscoveryError>()),
    );
  });
}
