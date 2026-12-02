/// `AutostartService` 的真实实现：用后端**已经验证过的那套机制**控制开机自启
/// —— `schtasks` 的 ONLOGON 计划任务（`CampusNet-AutoLogin`）。
///
/// ## 逐字复用的既有机制
///
/// `scripts\安装.bat`（与 Inno 安装脚本 `scripts\installer\campus_link.iss`）
/// 建的就是这个任务，命令形状完全一致：
///
/// ```
/// 开：schtasks /Create /TN CampusNet-AutoLogin /F /SC ONLOGON
///                /TR "\"<pythonw>\" \"<root>\src\autologin.py\" --watch"
/// 关：schtasks /Delete /TN CampusNet-AutoLogin /F
/// ```
///
/// * 用**当前用户的交互令牌**跑（ONLOGON），不需要管理员、不需要任何密码
///   —— 这正是本项目"只登录后认证"那条已验证路径；
/// * `-E`/环境变量都不需要：任务的动作就是 `<pythonw> <脚本> --watch`，
///   与 `安装.bat` 建出来的任务**逐字等价**（后端 `servicectl.task_status()`
///   从任务 XML 里抠的就是这个 `.py` 目标）。
///
/// ## 为什么要"回读真实状态"
///
/// `schtasks` 退出码 0 只说明命令被接受了，**不等于**开机自启真的成立了
/// （任务文件没落盘 / 被策略拦下 / 被服务形态覆盖）。所以两边都：
///
/// ```
/// 先探测（已经等于目标 → 幂等返回，不动系统）
///   ↓ 执行 schtasks
/// 再探测真实状态（后端 `autostart_status()` 的 ok）
///   ↓ 等于目标 → 成功；否则 → 失败（并把后端的原话带回去）
/// ```
///
/// 探测拿不到（后端不可达）时**判失败** —— "无法确认"绝不等于成功（§七 第四步）。
///
/// ## 定位方式（与凭据/自动连接三条链路同一套判据；重复是刻意的）
///
/// 这层重复与 `RealCredentialPurgeService` / `RealCredentialAuthoritySync` /
/// `RealAutoConnectControlService` 一致（避免为共用而改动已验收的链路；已登记
/// TECH DEBT）：后端根目录必须含 `<root>/src/autologin.py`；解释器优先
/// `<root>/.venv/Scripts/pythonw.exe`，其次 `<root>/data/python_path.txt`
/// （并归一成无窗口版 —— 守望会长期驻留，不能在桌面留一个控制台黑框）。
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import '../../core/services/autostart_service.dart';
import '../../core/services/backend_failure.dart';
import '../../core/services/backend_status_service.dart';
import '../api/api_endpoints.dart';

/// 一次 `schtasks` 调用（可注入替身，便于测试 argv / 超时）。
class AutostartInvocation {
  const AutostartInvocation({
    required this.executable,
    required this.arguments,
    required this.timeout,
  });

  final String executable;
  final List<String> arguments;
  final Duration timeout;
}

/// 进程执行结果（退出码级；只判成败，不解析输出）。
class AutostartProcessResult {
  const AutostartProcessResult({
    required this.exitCode,
    required this.timedOut,
  });

  final int exitCode;

  /// 是否**超时后被强杀**。
  final bool timedOut;
}

/// 进程执行缝（测试注入替身用）。
typedef AutostartCommandRunner = Future<AutostartProcessResult> Function(
    AutostartInvocation invocation);

/// 真实的开机自启状态读数：`ok` = 后端判定的"开机后真的会自动跑"。
typedef AutostartStateProbe = Future<({bool ok, String text})?> Function();

class RealAutostartService implements AutostartService {
  RealAutostartService({
    Directory? backendRoot,
    Map<String, String>? environment,
    Directory? appDirectory,
    AutostartCommandRunner? runner,
    AutostartStateProbe? probe,
    BackendStatusService? statusService,
    Duration? timeout,
  })  : _backendRootOverride = backendRoot,
        _environment = environment,
        _appDirectory = appDirectory,
        _runner = runner,
        _probe = probe,
        _statusService = statusService,
        _timeout = timeout ?? defaultTimeout;

