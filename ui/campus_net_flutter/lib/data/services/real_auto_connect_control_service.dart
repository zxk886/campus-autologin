/// `AutoConnectControlService` 的真实实现：跑后端**既有**命令
/// `--watch` / `--watch-stop`，并用后端真实状态确认结果。
///
/// ## 调用形态
///
/// ```
/// 开：<pythonw.exe> -E <root>/src/autologin.py --watch       （分离式，不等它）
/// 关：<python.exe>  -E <root>/src/autologin.py --watch-stop  （等退出码）
/// ```
///
/// * 开用**分离式**启动：`--watch` 是**阻塞**的（自己一直跑守望，同时承载
///   localhost API），等它等于把界面进程挂住。`ProcessStartMode.detached`
///   立即返回，且守望**不随界面退出而死** —— 这本就是它该有的行为。
/// * 开优先用 `pythonw.exe`（无控制台窗口）；关必须用控制台版 `python.exe`
///   —— 那条命令要读**退出码**（`pythonw.exe` 没有 stdout/stderr 可用）。
/// * 关的退出码语义见 [WatchStopExitCodes]：`ok` / `skipped` 都表示"已停"，
///   `failed` 表示"**可能还在跑**"。
///
/// ## 为什么要"回读真实状态"
///
/// 后端 `cmd_watch_stop()` 自己已经做过"确认真的退了"（PID + 命令行核对 +
/// `taskkill` + 最多 5 秒轮询），所以它的 `RC_OK` **本身就是权威确认**，
/// 不是"命令发出去了"。而 `--watch` 侧没有任何回执：所以开完之后必须轮询
/// `GET /api/status` 的 `watch.watch_running`，**拿到 `true` 才算成功**；
/// 超时未确认 → 判失败（也就是"命令成功启动但守望状态未出现 = 失败"）。
///
/// ⚠ 反向推断也是成立的、且**只在本项目形态下成立**：生产形态里 localhost API
/// **由守望进程承载**（`cli/main.py::_start_embedded_api` 只在 `--watch` 分支被调用；
/// 安装的 ONLOGON 任务也只跑 `--watch`）。因此"后端不可达" ⇒ "守望没在跑"。
/// 关完之后 API 随之消失是**预期现象**，不是失败 —— 判据落在
/// `--watch-stop` 的退出码上。
///
/// ## 定位方式（不硬编码开发机路径、不扫描全盘、不调用任意 python）
///
/// 与 `RealCredentialPurgeService` / `RealCredentialAuthoritySync` **同一套**判据
/// （这层重复是刻意的：避免为了共用而改动那两条已验收的链路；已登记 TECH DEBT）：
///
/// 1. **后端根目录**：显式覆盖 → `CAMPUS_AUTOLOGIN_ROOT` → 应用目录及其上一级 →
///    当前工作目录及其上一级 → 可执行文件所在目录。候选**必须**含
///    `<root>/src/autologin.py` 才算命中（安装布局的唯一硬判据）。
/// 2. **解释器**：`<root>/.venv/Scripts/python(w).exe` →
///    `<root>/data/python_path.txt`（安装时写入）。两者都没有就**如实报错**，
///    绝不退回到"随便哪个 python"。
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import '../../core/services/auto_connect_control_service.dart';
import '../../core/services/backend_failure.dart';
import '../../core/services/backend_status_service.dart';
import '../api/api_endpoints.dart';

