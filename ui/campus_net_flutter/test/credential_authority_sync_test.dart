import 'dart:io';

import 'package:campus_net/data/services/real_credential_authority_sync.dart';
import 'package:flutter_test/flutter_test.dart';

/// GAP-1：把界面刚输入的口令刷进后端**权威位置**（`config.json` 的 DPAPI 密文）。
///
/// 这里刻意**不真跑**后端 CLI：只钉**定位**与**调用形态**
/// （argv / 工作目录 / 环境 / 超时 / 退出码 → 用户可见原因）。
/// 真机闭环（改密码 → 下一次认证用新口令）在人工验收里做。
void main() {
  late Directory tmp;

  setUp(() async {
    tmp = await Directory.systemTemp.createTemp('ca_sync_');
  });

  tearDown(() async {
    if (tmp.existsSync()) await tmp.delete(recursive: true);
  });

  /// 造一个"像后端安装目录"的临时根（判据 = 含 `src/autologin.py`）。
  Future<Directory> makeFakeRoot({bool withVenv = true, String? hint}) async {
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
    CredentialSyncInvocation? seen;
    final service = RealCredentialAuthoritySync(
      backendRoot: root,
      runner: (inv) async {
        seen = inv;
        return const CredentialSyncProcessResult(exitCode: 0, timedOut: false);
      },
    );

    final error = await service.syncToAuthority();

    expect(error, isNull); // 退出码 0 → 成功
    final inv = seen!;
    expect(inv.workingDirectory, root.path);
    expect(inv.executable.toLowerCase(), endsWith('python.exe'));
    expect(inv.executable, contains('.venv'));
    expect(inv.environment, {'CAMPUS_AUTOLOGIN_ROOT': root.path});
  });

  test('argv 逐字固定，且**永远不含任何凭据**（口令不经命令行）', () async {
    final root = await makeFakeRoot();
    CredentialSyncInvocation? seen;
    final service = RealCredentialAuthoritySync(
      backendRoot: root,
      runner: (inv) async {
        seen = inv;
        return const CredentialSyncProcessResult(exitCode: 0, timedOut: false);
      },
    );

    await service.syncToAuthority();

    final args = seen!.arguments;
    // `-E` + <root>/src/autologin.py + 唯一子命令 —— 逐字固定，多一个都不行。
    expect(args.first, '-E');
    expect(args[1], endsWith('autologin.py'));
    expect(args.sublist(2), RealCredentialAuthoritySync.cliArguments);
    expect(RealCredentialAuthoritySync.cliArguments,
        ['--migrate-credential-authority']);
    // 结构上就不可能有口令：argv 长度固定为 3。
    expect(args.length, 3);
  });

  test('超时显式设置（默认 30s），不会无限等一个可能被锁住的进程', () async {
    final root = await makeFakeRoot();
    CredentialSyncInvocation? seen;
    final service = RealCredentialAuthoritySync(
      backendRoot: root,
      runner: (inv) async {
        seen = inv;
        return const CredentialSyncProcessResult(exitCode: 0, timedOut: false);
      },
    );

    await service.syncToAuthority();

    expect(seen!.timeout, RealCredentialAuthoritySync.defaultTimeout);
    expect(seen!.timeout.inSeconds, greaterThan(0));
  });

  test('退出码 → 用户可见原因：0 成功 / 1 无凭据可迁 / 3 写盘失败 / 未知码', () async {
    final root = await makeFakeRoot();
    Future<String?> run(int code) => RealCredentialAuthoritySync(
          backendRoot: root,
          runner: (inv) async =>
              CredentialSyncProcessResult(exitCode: code, timedOut: false),
        ).syncToAuthority();

    expect(await run(0), isNull);
    expect(await run(1), contains('没读到可迁移的口令'));
    expect(await run(3), contains('写入 config.json 失败'));
    expect(await run(99), contains('未知退出码 99'));
  });

  test('超时**不算成功**：必须返回原因（否则用户会以为密码已生效）', () async {
    final root = await makeFakeRoot();
    final service = RealCredentialAuthoritySync(
      backendRoot: root,
      runner: (inv) async =>
          const CredentialSyncProcessResult(exitCode: -1, timedOut: true),
    );

    final error = await service.syncToAuthority();

    expect(error, isNotNull);
    expect(error, contains('超时'));
  });

  test('找不到后端根 → 如实报错，且**不启动任何进程**', () async {
    var started = 0;
    final service = RealCredentialAuthoritySync(
      // 一个既不含 src/autologin.py、也不是任何候选根的目录
      backendRoot: Directory('${tmp.path}${Platform.pathSeparator}empty'),
      environment: const <String, String>{},
      appDirectory: Directory('${tmp.path}${Platform.pathSeparator}empty'),
      runner: (inv) async {
        started++;
        return const CredentialSyncProcessResult(exitCode: 0, timedOut: false);
      },
    );

    final error = await service.syncToAuthority();

    expect(error, isNotNull);
    expect(error, contains('找不到后端安装目录'));
    expect(started, 0);
  });

  test('python_path.txt 的 pythonw.exe 归一化成控制台版；无 .venv 时也能定位', () async {
    final root = await makeFakeRoot(withVenv: false);
    final sep = Platform.pathSeparator;
    // ⚠ pythonw 必须放在 **.venv 之外**：.venv 里的 python.exe 有最高优先级，
    //   放在那里就永远走不到"python_path.txt 归一化"这条分支（测试会假绿）。
    final tools = Directory('${tmp.path}${sep}pytools');
    await tools.create(recursive: true);
    final pyw = '${tools.path}${sep}pythonw.exe';
    await File(pyw).writeAsString('');
    // 让"归一化目标"真实存在，才能证明归一化真的发生了
    await File('${tools.path}${sep}python.exe').writeAsString('');
    final data = Directory('${root.path}${sep}data');
    await data.create(recursive: true);
    await File('${data.path}${sep}python_path.txt').writeAsString(pyw);

    CredentialSyncInvocation? seen;
    final service = RealCredentialAuthoritySync(
      backendRoot: root,
      runner: (inv) async {
        seen = inv;
        return const CredentialSyncProcessResult(exitCode: 0, timedOut: false);
      },
    );

    await service.syncToAuthority();

    expect(seen!.executable, '${tools.path}${sep}python.exe',
        reason: 'pythonw.exe 必须归一化成同目录的控制台版 python.exe');
    expect(seen!.executable.toLowerCase(), isNot(contains('pythonw.exe')));
  });

  test('既无 .venv 也无 python_path.txt → 如实报错（绝不退回到"随便哪个 python"）', () async {
    final root = await makeFakeRoot(withVenv: false);
    var started = 0;
    final service = RealCredentialAuthoritySync(
      backendRoot: root,
      runner: (inv) async {
        started++;
        return const CredentialSyncProcessResult(exitCode: 0, timedOut: false);
      },
    );

    final error = await service.syncToAuthority();

    expect(error, contains('找不到后端解释器'));
    expect(started, 0);
  });
}