/// `CredentialPurgeService` 的真实实现：**跑后端 CLI 的同一份 purge**。
///
/// ## 调用形态（与后端契约 `ui/contract.py` 的 `PURGE_CLI_*` 同源）
///
/// ```
/// <解释器> -E <root>/src/autologin.py --purge-credentials --yes --keep-events
/// ```
///
/// * `--yes` = "用户已在界面完成二次确认"（后端**默认**仍要求字面量 `PURGE`；
///   非交互未确认时直接 `RC_SKIPPED` 且一个文件都不动 —— 那是被测试钉住的默认行为）；
/// * `--keep-events`：连接历史与凭据无关，不清；
/// * **argv 里永远没有凭据**（这条命令本来也不接受凭据参数）；
/// * 显式 `timeout`：超时就**强杀**，绝不无限等一个可能被锁住的进程。
///
/// ## 定位方式（不硬编码开发机路径、不扫描全盘、不调用任意 python）
///
/// 1. **后端根目录**：显式覆盖 → `CAMPUS_AUTOLOGIN_ROOT` → 应用目录及其上一级 →
///    当前工作目录及其上一级 → 可执行文件所在目录。候选**必须**含
///    `<root>/src/autologin.py` 才算命中（安装布局的唯一硬判据）。
/// 2. **解释器**：`<root>/.venv/Scripts/python.exe` →
///    `<root>/data/python_path.txt`（安装时写入，可能是 `pythonw.exe` → 归一化成
///    控制台版）。两者都没有就**如实报错**，绝不退回到"随便哪个 python"。
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import '../../core/services/backend_failure.dart';
import '../../core/services/credential_purge_service.dart';
import '../api/api_endpoints.dart';