/// 一次调用的完整描述（可注入替身，便于测试 argv / 环境 / 超时）。
class AutoConnectInvocation {
  const AutoConnectInvocation({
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

  /// 只对 `--watch-stop` 有意义（`--watch` 是分离式启动，不等它）。
  final Duration timeout;
}

/// 需要**等退出码**的那条命令的执行结果（只有 `--watch-stop` 用它）。
class AutoConnectProcessResult {
  const AutoConnectProcessResult({
    required this.exitCode,
    required this.timedOut,
  });

  final int exitCode;

  /// 是否**超时后被强杀**。
  final bool timedOut;
}

/// 进程执行缝：等退出码的那条命令（测试注入替身用）。
typedef AutoConnectCommandRunner = Future<AutoConnectProcessResult> Function(
    AutoConnectInvocation invocation);

/// 进程执行缝：**分离式**启动的那条命令（不等它；测试注入替身用）。
typedef AutoConnectDetachedStarter = Future<void> Function(
    AutoConnectInvocation invocation);

/// 回读"守望到底在不在跑"的探针。
///
/// 返回 `true` / `false` = 后端给的**真实**状态；
/// 返回 `null` = **未知**（后端不可达，不猜）。
typedef WatcherStateProbe = Future<bool?> Function();

class RealAutoConnectControlService implements AutoConnectControlService {
  RealAutoConnectControlService({
    Directory? backendRoot,
    Map<String, String>? environment,
    Directory? appDirectory,
    AutoConnectCommandRunner? runner,
    AutoConnectDetachedStarter? starter,
    WatcherStateProbe? watcherProbe,
    BackendStatusService? statusService,
    Duration? stopTimeout,
    Duration? readyTimeout,
    Duration? pollInterval,
  })  : _backendRootOverride = backendRoot,
        _environment = environment,
        _appDirectory = appDirectory,
        _runner = runner,
        _starter = starter,
        _watcherProbe = watcherProbe,
        _statusService = statusService,
        _stopTimeout = stopTimeout ?? defaultStopTimeout,
        _readyTimeout = readyTimeout ?? defaultReadyTimeout,
        _pollInterval = pollInterval ?? defaultPollInterval;

  /// `--watch-stop` 的超时。后端自己最多轮询 5 秒确认进程死亡，
  /// 加上解释器冷启动 —— 30 秒是"解释器极慢 / 配置写锁被占"的宽容量级，
  /// 但**必须有上限**：界面上点一下开关不能永远挂着。
  static const Duration defaultStopTimeout = Duration(seconds: 30);

  /// 开完之后等"真实状态出现"的上限。后端从进程启动到 `data/api.json`
  /// 落盘实测约 0.4 秒，但计划任务形态的解释器冷启动会把它推到秒级。
  static const Duration defaultReadyTimeout = Duration(seconds: 25);

  /// 轮询间隔（只在这里兜住"后端刚起还没监听"的窗口）。
  static const Duration defaultPollInterval = Duration(seconds: 1);

  /// 入口相对根目录（与凭据两条链路一致）。
  static const String entryRelPath = 'src/autologin.py';

  /// 开守望的命令（**逐字固定**，与后端 CLI 一致）。
  static const List<String> enableArguments = <String>['--watch'];

  /// 停守望的命令（**逐字固定**，与后端 CLI 一致）。
  static const List<String> disableArguments = <String>['--watch-stop'];

  static const String _rootEnvKey = 'CAMPUS_AUTOLOGIN_ROOT';

  final Directory? _backendRootOverride;
  final Map<String, String>? _environment;
  final Directory? _appDirectory;
  final AutoConnectCommandRunner? _runner;
  final AutoConnectDetachedStarter? _starter;
  final WatcherStateProbe? _watcherProbe;
  final BackendStatusService? _statusService;
  final Duration _stopTimeout;
  final Duration _readyTimeout;
  final Duration _pollInterval;

  // ------------------------------------------------------------------ 开

  @override
  Future<String?> enable() async {
    // ① 已经在跑 → 幂等成功。**先探再启**：既省掉一次无谓的进程，
    //    也保证"重复开启不会产生第二个守望"。
    if (await _readWatcherState() == true) return null;

    final root = _resolveRoot();
    if (root == null) {
      return '找不到后端安装目录（需要含 $entryRelPath 的目录）';
    }
    final executable = _resolveWatcherInterpreter(root);
    if (executable == null) {
      return '找不到后端解释器（先看 .venv/Scripts/pythonw.exe，再看 data/python_path.txt）';
    }

    try {
      await (_starter ?? _startDetached)(_invocation(
        root: root,
        executable: executable,
        arguments: enableArguments,
        timeout: _readyTimeout,
      ));
    } on ProcessException catch (e) {
      return '启动后端守望失败：${e.message}';
    } catch (e) {
      // ⚠ 只带异常**类型**：message 里可能夹带路径以外的内容
      return '启动后端守望异常：${e.runtimeType}';
    }

    // ② 命令发出 ≠ 守望在跑：轮询**真实状态**，拿到 true 才算成功。
    final deadline = DateTime.now().add(_readyTimeout);
    while (DateTime.now().isBefore(deadline)) {
      await Future<void>.delayed(_pollInterval);
      if (await _readWatcherState() == true) return null;
    }
    return '守望启动命令已发出，但 ${_readyTimeout.inSeconds} 秒内未确认它在运行';
  }

  // ------------------------------------------------------------------ 关

  @override
  Future<String?> disable() async {
    final root = _resolveRoot();
    if (root == null) {
      return '找不到后端安装目录（需要含 $entryRelPath 的目录）';
    }
    final executable = _resolveConsoleInterpreter(root);
    if (executable == null) {
      return '找不到后端解释器（先看 .venv/Scripts/python.exe，再看 data/python_path.txt）';
    }

    final AutoConnectProcessResult result;
    try {
      result = await (_runner ?? _runProcess)(_invocation(
        root: root,
        executable: executable,
        arguments: disableArguments,
        timeout: _stopTimeout,
      ));
    } on ProcessException catch (e) {
      return '启动后端停止命令失败：${e.message}';
    } catch (e) {
      return '后端停止命令异常：${e.runtimeType}';
    }

    if (result.timedOut) {
      return '停止守望超时（${_stopTimeout.inSeconds} 秒，已终止该进程）';
    }
    switch (result.exitCode) {
      case WatchStopExitCodes.ok:
      case WatchStopExitCodes.skipped:
        break; // 后端自身已确认"进程真的退了"或"本来就没跑"——权威确认
      case WatchStopExitCodes.failed:
        return '停止守望失败（后端退出码 ${result.exitCode}）：守望可能仍在运行';
      default:
        return '停止守望返回了未知退出码 ${result.exitCode}';
    }

    // 复核：命令说成功了，但**真实状态**若仍报在跑，就判失败（§十三）。
    // 后端已经随守望一起消失（预期）→ 探针给 null → 视为已停。
    if (await _readWatcherState() == true) {
      return '停止命令已执行，但后端仍报告守望在运行';
    }
    return null;
  }

  // ------------------------------------------------------------ 真实状态

  /// 回读真实守望状态。`null` = 未知（后端不可达）。
  Future<bool?> _readWatcherState() async {
    final probe = _watcherProbe;
    if (probe != null) return probe();
    final status = _statusService;
    if (status == null) return null;
    try {
      return (await status.fetchStatus()).watchRunning;
    } on BackendFailure {
      return null; // 后端不可达 / 答错：状态未知，**不猜**
    } catch (_) {
      return null;
    }
  }

  // ------------------------------------------------------------------ 定位

  AutoConnectInvocation _invocation({
    required Directory root,
    required String executable,
    required List<String> arguments,
    required Duration timeout,
  }) {
    final sep = Platform.pathSeparator;
    return AutoConnectInvocation(
      executable: executable,
      // `-E` = 忽略 PYTHON* 环境变量（与凭据两条链路同形）
      arguments: <String>[
        '-E',
        '${root.path}$sep${entryRelPath.replaceAll('/', sep)}',
        ...arguments,
      ],
      workingDirectory: root.path,
      // 只传**根目录**这一个非机密变量：让命令操作的就是界面正在对话的那个后端。
      environment: <String, String>{_rootEnvKey: root.path},
      timeout: timeout,
    );
  }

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
    // exe 所在目录及其上一级 —— 与地址发现**同源**（defaultBackendRootCandidates）。
    for (final dir in defaultBackendRootCandidates()) {
      yield dir;
    }
  }

  bool _looksLikeBackendRoot(Directory dir) {
    final sep = Platform.pathSeparator;
    final entry = '$sep${entryRelPath.replaceAll('/', sep)}';
    return File('${dir.path}$entry').existsSync();
  }

  /// 开守望的解释器：**优先无窗口版**（`--watch` 会长期驻留，
  /// 绝不能在用户桌面上留一个控制台黑框）。
  String? _resolveWatcherInterpreter(Directory root) {
    final sep = Platform.pathSeparator;
    final scripts = '${root.path}$sep.venv${sep}Scripts$sep';
    final venvWindowless = File('${scripts}pythonw.exe');
    if (venvWindowless.existsSync()) return venvWindowless.path;
    final venvConsole = File('${scripts}python.exe');
    if (venvConsole.existsSync()) return venvConsole.path;

    final hint = _readPythonHint(root);
    if (hint == null || hint.isEmpty) return null;
    return _preferWindowless(hint);
  }

  /// 停守望的解释器：**必须控制台版**（要读退出码）。
  String? _resolveConsoleInterpreter(Directory root) {
    final sep = Platform.pathSeparator;
    final venv = File('${root.path}$sep.venv${sep}Scripts${sep}python.exe');
    if (venv.existsSync()) return venv.path;

    final hint = _readPythonHint(root);
    if (hint == null || hint.isEmpty) return null;
    return _normaliseConsolePython(hint);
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

  /// 把控制台版归一成**无窗口版**（同目录有 `pythonw.exe` 才换）。
  String _preferWindowless(String path) {
    final lower = path.toLowerCase();
    if (lower.endsWith('pythonw.exe')) return path;
    if (!lower.endsWith('python.exe')) return path;
    final candidate =
        '${path.substring(0, path.length - 'python.exe'.length)}pythonw.exe';
    return File(candidate).existsSync() ? candidate : path;
  }

  /// 把无窗口版归一成**控制台版**（`python_path.txt` 里可能记的是 `pythonw.exe`；
  /// 同 `resolve_python.bat`）。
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

  /// 分离式启动：**不等它**，也不保留任何管道（守望要活过界面进程）。
  Future<void> _startDetached(AutoConnectInvocation inv) async {
    await Process.start(
      inv.executable,
      inv.arguments,
      workingDirectory: inv.workingDirectory,
      environment: inv.environment,
      // 不走 shell：argv 原样传给进程，没有引号/转义问题，也不给注入留位置。
      runInShell: false,
      mode: ProcessStartMode.detached,
    );
  }

  Future<AutoConnectProcessResult> _runProcess(
      AutoConnectInvocation inv) async {
    final process = await Process.start(
      inv.executable,
      inv.arguments,
      workingDirectory: inv.workingDirectory,
      environment: inv.environment,
      runInShell: false,
    );

    // 必须**排空**两个管道：写满会导致子进程卡死在写 stdout 上。
    // ⚠ `allowMalformed: true`：`-E` 会忽略 PYTHONUTF8 / PYTHONIOENCODING，
    //   子进程在中文 Windows 上可能按 GBK 输出 —— 严格 UTF-8 解码会在这里抛，
    //   把"退出码"这条真正的判据一起吞掉。本实现的判据是退出码，不是输出。
    final stdoutDrain =
        process.stdout.transform(const Utf8Decoder(allowMalformed: true)).join();
    final stderrDrain =
        process.stderr.transform(const Utf8Decoder(allowMalformed: true)).join();

    var timedOut = false;
    var exitCode = -1;
    try {
      exitCode = await process.exitCode.timeout(inv.timeout);
    } on TimeoutException {
      timedOut = true;
      process.kill(); // 显式超时 → 强杀，绝不无限等
    }

    await stdoutDrain;
    await stderrDrain;
    return AutoConnectProcessResult(exitCode: exitCode, timedOut: timedOut);
  }
}