  /// `schtasks` 正常 < 1 秒；30 秒是"任务计划服务忙 / 杀软拦"的宽容量级，
  /// 但**必须有上限** —— 界面上点一下开关不能永远挂着。
  static const Duration defaultTimeout = Duration(seconds: 30);

  /// 任务名（与 `core/constants.py::TASK_NAME`、`安装.bat`、`安装服务.bat` 一致）。
  static const String taskName = 'CampusNet-AutoLogin';

  /// 入口相对根目录（与其余三条链路一致）。
  static const String entryRelPath = 'src/autologin.py';

  static const String _rootEnvKey = 'CAMPUS_AUTOLOGIN_ROOT';

  final Directory? _backendRootOverride;
  final Map<String, String>? _environment;
  final Directory? _appDirectory;
  final AutostartCommandRunner? _runner;
  final AutostartStateProbe? _probe;
  final BackendStatusService? _statusService;
  final Duration _timeout;

  // ------------------------------------------------------------------ 开

  @override
  Future<String?> enable() async {
    // ① 先读**真实状态**：已经开着 → 幂等成功，一个字节都不动系统。
    final before = await _readState();
    if (before == null) return '读不到本机开机自启状态（后端不可达），未做任何修改';
    if (before.ok) return null;

    final root = _resolveRoot();
    if (root == null) {
      return '找不到后端安装目录（需要含 $entryRelPath 的目录）';
    }
    final pythonw = _resolveWindowlessInterpreter(root);
    if (pythonw == null) {
      return '找不到后端解释器（先看 .venv/Scripts/pythonw.exe，再看 data/python_path.txt）';
    }
    final sep = Platform.pathSeparator;
    final entry = '${root.path}$sep${entryRelPath.replaceAll('/', sep)}';

    final result = await _run(_invocation(enableArguments(
      pythonw: pythonw,
      entry: entry,
    )));
    if (result != null) return result; // 命令层失败（启动失败 / 超时 / 非零退出）

    // ② 命令被接受 ≠ 开机真的会自启：回读真实状态。
    final after = await _readState();
    if (after == null) {
      return '开机自启命令已执行，但读不到真实状态（后端不可达）—— 未确认成功';
    }
    if (after.ok) return null;
    return '开机自启命令已执行，但系统里仍没有生效的自启项'
        '${after.text.isEmpty ? '' : '（${after.text}）'}';
  }

  // ------------------------------------------------------------------ 关

  @override
  Future<String?> disable() async {
    final before = await _readState();
    if (before == null) return '读不到本机开机自启状态（后端不可达），未做任何修改';
    if (!before.ok) return null; // 本来就没开 → 幂等

    final result = await _run(_invocation(disableArguments));
    if (result != null) return result;

    final after = await _readState();
    if (after == null) {
      return '关闭开机自启的命令已执行，但读不到真实状态（后端不可达）—— 未确认成功';
    }
    if (!after.ok) return null;
    // 关不掉的最常见原因：还有 Windows 服务在承担自启（服务形态不由计划任务管）。
    return '未能关闭开机自启动：仍有自启项在生效'
        '${after.text.isEmpty ? '' : '（${after.text}）'}';
  }

  /* ---------------------------------------------------------------- 命令 */

  /// 开：与 `安装.bat` 逐字同形的 ONLOGON 任务创建命令。
  static List<String> enableArguments({
    required String pythonw,
    required String entry,
  }) =>
      <String>[
        '/Create',
        '/TN', taskName,
        '/F',
        '/SC', 'ONLOGON',
        // 一个 argv 元素里含双引号：`runInShell: false` 下由 Windows 规则原样
        // 传给进程，不需要 shell 转义（任务动作 = 后端 task_status() 认的形状）。
        '/TR', '"$pythonw" "$entry" --watch',
      ];

