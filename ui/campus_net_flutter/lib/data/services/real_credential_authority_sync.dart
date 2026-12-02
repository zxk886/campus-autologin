/// `CredentialAuthoritySync` 的真实实现：跑后端**既有**命令
/// `--migrate-credential-authority`（非交互）。
///
/// ## 调用形态
///
/// ```
/// <解释器> -E <root>/src/autologin.py --migrate-credential-authority
/// ```
///
/// * **argv 里永远没有凭据** —— 这条命令本来就不接受口令参数；它自己读
///   Windows 凭据库（界面刚写进去的那一份）并把口令**用 DPAPI 加密**写进
///   `config.json`。明文只在后端进程内流转。
/// * 非交互：没有确认字面量、没有 stdin（与 `--purge-credentials` 不同）。
/// * 显式 `timeout`：超时就强杀，绝不无限等一个可能被配置写锁挡住的进程。
///
/// ## 定位方式
///
/// 与 `RealCredentialPurgeService` **同一套**判据（这层重复是刻意的：
/// 避免为了共用而改动那条已验收的清除链路；已登记为 TECH DEBT）：
///
/// 1. **后端根目录**：显式覆盖 → `CAMPUS_AUTOLOGIN_ROOT` → 应用目录及其上一级 →
///    当前工作目录及其上一级 → 可执行文件所在目录（`defaultBackendRootCandidates`）。
///    候选**必须**含 `<root>/src/autologin.py` 才算命中。
/// 2. **解释器**：`<root>/.venv/Scripts/python.exe` →
///    `<root>/data/python_path.txt`（`pythonw.exe` 归一化成控制台版）。
///    两者都没有就**如实报错**，绝不退回到"随便哪个 python"。
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import '../../core/services/credential_authority_sync.dart';
import '../api/api_endpoints.dart';

/// 一次调用的完整描述（可注入替身，便于测试 argv / 环境 / 超时）。
class CredentialSyncInvocation {
  const CredentialSyncInvocation({
    required this.executable,
    required this.arguments,
    required this.workingDirectory,
    required this.environment,
    required this.timeout,
  });

  final String executable;
  final List<String> arguments;
  final String workingDirectory;
  final Map<String, String> environment;
  final Duration timeout;
}

/// 进程执行结果（退出码级；stdout/stderr 只用于排查，不用于判定成败）。
class CredentialSyncProcessResult {
  const CredentialSyncProcessResult({
    required this.exitCode,
    required this.timedOut,
    this.stdout = '',
    this.stderr = '',
  });

  final int exitCode;

  /// 是否**超时后被强杀**。
  final bool timedOut;

  final String stdout;
  final String stderr;
}

/// 进程执行缝（测试注入替身用）。
typedef CredentialSyncProcessRunner = Future<CredentialSyncProcessResult> Function(
    CredentialSyncInvocation invocation);

class RealCredentialAuthoritySync implements CredentialAuthoritySync {
  RealCredentialAuthoritySync({
    Directory? backendRoot,
    Map<String, String>? environment,
    Directory? appDirectory,
    CredentialSyncProcessRunner? runner,
    Duration? timeout,
  })  : _backendRootOverride = backendRoot,
        _environment = environment,
        _appDirectory = appDirectory,
        _runner = runner,
        _timeout = timeout ?? defaultTimeout;

  /// 本命令很短（读凭据库 → DPAPI 加密 → 写一个 JSON + DB 镜像），
  /// 比 purge（60s）短得多；给 30s 是"配置写锁被占"的宽容量级。
  static const Duration defaultTimeout = Duration(seconds: 30);

  /// 入口相对根目录（与 purge 侧一致）。
  static const String entryRelPath = 'src/autologin.py';

  /// 界面调用的参数（**逐字固定**，与后端 CLI 一致）。
  static const List<String> cliArguments = <String>[
    '--migrate-credential-authority',
  ];

  static const String _rootEnvKey = 'CAMPUS_AUTOLOGIN_ROOT';

  final Directory? _backendRootOverride;
  final Map<String, String>? _environment;
  final Directory? _appDirectory;
  final CredentialSyncProcessRunner? _runner;
  final Duration _timeout;

