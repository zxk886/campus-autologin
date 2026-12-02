import 'dart:io';

import 'package:campus_net/core/services/backend_failure.dart';
import 'package:campus_net/core/services/credential_purge_service.dart';
import 'package:campus_net/data/services/real_credential_purge_service.dart';
import 'package:flutter_test/flutter_test.dart';

/// 凭据清除服务：**定位**与**调用形态**（argv / 环境 / 退出码）。
///
/// 这里刻意不真跑 purge：那条命令会删除**当前用户真实的**凭据库条目
/// （条目名是全局的，不随 `CAMPUS_AUTOLOGIN_ROOT` 变化）—— 自动化测试不该碰它。
/// 真实执行放在人工验收里做（备份 → 清除 → 复核 → 还原），见本轮报告 §9。
void main() {
  late Directory tmp;

  setUp(() async {
    tmp = await Directory.systemTemp.createTemp('ca_purge_');
  });

  tearDown(() async {
    if (tmp.existsSync()) await tmp.delete(recursive: true);
  });

  /// 造一个"像后端安装目录"的临时根（判据 = 含 `src/autologin.py`）。
  Future<Directory> makeFakeRoot(
      {bool withVenv = true, String? hint}) async {
    final root = Directory('${tmp.path}${Platform.pathSeparator}root');
    await Directory('${root.path}${Platform.pathSeparator}src')
        .create(recursive: true);
    await File('${root.path}${Platform.pathSeparator}src'
            '${Platform.pathSeparator}autologin.py')
        .writeAsString('pass');
    if (withVenv) {
      final scripts = Directory('${root.path}${Platform.pathSeparator}.venv'
          '${Platform.pathSeparator}Scripts');
      await scripts.create(recursive: true);
      await File('${scripts.path}${Platform.pathSeparator}python.exe')
          .writeAsString('');
    }
    if (hint != null) {
      final data = Directory('${root.path}${Platform.pathSeparator}data');
      await data.create(recursive: true);
      await File('${data.path}${Platform.pathSeparator}python_path.txt')
          .writeAsString(hint);
    }
    return root;
  }

  test('定位：用 <root>/.venv 的解释器，工作目录与环境都指到该根', () async {
    final root = await makeFakeRoot();
    PurgeInvocation? seen;
    final service = RealCredentialPurgeService(
      backendRoot: root,
      runner: (inv) async {
        seen = inv;
        return const CredentialPurgeRun(exitCode: 0, timedOut: false);
      },
    );

    await service.purge();

    final inv = seen!;
    expect(inv.workingDirectory, root.path);
    expect(inv.executable.toLowerCase(), endsWith('python.exe'));
    expect(inv.executable, contains('.venv'));
    expect(inv.environment, {'CAMPUS_AUTOLOGIN_ROOT': root.path});
  });

  test('argv 逐字固定，且**永远不含任何凭据**（§15 / §7）', () async {
    final root = await makeFakeRoot();
    PurgeInvocation? seen;
    final service = RealCredentialPurgeService(
      backendRoot: root,
      runner: (inv) async {
        seen = inv;
        return const CredentialPurgeRun(exitCode: 0, timedOut: false);
      },
    );

    await service.purge();

    final inv = seen!;
    expect(inv.arguments.first, '-E');
    expect(inv.arguments[1], endsWith('autologin.py'));
    expect(inv.arguments.sublist(2),
        ['--purge-credentials', '--yes', '--keep-events']);
    // 反向检查：一个像秘密的参数都不许有
    const secrets = [
      'AuditPassword-DO-NOT-USE', 'password', '--password', '--pwd',
      'token', 'captcha', 'secret',
    ];
    for (final arg in inv.arguments) {
      for (final s in secrets) {
        expect(arg.toLowerCase().contains(s.toLowerCase()), isFalse,
            reason: 'argv 里出现了 $s：$arg');
      }
    }
    // 环境里也只允许一个**非机密**变量
    expect(inv.environment.keys, ['CAMPUS_AUTOLOGIN_ROOT']);
  });

  test('keepEvents=false 时去掉 --keep-events（其余参数不变）', () async {
    final root = await makeFakeRoot();
    PurgeInvocation? seen;
    final service = RealCredentialPurgeService(
      backendRoot: root,
      runner: (inv) async {
        seen = inv;
        return const CredentialPurgeRun(exitCode: 0, timedOut: false);
      },
    );

    await service.purge(keepEvents: false);
    expect(seen!.arguments.sublist(2), ['--purge-credentials', '--yes']);
  });

  test('解释器回退：没有 .venv 时读 data/python_path.txt，并把 pythonw 归一化成 python',
      () async {
    final scripts = Directory('${tmp.path}${Platform.pathSeparator}py');
    await scripts.create(recursive: true);
    final consolePy = File('${scripts.path}${Platform.pathSeparator}python.exe');
    await consolePy.writeAsString('');
    final windowPy = File('${scripts.path}${Platform.pathSeparator}pythonw.exe');
    await windowPy.writeAsString('');

    final root = await makeFakeRoot(withVenv: false, hint: '"${windowPy.path}"');
    PurgeInvocation? seen;
    final service = RealCredentialPurgeService(
      backendRoot: root,
      runner: (inv) async {
        seen = inv;
        return const CredentialPurgeRun(exitCode: 0, timedOut: false);
      },
    );

    await service.purge();
    expect(seen!.executable, consolePy.path,
        reason: '本命令要退出码与 stdout，必须用控制台版解释器');
  });

  test('找不到后端根目录 → 抛 BackendFailure（backendUnavailable），绝不猜', () async {
    final empty = Directory('${tmp.path}${Platform.pathSeparator}empty');
    await empty.create(recursive: true);
    final service = RealCredentialPurgeService(
      backendRoot: empty,
      runner: (inv) async =>
          const CredentialPurgeRun(exitCode: 0, timedOut: false),
    );

    await expectLater(
      service.purge(),
      throwsA(isA<CredentialPurgeFailure>()
          .having((e) => e.kind, 'kind', BackendFailureKind.backendUnavailable)),
    );
  });

  test('退出码语义：0=ok / 3=有残留 / 4=未确认（未执行）', () async {
    Future<CredentialPurgeRun> runWith(int code) async {
      final root = await makeFakeRoot();
      final service = RealCredentialPurgeService(
        backendRoot: root,
        runner: (inv) async => CredentialPurgeRun(exitCode: code, timedOut: false),
      );
      return service.purge();
    }

    final ok = await runWith(CredentialPurgeExitCodes.ok);
    expect(ok.ok, isTrue);
    expect(ok.failedWithLeftover, isFalse);
    expect(ok.skipped, isFalse);

    final failed = await runWith(CredentialPurgeExitCodes.failed);
    expect(failed.ok, isFalse);
    expect(failed.failedWithLeftover, isTrue);

    final skipped = await runWith(CredentialPurgeExitCodes.skipped);
    expect(skipped.ok, isFalse);
    expect(skipped.skipped, isTrue);

    // 其它退出码既不 ok 也不 skipped（一律按失败处理）
    final other = await runWith(130);
    expect(other.ok, isFalse);
    expect(other.skipped, isFalse);
  });

  test('退出码常量与后端契约逐字一致（0 / 3 / 4）', () {
    expect(CredentialPurgeExitCodes.ok, 0);
    expect(CredentialPurgeExitCodes.failed, 3);
    expect(CredentialPurgeExitCodes.skipped, 4);
  });

  test('timeout 有上限（默认 60s，且可注入）', () {
    expect(RealCredentialPurgeService.defaultTimeout,
        const Duration(seconds: 60));
    final service = RealCredentialPurgeService(timeout: const Duration(seconds: 5));
    expect(service, isNotNull);
  });
}