/// 一次调用的完整描述（可注入替身，便于测试 argv / 环境 / 超时）。
class PurgeInvocation {
  const PurgeInvocation({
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

/// 进程执行缝（测试注入替身用；真实实现见 [RealCredentialPurgeService]）。
typedef PurgeProcessRunner = Future<CredentialPurgeRun> Function(
    PurgeInvocation invocation);

/// 定位/启动失败（连调用都发不出去）。
class CredentialPurgeFailure implements BackendFailure {
  const CredentialPurgeFailure(this.userMessage);

  @override
  final String userMessage;

  @override
  BackendFailureKind get kind => BackendFailureKind.backendUnavailable;

  @override
  String toString() => 'CredentialPurgeFailure($userMessage)';
}

class RealCredentialPurgeService implements CredentialPurgeService {
  RealCredentialPurgeService({
    Directory? backendRoot,
    Map<String, String>? environment,
    Directory? appDirectory,
    PurgeProcessRunner? runner,
    Duration? timeout,
  })  : _backendRootOverride = backendRoot,
        _environment = environment,
        _appDirectory = appDirectory,
        _runner = runner,
        _timeout = timeout ?? defaultTimeout;

  /// 清除命令的默认超时。比 HTTP 请求长：它要删文件、删凭据库条目、清表，
  /// 还可能要等被锁住的 SQLite —— 但**必须有上限**。
  static const Duration defaultTimeout = Duration(seconds: 60);

  /// 入口相对根目录（与后端契约 `PURGE_CLI_ENTRY_RELPATH` 一致）。
  static const String entryRelPath = 'src/autologin.py';

  /// 界面调用的参数（与后端契约 `PURGE_CLI_ARGS` 一致）。
  static const List<String> cliArguments = <String>[
    '--purge-credentials',
    '--yes',
    '--keep-events',
  ];

  static const String _rootEnvKey = 'CAMPUS_AUTOLOGIN_ROOT';

  final Directory? _backendRootOverride;
  final Map<String, String>? _environment;
  final Directory? _appDirectory;
  final PurgeProcessRunner? _runner;
  final Duration _timeout;

  @override
  Future<CredentialPurgeRun> purge({bool keepEvents = true}) async {
    final root = _resolveRoot();
    final executable = _resolveInterpreter(root);
    final entry = '${root.path}${Platform.pathSeparator}'
        '${entryRelPath.replaceAll('/', Platform.pathSeparator)}';

    // `--keep-events` 由调用方决定；默认保留（历史不是凭据）。
    final args = <String>[
      '-E',
      entry,
      ...cliArguments.where((a) => keepEvents || a != '--keep-events'),
    ];

    final invocation = PurgeInvocation(
      executable: executable,
      arguments: args,
      workingDirectory: root.path,
      // 只传**根目录**这一个非机密变量：让 CLI 操作的就是界面正在对话的那个后端。
      // `-E` 只忽略 PYTHON* 变量，不影响它。
      environment: <String, String>{_rootEnvKey: root.path},
      timeout: _timeout,
    );
    final runner = _runner ?? _runProcess;
    return runner(invocation);
  }

  // ------------------------------------------------------------------ 定位

  Directory _resolveRoot() {
    final tried = <String>[];
    for (final candidate in _candidates()) {
      final path = candidate.path;
      if (path.isEmpty || tried.contains(path)) continue;
      tried.add(path);
      if (_looksLikeBackendRoot(Directory(path))) return Directory(path);
    }
    throw CredentialPurgeFailure(
      '找不到后端安装目录（需要含 $entryRelPath 的目录；'
      '尝试过：${tried.isEmpty ? '无候选' : tried.join('、')}）',
    );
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
    // exe 所在目录及其上一级 —— 与地址发现**同源**（defaultBackendRootCandidates），
    // 这样"UI 放在后端根的子目录里"（如 <root>\ui\campus_net.exe）也能命中。
    for (final dir in defaultBackendRootCandidates()) {
      yield dir;
    }
  }

  bool _looksLikeBackendRoot(Directory dir) {
    final sep = Platform.pathSeparator;
    final entry = '$sep${entryRelPath.replaceAll('/', sep)}';
    return File('${dir.path}$entry').existsSync();
  }

  /// 解释器：`.venv` → 安装时写下的 `python_path.txt`；都没有就**如实报错**。
  String _resolveInterpreter(Directory root) {
    final sep = Platform.pathSeparator;
    final venv = File(
        '${root.path}$sep.venv${sep}Scripts${sep}python.exe');
    if (venv.existsSync()) return venv.path;

    final hint = _readPythonHint(root);
    if (hint != null && hint.isNotEmpty) {
      return _normaliseConsolePython(hint);
    }
    throw CredentialPurgeFailure(
      '找不到后端解释器（先看 ${root.path}$sep.venv${sep}Scripts${sep}python.exe，'
      '再看 ${root.path}${sep}data${sep}python_path.txt）。'
      '请先运行一次安装脚本，或用 --set-password 走一遍初始化。',
    );
  }

  /// 读 `data/python_path.txt` 的**第一条非空行**（安装脚本写入；可能带引号）。
  String? _readPythonHint(Directory root) {
    final sep = Platform.pathSeparator;
    final file =
        File('${root.path}${sep}data${sep}python_path.txt');
    try {
      if (!file.existsSync()) return null;
      for (final line in file.readAsLinesSync()) {
        final s = line.trim().replaceAll('"', '');
        if (s.isNotEmpty) return s;
      }
    } on FileSystemException {
      return null; // 坏编码/无权限都只意味着"没有提示"，不是致命错误
    }
    return null;
  }

  /// `python_path.txt` 里可能是 `pythonw.exe`（安装脚本记的是无窗口版）——
  /// 本命令需要标准输出/退出码，所以归一化成控制台版（同 `resolve_python.bat`）。
  String _normaliseConsolePython(String path) {
    final lower = path.toLowerCase();
    if (lower.endsWith('pythonw.exe')) {
      final console = '${path.substring(0, path.length - 'pythonw.exe'.length)}'
          'python.exe';
      if (File(console).existsSync()) return console;
    }
    return path;
  }

  // -------------------------------------------------------------- 真实执行

  Future<CredentialPurgeRun> _runProcess(PurgeInvocation inv) async {
    final Process process;
    try {
      process = await Process.start(
        inv.executable,
        inv.arguments,
        workingDirectory: inv.workingDirectory,
        environment: inv.environment,
        // 不走 shell：argv 原样传给进程，没有引号/转义问题，也不给注入留位置。
        runInShell: false,
      );
    } on ProcessException catch (e) {
      throw CredentialPurgeFailure('启动后端清除命令失败：${e.message}');
    }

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
    return CredentialPurgeRun(
      exitCode: exitCode,
      timedOut: timedOut,
      executable: inv.executable,
      arguments: inv.arguments,
      stdout: out,
      stderr: err,
    );
  }
}