  @override
  Future<String?> syncToAuthority() async {
    final root = _resolveRoot();
    if (root == null) {
      return '找不到后端安装目录（需要含 $entryRelPath 的目录）';
    }
    final executable = _resolveInterpreter(root);
    if (executable == null) {
      return '找不到后端解释器（先看 .venv/Scripts/python.exe，再看 data/python_path.txt）';
    }
    final sep = Platform.pathSeparator;
    final entry =
        '${root.path}$sep${entryRelPath.replaceAll('/', sep)}';

    final invocation = CredentialSyncInvocation(
      executable: executable,
      // `-E` = 忽略 PYTHON* 环境变量（与 purge 同形）；argv 里没有凭据。
      arguments: <String>['-E', entry, ...cliArguments],
      workingDirectory: root.path,
      // 只传**根目录**这一个非机密变量：让 CLI 操作的就是界面正在对话的那个后端。
      environment: <String, String>{_rootEnvKey: root.path},
      timeout: _timeout,
    );

    final runner = _runner ?? _runProcess;
    final CredentialSyncProcessResult result;
    try {
      result = await runner(invocation);
    } on ProcessException catch (e) {
      return '启动后端凭据写入命令失败：${e.message}';
    } catch (e) {
      // ⚠ 只带异常**类型**：message 里可能夹带路径以外的内容
      return '后端凭据写入异常：${e.runtimeType}';
    }

    if (result.timedOut) {
      return '后端凭据写入超时（${_timeout.inSeconds} 秒）';
    }
    switch (result.exitCode) {
      case CredentialSyncExitCodes.ok:
        return null; // 已写入 或 已是目标状态（幂等）
      case CredentialSyncExitCodes.noCredential:
        return '后端没读到可迁移的口令（凭据库条目为空或只有口令没有账号）';
      case CredentialSyncExitCodes.failed:
        return '后端写入 config.json 失败（配置写锁被占用或写盘失败）';
      default:
        return '后端凭据写入返回了未知退出码 ${result.exitCode}';
    }
  }

  // ------------------------------------------------------------------ 定位

  Directory? _resolveRoot() {
    for (final candidate in _candidates()) {
      if (candidate.path.isEmpty) continue;
      if (_looksLikeBackendRoot(candidate)) return candidate;
    }
    return null;
  }

  Iterable<Directory> _candidates() sync* {
    final override = _backendRootOverride;
    if (override != null) yield override;
    final env = _environment ?? Platform.environment;
    final fromEnv = (env[_rootEnvKey] ?? '').trim();
    if (fromEnv.isNotEmpty) yield Directory(fromEnv);
    final app = _appDirectory;
    if (app != null) {
      yield app;
      yield app.parent;
    }
    final cwd = Directory.current;
    yield cwd;
    yield cwd.parent;
    // exe 所在目录及其上一级 —— 与地址发现**同源**。
    for (final dir in defaultBackendRootCandidates()) {
      yield dir;
    }
  }

  bool _looksLikeBackendRoot(Directory dir) {
    final sep = Platform.pathSeparator;
    final entry = '$sep${entryRelPath.replaceAll('/', sep)}';
    return File('${dir.path}$entry').existsSync();
  }

  /// 解释器：`.venv` → `data/python_path.txt`；都没有 → `null`（调用方如实报错）。
  String? _resolveInterpreter(Directory root) {
    final sep = Platform.pathSeparator;
    final venv = File('${root.path}$sep.venv${sep}Scripts${sep}python.exe');
    if (venv.existsSync()) return venv.path;

    final hint = _readPythonHint(root);
    if (hint != null && hint.isNotEmpty) {
      return _normaliseConsolePython(hint);
    }
    return null;
  }

  /// 读 `data/python_path.txt` 的**第一条非空行**（安装脚本写入；可能带引号）。
  String? _readPythonHint(Directory root) {
    final sep = Platform.pathSeparator;
    final file = File('${root.path}${sep}data${sep}python_path.txt');
    try {
      if (!file.existsSync()) return null;
      for (final line in file.readAsLinesSync()) {
        final s = line.trim().replaceAll('"', '');
        if (s.isNotEmpty) return s;
      }
    } on FileSystemException {
      return null; // 坏编码 / 无权限都只意味着"没有提示"
    }
    return null;
  }

  /// `python_path.txt` 里可能是 `pythonw.exe`（无窗口版）—— 本命令要读退出码，
  /// 归一化成控制台版（同 `resolve_python.bat`）。
  String _normaliseConsolePython(String path) {
    final lower = path.toLowerCase();
    if (lower.endsWith('pythonw.exe')) {
      final console =
          '${path.substring(0, path.length - 'pythonw.exe'.length)}python.exe';
      if (File(console).existsSync()) return console;
    }
    return path;
  }

  // -------------------------------------------------------------- 真实执行

  Future<CredentialSyncProcessResult> _runProcess(
      CredentialSyncInvocation inv) async {
    final Process process;
    // 不走 shell：argv 原样传给进程，没有引号/转义问题，也不给注入留位置。
    process = await Process.start(
      inv.executable,
      inv.arguments,
      workingDirectory: inv.workingDirectory,
      environment: inv.environment,
      runInShell: false,
    );

    // 必须**排空**两个管道：写满会导致子进程卡死在写 stdout 上。
    final stdoutFuture = process.stdout.transform(utf8.decoder).join();
    final stderrFuture = process.stderr.transform(utf8.decoder).join();

    var timedOut = false;
    var exitCode = -1;
    try {
      exitCode = await process.exitCode.timeout(inv.timeout);
    } on TimeoutException {
      timedOut = true;
      process.kill(); // 显式超时 → 强杀，绝不无限等
    }

    final out = await stdoutFuture;
    final err = await stderrFuture;
    return CredentialSyncProcessResult(
      exitCode: exitCode,
      timedOut: timedOut,
      stdout: out,
      stderr: err,
    );
  }
}