  /// 关：删除那个计划任务（与 `卸载.bat` 同形）。
  static const List<String> disableArguments = <String>[
    '/Delete',
    '/TN', taskName,
    '/F',
  ];

  AutostartInvocation _invocation(List<String> arguments) => AutostartInvocation(
        executable: 'schtasks',
        arguments: arguments,
        timeout: _timeout,
      );

  /// 跑一条 `schtasks`；返回 `null` = 命令成功，否则返回**用户可见的原因**。
  Future<String?> _run(AutostartInvocation inv) async {
    final AutostartProcessResult result;
    try {
      result = await (_runner ?? _runProcess)(inv);
    } on ProcessException catch (e) {
      return '无法执行 schtasks（${e.message}）';
    } catch (e) {
      // ⚠ 只带异常**类型**：message 可能夹带路径以外的内容
      return '开机自启操作异常：${e.runtimeType}';
    }
    if (result.timedOut) {
      return '开机自启操作超时（${_timeout.inSeconds} 秒，已终止该进程）';
    }
    if (result.exitCode != 0) {
      return '开机自启操作失败（schtasks 退出码 ${result.exitCode}）';
    }
    return null;
  }

  Future<AutostartProcessResult> _runProcess(AutostartInvocation inv) async {
    final process = await Process.start(
      inv.executable,
      inv.arguments,
      // 不走 shell：argv 原样传给进程，没有引号/转义问题，也不给注入留位置。
      runInShell: false,
    );
    // 必须**排空**管道：写满会让子进程卡死在输出上。
    // `allowMalformed`：schtasks 的中文提示在中文 Windows 上是 GBK，
    // 严格 UTF-8 解码会在这里抛，把真正的判据（退出码）一起吞掉。
    final outDrain =
        process.stdout.transform(const Utf8Decoder(allowMalformed: true)).join();
    final errDrain =
        process.stderr.transform(const Utf8Decoder(allowMalformed: true)).join();

    var timedOut = false;
    var exitCode = -1;
    try {
      exitCode = await process.exitCode.timeout(inv.timeout);
    } on TimeoutException {
      timedOut = true;
      process.kill();
    }
    await outDrain;
    await errDrain;
    return AutostartProcessResult(exitCode: exitCode, timedOut: timedOut);
  }

  /* ------------------------------------------------------------ 真实状态 */

  /// 回读后端对"开机自启"的判定；`null` = 读不到（后端不可达）。
  Future<({bool ok, String text})?> _readState() async {
    final probe = _probe;
    if (probe != null) return probe();
    final status = _statusService;
    if (status == null) return null;
    try {
      final s = await status.fetchStatus();
      return (ok: s.autostartOk, text: s.autostartText);
    } on BackendFailure {
      return null; // 读不到就不猜
    } catch (_) {
      return null;
    }
  }

  /* ---------------------------------------------------------------- 定位 */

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
    for (final dir in defaultBackendRootCandidates()) {
      yield dir;
    }
  }

  bool _looksLikeBackendRoot(Directory dir) {
    final sep = Platform.pathSeparator;
    final entry = '$sep${entryRelPath.replaceAll('/', sep)}';
    return File('${dir.path}$entry').existsSync();
  }

  /// 无窗口解释器（守望长期驻留 → 绝不能在桌面上留一个控制台黑框）。
  String? _resolveWindowlessInterpreter(Directory root) {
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
      return null;
    }
    return null;
  }

  String _preferWindowless(String path) {
    final lower = path.toLowerCase();
    if (lower.endsWith('pythonw.exe')) return path;
    if (!lower.endsWith('python.exe')) return path;
    final candidate =
        '${path.substring(0, path.length - 'python.exe'.length)}pythonw.exe';
    return File(candidate).existsSync() ? candidate : path;
  }
}