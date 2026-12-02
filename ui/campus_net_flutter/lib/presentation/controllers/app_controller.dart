import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';

import '../../core/models/connection_config.dart';
import '../../core/models/connection_status.dart';
import '../../core/models/credential.dart';
import '../../core/models/log_entry.dart';
import 'connection_history.dart';
import 'network_ui_state.dart';
import '../../core/services/auto_connect_control_service.dart';
import '../../core/services/autostart_service.dart';
import '../../core/services/connection_service.dart';
import '../../core/services/log_service.dart';
import '../../app/close_behavior.dart';
import '../../app/navigation/app_navigation.dart';
import '../../core/models/app_settings.dart';
import '../../core/models/backend_config_snapshot.dart';
import '../../core/models/backend_snapshot.dart';
import '../../core/models/history_record.dart';
import '../../core/models/login_outcome.dart';
import '../../core/services/backend_config_service.dart';
import '../../core/services/backend_failure.dart';
import '../../core/services/backend_log_source.dart';
import '../../core/services/backend_history_source.dart';
import '../../core/services/backend_status_service.dart';
import '../../core/services/credential_authority_sync.dart';
import '../../core/services/credential_purge_service.dart';
import '../../core/services/credential_store.dart';
import '../../core/services/login_api.dart';
import '../../core/services/network_service.dart';
import '../../core/services/settings_repository.dart';
import '../../design/typography.dart';
import '../widgets/background/background_brightness.dart';
import '../widgets/background/background_config.dart';
import '../widgets/background/background_focus.dart';
import '../widgets/background/background_store.dart';
import '../widgets/background/background_tint.dart';

/// 应用全局状态控制器（ChangeNotifier）。
/// 通过构造注入服务接口，便于后期替换为真实实现（依赖倒置）。
class AppController extends ChangeNotifier {
  final ConnectionService connectionService;
  final NetworkService networkService;
  final LogService logService;

  /// 开机自启能力（v1.1 GAP-05）。
  ///
  /// v1.1 之前这里是**假能力**：生产不注入实现、全库无人调用，界面上的
  /// "开机启动"只是一个置灰的只读开关。现在生产注入 `RealAutostartService`
  /// （真的建/删 `schtasks` 的 ONLOGON 计划任务），开关可改。
  ///
  /// `null` = 没有这个能力（单元测试 / 预览）：开关保持置灰，`setAutostart`
  /// 直接拒绝 —— 绝不退回"只改本地设置值"那种假成功。
  final AutostartService? autostartService;

  /// 设置持久化仓储（`null` = 不持久化：单元测试 / 降级运行）
  final SettingsRepository? settingsRepository;

  /// 凭据安全存储（`null` = 不保存密码）
  final CredentialStore? credentialStore;

  /// 后端状态来源（**Phase 1 新增**）。
  ///
  /// `null` = 没有接真实后端：此时控制器行为与之前完全一致
  /// （单元测试 / 预览用 Mock 服务，不触碰任何 HTTP）。
  final BackendStatusService? backendStatus;

  /// 触发认证的能力（**Phase 1B 新增**）。
  ///
  /// `null` = 没有真实认证后端：`connect()` 走原来的 `ConnectionService` 路径
  /// （Mock / 单测行为不变）。
  final LoginApi? loginApi;

  /// 后端生效配置来源（**Phase 2 新增，只读**）。
  ///
  /// `null` = 未接后端（Mock/单测）：设置页的后端分组显示"不可用"，不填假值。
  final BackendConfigService? backendConfig;

  /// 后端台账来源（**V4 新增**）。
  ///
  /// `null` = 没接真实后端（测试 / 预览用 Mock）：历史页只显示「本次会话」的
  /// UI 本地事件，并把「完整连接历史」标成后端不可用 —— 不伪造任何记录。
  ///
  /// ⚠ 它**不参与**状态轮询：历史不是 Dashboard（进页面加载一次 / 手动刷新 /
  /// 滚到底翻页），每 5 秒拉一次台账既没必要也会读得比写入还勤。
  final BackendHistorySource? historySource;

  /// 凭据清除（**唯一的破坏性子进程调用**：跑后端 CLI 的同一份 purge）。
  ///
  /// `null` = 没接真实后端（测试 / 预览）：界面**不显示**清除按钮，
  /// 绝不退化成"UI 自己删凭据" —— 那会造成假清除（只删主来源 ≠ 没凭据）。
  final CredentialPurgeService? credentialPurge;

  /// 把"用户刚输入的口令"刷进**后端权威位置**（GAP-1 收口）。
  ///
  /// 后端（Phase 3-B MI-2 起）读序是 `config.json` 的 `password_dpapi` 权威 →
  /// machine DPAPI → WinCred 回退，而 `POST /api/login` **不接受口令参数**。
  /// 所以只把口令写进 Windows 凭据库，在"config 已有旧密文"的机器上**不生效**
  /// （认证仍用旧口令，界面却显示保存成功）。本服务调后端既有的
  /// `--migrate-credential-authority`（非交互）把口令写进 config DPAPI 权威位置。
  ///
  /// `null` = 没接真实后端（测试 / 预览）：**跳过这一步**，行为与改造前逐字相同。
  final CredentialAuthoritySync? credentialAuthoritySync;

  /// 自动连接的**真实**启停能力（v1.1 GAP-01 + GAP-02）。
  ///
  /// 引入原因：首页 / 侧栏 / 托盘三处「自动连接」开关此前只写本地
  /// `settings.json`，**没有任何消费者** —— 真正决定会不会自动连接的是
  /// **守望进程在不在跑**（GAP-01 假成功）；而"停止自动连接"没有入口（GAP-02）。
  /// 本能力调后端既有的 `--watch` / `--watch-stop`，并用
  /// `GET /api/status` 的 `watch.watch_running` 确认结果。
  ///
  /// `null` = 没有这个能力：`setAutoConnect` 退回"只改本地配置"的老路径
  /// （单元测试 / 预览依赖它）；**生产装配必注入真实实现**（见 `main.dart`）。
  final AutoConnectControlService? autoConnectControl;

  AppController({
    required this.connectionService,
    required this.networkService,
    required this.logService,
    this.autostartService,
    this.settingsRepository,
    this.credentialStore,
    this.backendStatus,
    this.loginApi,
    this.backendConfig,
    this.historySource,
    this.credentialPurge,
    this.credentialAuthoritySync,
    this.autoConnectControl,
    AppSettings? initialSettings,
    Credential? initialCredential,
  }) {
    // 启动恢复：在**首帧之前**完成，UI 不会先显示默认值再跳变成保存值
    if (initialSettings != null) _applySettings(initialSettings);
    if (initialCredential != null) _credential = initialCredential;

    // 关闭行为是 app 层单例：用户改动后也要落盘
    if (settingsRepository != null) {
      CloseBehavior.instance.addListener(_onCloseBehaviorChanged);
    }
  }

  /* ---------------- 连接状态 ---------------- */
  ConnectionStatus _status = ConnectionStatus.disconnected;
  ConnectionStatus get status => _status;

  Credential? _credential;
  Credential? get credential => _credential;

  /// **当前有效账号**（v1.1 GAP-06）—— 界面唯一应该展示的那个账号。
  ///
  /// 它是"**真正参与认证**的那份凭据"的账号：
  /// * 启动时来自本机凭据库（`main.dart` 装配 `initialCredential`，账号与口令
  ///   **同源**，见 GAP-04）；
  /// * 一次成功认证之后 = 本次提交的账号（它同时被写进凭据库并同步到
  ///   后端的 config DPAPI 权威位置）。
  ///
  /// ⚠ **不是** `settings.json` 里的 `account`：那个字段只是上面这份凭据的
  /// 非机密镜像（`_snapshot()` 从 `_credential` 抄过去），凭据被清掉/换掉时
  /// 它可能仍是旧值 —— 拿它当"当前账号"显示，就是"界面说 A、认证用 B"。
  ///
  /// 空串 = 本机确实没有可展示的账号（界面据此说"未配置"，不编造）。
  String get currentAccount => (_credential?.account ?? '').trim();

  String _ip = 'Not available';
  String get ip => _ip;

  String _publicIp = 'Not available';
  String get publicIp => _publicIp;

  int _latency = 0;
  int get latency => _latency;

  DateTime? _lastConnectedAt;
  DateTime? get lastConnectedAt => _lastConnectedAt;

  /* ---------------- 设置 ---------------- */
  ConnectionConfig _config = const ConnectionConfig();
  ConnectionConfig get config => _config;

  /* ---------------- 背景 ---------------- */
  BackgroundConfig _background = BackgroundConfig.defaults();
  BackgroundConfig get background => _background;

  /// 背景亮度分档（启动时自动检测；暗图默认档）
  BackgroundBrightness _brightness = BackgroundBrightness.dark;
  BackgroundBrightness get brightness => _brightness;

  /// 亮度派生的适配样式
  BackgroundBrightnessStyle get brightnessStyle => _brightness.style;

  /// 背景主色（ambientColor，来自图片；未检测到为 null）
  Color? _ambientColor;
  Color? get ambientColor => _ambientColor;

  /* ---------------- Personal Edition ---------------- */

  /// 用户昵称（Personal Branding）
  String _nickname = '';
  String get nickname => _nickname;

  /// 个性化展示名（v2.6.1：仅用于 设置 → 外观 → Personalization，不进入标题栏）
  String get displayName =>
      _nickname.trim().isEmpty ? 'Personal Edition' : _nickname.trim();

  void updateNickname(String value) {
    _nickname = value;
    notifyListeners();
    _markChanged(immediate: true); // 离散设置：立即落盘
  }

  /// Text Enhancement（0–1）：综合驱动微弱投影 / 轻描边 / 文字不透明度。
  /// v2.6.1 默认低强度。
  double _textContrast = AppTypography.enhancementDefault;
  double get textContrast => _textContrast;

  void updateTextContrast(double value) {
    _textContrast = value.clamp(0.0, 1.0);
    notifyListeners();
    _markChanged(); // 滑杆：合并写入，避免拖动期间反复刷盘
  }

  /* ---------------- 侧边栏 ---------------- */
  /// 默认收缩（v2.6.3：首次启动只显示图标，最大化内容区与背景图可见度）
  bool _sidebarCollapsed = true;
  bool get sidebarCollapsed => _sidebarCollapsed;

  void toggleSidebar() {
    _sidebarCollapsed = !_sidebarCollapsed;
    notifyListeners();
  }

  /* ---------------- 当前页面 ---------------- */
  AppPage _page = AppPage.dashboard;
  AppPage get page => _page;

  void setPage(AppPage page) {
    if (_page == page) return;
    _page = page;
    notifyListeners();
  }

  /* ---------------- 凭据清除（Clear credentials，后端 CLI 同一份 purge）------- */

  /// 是否支持清除（没接真实后端时为 false → 界面不显示按钮）。
  bool get purgeSupported => credentialPurge != null;

  /// 正在执行清除（界面据此禁用按钮、显示进度 —— 防重复执行）。
  bool get purgeRunning => _purgeRunning;
  bool _purgeRunning = false;

  /// 上一次清除的结论（`null` = 本次会话还没执行过）。
  PurgeOutcome? get purgeOutcome => _purgeOutcome;
  PurgeOutcome? _purgeOutcome;

  /// 用户确认后清除凭据：**调后端 CLI 的同一份 purge → 再读后端真值**。
  ///
  /// 三条纪律（写死在这里，测试逐条钉住）：
  /// 1. **退出码不是最终判据**。跑完必须重读 `GET /api/config`，
  ///    `configured / has_username / has_password` 全为 false 才算真清掉；
  /// 2. **绝不启动认证**：本方法不碰 `loginApi`，也不触发任何自动连接/重试；
  /// 3. 完成后**清掉内存里残留的明文口令**，绝不从旧凭据"恢复"回来。
  Future<void> clearCredentials() async {
    if (_purgeRunning) return;                       // 防重复
    final service = credentialPurge;
    if (service == null) {
      _purgeOutcome = const PurgeOutcome(
        kind: PurgeOutcomeKind.unavailable,
        message: '未接入后端，无法清除凭据',
      );
      notifyListeners();
      return;
    }

    _purgeRunning = true;
    _purgeOutcome = null;
    notifyListeners();

    try {
      final run = await service.purge();

      // 无论退出码如何，都重读后端真值（失败也要如实显示"现在还剩什么"）。
      // ⚠ 用 `_refreshBackendConfigNow`（绕开"已有刷新在飞就跳过"的守卫）——
      //   这一步是**判据**，不能被防抖吞掉。
      await _refreshBackendConfigNow();
      final status = _backendCredentials;
      final clean = _backendConfigLoaded &&
          !status.configured &&
          !status.hasUsername &&
          !status.hasPassword;

      if (run.ok && clean) {
        // 清掉内存里的明文口令，避免界面把已删除的密码"捡回来"。
        _credential = _credential?.copyWith(password: '');
        _notifyLog(LogLevel.info, 'Credentials removed');
        _purgeOutcome = const PurgeOutcome(
          kind: PurgeOutcomeKind.success,
          message: '已清除：后端确认凭据库与配置里都没有可用凭据',
          exitCode: CredentialPurgeExitCodes.ok,
        );
      } else if (!run.ok) {
        final reason = run.timedOut
            ? '清除超时（已终止该进程）'
            : run.skipped
                ? '后端未确认，**没有执行任何清除**'
                : '清除未完成（后端退出码 ${run.exitCode}）';
        _notifyLog(LogLevel.error, 'Credential removal failed');
        _purgeOutcome = PurgeOutcome(
          kind: PurgeOutcomeKind.failed,
          message: '$reason；后端仍显示：${_describeCredentials(status)}',
          exitCode: run.exitCode,
        );
      } else {
        // 命令成功但后端**仍显示有凭据** —— 部分失败，绝不说"已清除"。
        _notifyLog(LogLevel.warning, 'Credentials were not fully removed');
        _purgeOutcome = PurgeOutcome(
          kind: PurgeOutcomeKind.partiallyRemoved,
          message: 'Credentials were not fully removed；后端仍显示：'
              '${_describeCredentials(status)}',
          exitCode: run.exitCode,
        );
      }
    } on BackendFailure catch (e) {
      _notifyLog(LogLevel.error, 'Credential removal failed');
      _purgeOutcome = PurgeOutcome(
        kind: PurgeOutcomeKind.unavailable,
        message: e.userMessage,
      );
    } finally {
      _purgeRunning = false;
      if (!_disposed) notifyListeners();
    }
  }

  /// 后端凭据状态的一句话描述（**只有布尔值**，永远没有内容）。
  String _describeCredentials(BackendCredentialsStatus status) {
    if (!_backendConfigLoaded) return '后端不可达（无法复核）';
    return 'configured=${status.configured ? 'Yes' : 'No'} · '
        'username=${status.hasUsername ? 'Yes' : 'No'} · '
        'password=${status.hasPassword ? 'Yes' : 'No'}';
  }

  /* ---------------- 日志 ---------------- */
  List<LogEntry> get logs => logService.entries;

  /* ---------------- 后端台账（V4：/api/history，只读） ---------------- */

  /// 已加载的台账记录（新 → 旧，顺序由后端给；界面不重排）。
  List<HistoryRecord> get historyRecords =>
      historySource?.records ?? const <HistoryRecord>[];

  /// 是否还有更旧的行（false = 不要再请求）。
  bool get historyHasMore => historySource?.hasMore ?? false;

  /// 正在加载下一页。
  bool get historyLoadingMore => historySource?.loadingMore ?? false;

  /// 台账总行数（后端 `total`；未接后端时为 0）。
  int get historyTotal => historySource?.total ?? 0;

  /// 正在加载第一页。
  bool get historyLoading => _historyLoading;
  bool _historyLoading = false;

  /// 最近一次加载失败的原因（成功时清空）。
  String? get historyError => _historyError;
  String? _historyError;

  /// 失败的**分类**（界面据此区分「后端没起」和「后端答错」两种文案）。
  BackendFailureKind? get historyErrorKind => _historyErrorKind;
  BackendFailureKind? _historyErrorKind;

  /// 是否已成功加载过一次（失败不算 → 再进页面会重试）。
  bool get historyLoaded => _historyLoaded;
  bool _historyLoaded = false;

  /// 进入历史页时调用：**只加载一次**（不轮询 —— 见 [historySource] 的说明）。
  ///
  /// 已经失败过就**不再自动重试**：失败状态里有明确文案 + 行尾的"手动刷新"，
  /// 每次切页面都自动重打一遍只会在后端挂着时刷日志（§27：进页面一次 /
  /// 手动刷新 / 翻页 —— 不做高频自动请求）。
  Future<void> ensureHistoryLoaded() async {
    if (_historyLoaded || _historyLoading || _historyError != null) return;
    await refreshHistory();
  }

  /// 手动刷新第一页（失败**保留**已有记录，只更新 [historyError]）。
  Future<void> refreshHistory() async {
    final source = historySource;
    if (source == null) return;
    _historyLoading = true;
    _historyError = null;
    _historyErrorKind = null;
    notifyListeners();
    try {
      await source.refresh();
      _historyLoaded = true;
    } on BackendFailure catch (e) {
      // 后端不可用 / 超时 / 响应不符：如实报，且**不动**已显示的记录
      _historyError = e.userMessage;
      _historyErrorKind = e.kind;
    } finally {
      _historyLoading = false;
      notifyListeners();
    }
  }

  /// 用游标加载下一页（滚到底部时调用；失败同样不清空已显示的历史）。
  Future<void> loadMoreHistory() async {
    final source = historySource;
    if (source == null || !source.hasMore || source.loadingMore) return;
    try {
      await source.loadMore();
    } on BackendFailure catch (e) {
      _historyError = e.userMessage;
      _historyErrorKind = e.kind;
    }
    notifyListeners();
  }

  /* ---------------- 最近一次失败原因（UI 文案单一来源） ---------------- */
  String? _lastError;

  /// 最近一次连接失败原因（成功 / 断开 / 重试时清空）。
  ///
  /// 供首页状态行、连接页状态行、托盘 SnackBar 共用，
  /// 避免各页各自硬编码「账号或密码错误」这类**与实际原因不符**的文案。
  String? get lastError => _lastError;

  /* ---------------- 连接历史（仅 UI 层事件记录，最多 50 条，新→旧） ---------------- */
  static const int _historyLimit = 50;
  final List<ConnectionEvent> _history = [];

  /// 真实连接事件（空列表 = 从未连接过 → 显示空状态）
  List<ConnectionEvent> get history => List.unmodifiable(_history);

  Timer? _latencyTimer;

  /* ---------------- 操作 ---------------- */



  void updateConfig(ConnectionConfig config) {
    _config = config;
    notifyListeners();
    _markChanged(immediate: true); // 开关 / 下拉：立即落盘
  }

  /* ---------------- 自动连接（v1.1 GAP-01 + GAP-02） ----------------
   *
   * 这里刻意保留**两个概念**，不合并成一个字段：
   *
   * * **意图** = `config.autoConnect`：用户希望自动连接开着 —— 可持久化；
   * * **真实状态** = [_autoConnectActual]：后端 `watch.watch_running` ——
   *   只能由后端告诉我们，**不持久化**（它是运行时事实，不是设置）。
   *
   * 纪律（本功能存在的全部意义）：`setAutoConnect` **先真实启停并确认，
   * 成功后才写意图**；失败时保持真实状态并留原因 ——
   * 绝不出现「开关显示 ON，守望根本没跑」。
   */

  bool? _autoConnectActual;
  bool _autoConnectBusy = false;
  String? _autoConnectError;

  /// 三处开关（首页 / 侧栏 / 托盘）**统一**显示的开关值 ——
  /// **只反映真实守望状态**（未知按 OFF 显示）。
  ///
  /// 故意**不**读 `config.autoConnect`：只读本地意图正是 GAP-01 的病根。
  bool get autoConnectOn => _autoConnectActual ?? false;

  /// 真实状态是否已知（false = 还没同步到 / 后端不可达）。
  bool get autoConnectKnown => _autoConnectActual != null;

  /// 正在启停（过渡期**不做乐观跳变**，界面也别让用户重复点）。
  bool get autoConnectBusy => _autoConnectBusy;

  /// 最近一次启停失败的原因（成功时清空）。
  ///
  /// 不新增视觉元素：失败经**既有日志通道**（`logService`）留痕，
  /// 界面同时据 [autoConnectOn] 显示**真实**状态 —— 不写 `lastError`，
  /// 那条通道属于"连接状态"，混用会把校园网状态误报成自动连接的问题。
  String? get autoConnectError => _autoConnectError;

  /// 用户切换自动连接：**真启停 → 确认真实状态 → 才持久化意图**。
  ///
  /// 返回 `true` = 已生效（含幂等）；`false` = 失败（**意图与界面均未改**）。
  Future<bool> setAutoConnect(bool want) async {
    if (_autoConnectBusy) return false; // 过渡中：不叠加第二次操作
    final service = autoConnectControl;
    if (service == null) {
      // 没接真实后端（测试 / 预览）：没有守望可控制 —— 保持改造前行为
      // （只写本地配置，并让界面跟随设置）。生产装配必注入真实实现。
      _autoConnectActual = want;
      _autoConnectError = null;
      updateConfig(_config.copyWith(autoConnect: want));
      return true;
    }
    // 真实状态**已知且已等于目标** → 幂等成功，不重复启停（§十六）。
    if (_autoConnectActual != null && _autoConnectActual == want) {
      _persistAutoConnectIntent(want);
      return true;
    }

    _autoConnectBusy = true;
    _autoConnectError = null;
    notifyListeners();
    try {
      final error = want ? await service.enable() : await service.disable();
      if (error != null) {
        // ★ 失败：**不写意图**、不改真实状态，只留原因（§十三 / §十五）。
        _autoConnectError = error;
        _notifyLog(LogLevel.error, '自动连接${want ? '开启' : '关闭'}失败：$error');
        return false;
      }
      // ★ 成功：命令**已被后端真实状态确认**（enable 轮询到 `watch_running`；
      //   disable 由 CLI 自己确认进程已退出）→ 现在才写意图。
      _autoConnectActual = want;
      _persistAutoConnectIntent(want);
      _notifyLog(
          LogLevel.info, '自动连接已${want ? '开启' : '关闭'}（守望真实状态已确认）');
      return true;
    } catch (e) {
      // ⚠ 只带异常**类型**：message 可能夹带路径以外的内容
      _autoConnectError = '自动连接控制异常：${e.runtimeType}';
      _notifyLog(LogLevel.error, _autoConnectError!);
      return false;
    } finally {
      _autoConnectBusy = false;
      if (!_disposed) notifyListeners();
      // 启停会改变后端可达性（生产形态下 localhost API 由守望承载）：
      // 立刻刷新一次，免得出现"开关说 ON、横幅还说 Backend unavailable"。
      unawaited(refreshBackendStatus(quiet: true));
    }
  }

  /// 托盘用：按**真实状态**取反（不是按本地意图取反）。
  Future<void> toggleAutoConnect() => setAutoConnect(!autoConnectOn);

  /// 只写"意图"（**仅在成功路径调用**）。值未变则不写盘。
  void _persistAutoConnectIntent(bool want) {
    if (_config.autoConnect == want) return;
    updateConfig(_config.copyWith(autoConnect: want));
  }

  /* ---------------- 开机自启动（v1.1 GAP-05） ----------------
   *
   * 与"自动连接"同一套纪律：
   *
   * * **真实状态** = [_autostartOk]，来自后端 `GET /api/status` 的
   *   `service.autostart_*`（服务/计划任务是否真的存在、开机是否真的会自动跑）
   *   —— 开关显示的就是它，**不读本地设置**；
   * * **意图** = `config.autoStart`（可持久化的用户选择）；
   * * `setAutostart` **先真实改系统、由真实状态确认成功，之后才写意图**；
   *   失败时保持真实状态并留原因（绝不出现"设置里开着、系统里没有"）。
   */

  bool _autostartBusy = false;
  String? _autostartError;

  /// 开机自启的**真实**状态（后端判定；取不到后端时保持上一次已知值）。
  bool get autostartEnabled => _autostartOk;

  /// 正在改（界面据此防重复点击）。
  bool get autostartBusy => _autostartBusy;

  /// 最近一次失败的原因（成功时清空）。走既有 error 行 / 日志通道，不新增 UI。
  String? get autostartError => _autostartError;

  /// 是否具备"真改系统"的能力（false = 界面置灰，不假装能改）。
  bool get autostartControllable => autostartService != null;

  /// 用户切换开机自启：**真改系统 → 确认真实状态 → 才持久化意图**。
  ///
  /// 返回 `true` = 已生效（含幂等）；`false` = 失败（**意图与界面均未改**）。
  Future<bool> setAutostart(bool want) async {
    if (_autostartBusy) return false;
    final service = autostartService;
    if (service == null) {
      _autostartError = '本机不提供开机自启控制（未接入实现）';
      _notifyLog(LogLevel.warning, _autostartError!);
      return false;
    }

    _autostartBusy = true;
    _autostartError = null;
    notifyListeners();
    try {
      final error = want ? await service.enable() : await service.disable();
      if (error != null) {
        // ★ 失败：**不写意图**、不改真实状态（§七 第四步）。
        _autostartError = error;
        _notifyLog(LogLevel.error, '开机自启动${want ? '开启' : '关闭'}失败：$error');
        return false;
      }
      // ★ 成功：命令**已被真实系统状态确认** → 现在才写意图。
      _autostartOk = want;
      _persistAutostartIntent(want);
      _notifyLog(
          LogLevel.info, '开机自启动已${want ? '开启' : '关闭'}（真实状态已确认）');
      return true;
    } catch (e) {
      _autostartError = '开机自启控制异常：${e.runtimeType}';
      _notifyLog(LogLevel.error, _autostartError!);
      return false;
    } finally {
      _autostartBusy = false;
      if (!_disposed) notifyListeners();
      // 回读一次后端状态，把 autostart_*（含 mode / text）刷新成最新。
      unawaited(refreshBackendStatus(quiet: true));
    }
  }

  /// 只写"意图"（**仅在成功路径调用**）。值未变则不写盘。
  void _persistAutostartIntent(bool want) {
    if (_config.autoStart == want) return;
    updateConfig(_config.copyWith(autoStart: want));
  }

  /// 更新背景配置（透明度 / 焦点 / 缩放 / 开关）。
  void updateBackground(BackgroundConfig config) {
    _background = config;
    notifyListeners();
    _markChanged(); // 滑杆 + 焦点拖拽：合并写入
  }

  /// 恢复默认背景。
  void resetBackground() {
    _background = BackgroundConfig.defaults();
    notifyListeners();
    _markChanged(immediate: true);
  }

  /// 应用一张本地图片作为背景（复制到 AppData 副本后使用）。
  ///
  /// 返回 true 表示成功；false 表示复制失败，已静默回退默认背景。
  Future<bool> adoptBackground(String sourcePath) async {
    final adopted = await BackgroundStore.adopt(sourcePath);
    if (adopted == null) {
      // 静默回退：保持当前（或默认）背景，不打断用户
      return false;
    }
    _background = _background.copyWith(imagePath: adopted, isAsset: false);
    notifyListeners();
    _markChanged(immediate: true); // 换图：立即落盘（只存路径与元数据）
    return true;
  }

  /// 检测背景图片亮度并自动调整遮罩 / 侧栏透明度。
  Future<void> detectBackgroundBrightness(BuildContext context) async {
    if (!_background.hasImage) return;

    final ImageProvider<Object> provider = _background.isAsset
        ? AssetImage(_background.imagePath!)
        : FileImage(File(_background.imagePath!));

    // 【优化】在 await 之前取一次配置，之后不再触碰 context
    final config = createLocalImageConfiguration(context);
    final result = await BackgroundBrightnessDetector.detect(config, provider);
    if (result == null || result == _brightness) return;

    _brightness = result;
    notifyListeners();
  }

  /// 一次性检测背景环境：亮度分档 + 图片主色（启动 / 换图各一次）。
  Future<void> detectBackgroundEnvironment(BuildContext context) async {
    if (!_background.hasImage) return;

    final ImageProvider<Object> provider = _background.isAsset
        ? AssetImage(_background.imagePath!)
        : FileImage(File(_background.imagePath!));

    // 【优化】context 仅用于在 await **之前** 构造一次 ImageConfiguration；
    // 之后的 await 序列不再触碰 context（消除 use_build_context_synchronously）。
    final config = createLocalImageConfiguration(context);

    final brightness =
        await BackgroundBrightnessDetector.detect(config, provider);
    final tint = await BackgroundTint.extract(config, provider);

    // 智能焦点：保护图片主体（仅自动焦点开启时应用）
    if (_background.autoFocus) {
      final focus = await BackgroundFocus.suggest(config, provider);
      if (focus != null) _background = _background.copyWith(alignment: focus);
    }

    var changed = false;
    if (brightness != null && brightness != _brightness) {
      _brightness = brightness;
      changed = true;
    }
    if (tint != null && tint != _ambientColor) {
      _ambientColor = tint;
      changed = true;
    }
    if (changed) notifyListeners();
  }

  /// 认证是否正在进行（按钮禁用 + "1 次点击 = 1 次 POST" 的判据）。
  bool get loginInFlight => _loginInFlight;
  bool _loginInFlight = false;

  /// 后端是否支持断开（后端无该端点 → false，界面显示 `Not supported`）。
  bool get disconnectSupported => loginApi?.disconnectSupported ?? true;

  /// 最近一次认证的结果词（**后端词汇原样保留**：`login-ok` / `skipped` …）。
  String get lastLoginResult => _lastLoginResult;
  String _lastLoginResult = '';

  Future<void> connect(Credential credential) async {
    // ① 防重复：认证进行中 / 已连接 → 直接返回。
    //    这是"1 click = 1 request"的第一道闸门（第二道是 busy 态按钮 onPressed=null）。
    if (_loginInFlight ||
        _status == ConnectionStatus.connecting ||
        _status == ConnectionStatus.connected) {
      return;
    }

    // §八（2026-10-05 凭据硬化）：明文口令的生命周期 —— 只活到
    // `_saveCredentialBeforeLogin` 用完为止；**长期状态只留非机密的账号/学校/偏好**。
    final keep = credential.copyWith(password: '');

    // ⚠ 先立"1 click = 1 request"的闸门（**同步**，在任何 await 之前）。
    //    下面的凭据完整性判定要读凭据库（异步）；若先 await 再立旗，这期间
    //    的第二下点击就会从 `connect()` 顶部的守卫漏过去（实测把 §17 的
    //    防重复打成 2 次 POST /api/login）。
    _loginInFlight = true;

    // ⓪ **GAP-04 凭据完整性**：账号变了却没给新口令 ⇒ 在这里就停住。
    //    必须**早于**"写凭据库 / 权威迁移"：那两步在口令为空时会跳过写入，
    //    而权威迁移读的正是**凭据库里那份旧凭据** ⇒ 会静默地拿旧账号+旧口令
    //    去认证（详见 [_checkCredentialIntegrity]）。
    final integrity = await _checkCredentialIntegrity(credential);
    if (integrity != null) {
      _status = ConnectionStatus.error;
      _lastError = integrity;
      _loginInFlight = false; // 放开闸门：用户补上口令后要能立刻重试
      _record(ConnectionEventKind.failure, '凭据不完整，未发起认证');
      _notifyLog(LogLevel.error, integrity);
      notifyListeners();
      return;
    }

    _status = ConnectionStatus.connecting;
    _lastError = null;
    _notifyLog(LogLevel.info, '正在认证（${credential.school}）…');
    notifyListeners();

    // ② **先落凭据，再认证** —— 两步都必须在 `POST /api/login` 之前：
    //    ① 写 Windows 凭据库（`CampusLink/login`）：它是后端的**兼容回退**读源；
    //    ② **GAP-1**：再把这份口令刷进后端**权威位置**。后端 Phase 3-B MI-2 起
    //       读序是 `config.json` 的 `password_dpapi` 权威 → machine DPAPI → WinCred
    //       回退，而 `POST /api/login` 的请求体**只有 `force`、不接受口令参数**。
    //       所以只写凭据库，在"config 已有旧密文"的机器上**不生效**（认证仍用旧口令，
    //       界面却显示保存成功）。故再调后端既有命令 `--migrate-credential-authority`
    //       （非交互）把口令写进 config 的 DPAPI 权威位置。
    //    任一步失败都**绝不发起认证** —— 否则后端继续用旧口令，用户看到的是
    //    "登录失败"，真因却是凭据没保存/没生效（§六）。
    final saveError = await _saveCredentialBeforeLogin(credential);
    _credential = keep;                       // 从这里起不再持有明文口令
    final error = saveError ?? await _syncCredentialToAuthority();
    if (error != null) {
      _status = ConnectionStatus.error;
      _lastError = 'Unable to save credentials — $error';
      _loginInFlight = false;
      _record(ConnectionEventKind.failure, '凭据未保存，未发起认证');
      _notifyLog(LogLevel.error, _lastError!);
      notifyListeners();
      return;
    }

    // 账号 / 学校属**非机密**配置：一提交就记住（便于下次恢复）
    _markChanged(immediate: true);

    try {
      final api = loginApi;
      if (api != null) {
        await _connectViaBackend(api);
      } else {
        await _connectViaService(credential);
      }
    } finally {
      _loginInFlight = false;
      // 兜底：任何异常路径都不该把界面永久卡在 Authenticating
      if (_status == ConnectionStatus.connecting) {
        _status = ConnectionStatus.error;
        _lastError ??= '认证未完成（没有拿到结果）';
      }
      notifyListeners();
    }
  }

  /// 真实后端路径：**一次** `POST /api/login` → 结果映射 → status 复核。
  ///
  /// UI 不实现任何 retry：失败就是失败，重试由用户再点一次或后端 watchdog 负责。
  Future<void> _connectViaBackend(LoginApi api) async {
    final LoginOutcome outcome;
    try {
      // force = true（后端 `LoginRequest.force` 默认语义："立刻认证一次"）
      outcome = await api.login();
    } on BackendFailure catch (e) {
      // 后端不可用 / 超时 / HTTP 错 / 解码失败 / 契约不符：**如实**报，
      // 绝不说成"认证失败"（那会误导用户去查账号）
      _applyBackendFailure(e);
      _record(ConnectionEventKind.failure, e.userMessage);
      _notifyLog(LogLevel.error, e.userMessage);
      return;
    }

    _lastLoginResult = outcome.lastResult;
    _watchRunning = outcome.watchRunning;
    if (outcome.lastLogin.trim().isNotEmpty) {
      _lastLoginResult = outcome.lastResult;
    }

    switch (outcome.kind) {
      case LoginOutcomeKind.success:
        // 后端说"已在线 / 认证成功" → 已连接；随后由真实 status 复核确认
        _status = ConnectionStatus.connected;
        _online = true;
        _lastError = null;
        _lastConnectedAt = DateTime.now();
        _notifyLog(LogLevel.success,
            '认证完成（${outcome.lastResult}）：${outcome.userMessage}');
        _record(ConnectionEventKind.success,
            '认证完成（${outcome.lastResult.isNotEmpty ? outcome.lastResult : 'rc=${outcome.rc}'}）');
        _startLatencyLoop();
        // 凭据已在认证**之前**写好（见 connect）：这里不再重复保存，
        // 也就不会在认证之后再把明文口令捡回来用一次。
        // 闭环：login response → status refresh → Dashboard（以真实状态为准）
        unawaited(refreshBackendStatus(deep: true, quiet: true));
        await _refreshLogsIfSupported();

      case LoginOutcomeKind.unconfirmed:
      case LoginOutcomeKind.skipped:
        // ⚠ 这两种**不是失败**（`unconfirmed` 后端刻意映射 RC_OK）：
        //    但也不能当成功 → 用 error 位承载"需要你看一眼"的中性结果，
        //    文案用后端原话（不造词）。
        _status = ConnectionStatus.error;
        _lastError = outcome.userMessage;
        _notifyLog(LogLevel.warning,
            '认证未完成（${outcome.lastResult}）：${outcome.userMessage}');
        _record(ConnectionEventKind.failure,
            '${outcome.lastResult.isNotEmpty ? outcome.lastResult : 'rc=${outcome.rc}'} · ${outcome.userMessage}');
        unawaited(refreshBackendStatus());
        await _refreshLogsIfSupported();

      case LoginOutcomeKind.failed:
      case LoginOutcomeKind.takeoverNeeded:
      case LoginOutcomeKind.noCredential:
      case LoginOutcomeKind.unknown:
        _status = ConnectionStatus.error;
        _lastError = outcome.userMessage;
        _notifyLog(LogLevel.error,
            '认证未完成（${outcome.lastResult}）：${outcome.userMessage}');
        _record(ConnectionEventKind.failure,
            '${outcome.lastResult.isNotEmpty ? outcome.lastResult : 'rc=${outcome.rc}'} · ${outcome.userMessage}');
        unawaited(refreshBackendStatus());
        await _refreshLogsIfSupported();
    }
  }

  /// Mock/无后端路径：保持 Phase 1A 之前的行为（单测与预览依赖它）。
  Future<void> _connectViaService(Credential credential) async {
    final ConnectionResult result;
    try {
      result = await connectionService.connect(credential);
    } on BackendFailure catch (e) {
      _applyBackendFailure(e);
      _record(ConnectionEventKind.failure, e.userMessage);
      _notifyLog(LogLevel.error, e.userMessage);
      return;
    }

    if (!result.success) {
      _status = ConnectionStatus.error;
      _lastError = result.message;
      _record(ConnectionEventKind.failure, _lastError ?? '未完成认证');
      _notifyLog(LogLevel.error, _lastError ?? '未完成认证');
      return;
    }

    // 成功路径：IP 用服务回的真实值（拿不到就保留原值，不写假地址）
    if ((result.ip ?? '').trim().isNotEmpty) _ip = result.ip!;
    if ((result.publicIp ?? '').trim().isNotEmpty) _publicIp = result.publicIp!;
    _lastConnectedAt = DateTime.now();
    _status = ConnectionStatus.connected;
    _notifyLog(LogLevel.success, '已连接，IP：$_ip');
    _record(ConnectionEventKind.success, '已连接 · $_ip');
    _startLatencyLoop();
    // 凭据已在认证**之前**写好（见 connect）——成功路径不再二次保存。
  }

  Future<void> disconnect() async {
    // §13：后端**没有**断开端点 → 不调用不存在的 API、不本地伪造断网、
    // 不动网卡。按钮已显示为 Not supported / disabled，走到这里只留一句提示。
    if (loginApi != null && !disconnectSupported) {
      _notifyLog(LogLevel.warning, '后端未提供断开接口：本轮不支持断开（不伪造）');
      notifyListeners();
      return;
    }

    _latencyTimer?.cancel();
    try {
      await connectionService.disconnect();
    } on BackendFailure catch (e) {
      _applyBackendFailure(e);
      return;
    }

    // 接了真实后端：后端**没有**断开端点，所以不伪造"已断开"，
    // 而是回读一次真实状态决定界面怎么显示。
    if (backendStatus != null) {
      await refreshBackendStatus();
      _notifyLog(LogLevel.info, '后端未提供断开接口：界面已按真实状态刷新');
      _record(ConnectionEventKind.disconnect, '已刷新真实状态（后端无断开接口）');
      notifyListeners();
      return;
    }

    _status = ConnectionStatus.disconnected;
    _lastError = null;
    _ip = 'Not available';
    _publicIp = 'Not available';
    _latency = 0;
    _notifyLog(LogLevel.info, '已断开连接');
    _record(ConnectionEventKind.disconnect, '已断开连接');
    notifyListeners();
  }

  /// UI 层「检测中」上下文（v2.6.2 §21）。
  ///
  /// 业务枚举 `ConnectionStatus` 保持 4 态不动，此标记仅用于
  /// UI 呈现「Checking network」，由 [NetworkUiStateResolver] 消费。
  bool _isDetecting = false;
  bool get isDetecting => _isDetecting;

  void setDetecting(bool value) {
    if (_isDetecting == value) return;
    _isDetecting = value;
    notifyListeners();
  }

  Future<void> recheckNetwork() async {
    // 接了真实后端：走一次**深探测**（用户主动点击，值得花那几秒），
    // 并且不做任何后端已经做过的业务判断。
    if (backendStatus != null) {
      _notifyLog(LogLevel.info, '重新检测网络（深探测）…');
      setDetecting(true);
      try {
        await refreshBackendStatus(deep: true);
      } finally {
        setDetecting(false);
        _schedulePoll();
      }
      return;
    }

    _notifyLog(LogLevel.info, '重新检测网络…');
    setDetecting(true);
    try {
      final ip = await networkService.getPublicIp();
      final lat = await networkService.pingLatency();

      // 【场景驱动修复】`offline` 场景（无可用网络）下检测结果为空：
      // 旧实现会写入「公网 IP  · 延迟 0 ms」这种无意义记录且完全没有反馈；
      // 现在区分「有结果 / 无结果」，后者给出可读文案 + Warning 日志。
      final reachable = ip.trim().isNotEmpty && lat > 0;
      _publicIp = reachable ? ip : 'Not available';
      _latency = reachable ? lat : 0;
      if (reachable) {
        _record(ConnectionEventKind.recheck, '公网 IP $ip · 延迟 $lat ms');
      } else {
        _notifyLog(LogLevel.warning, '未检测到可用网络，请确认已连接校园网');
        _record(ConnectionEventKind.recheck, '未检测到可用网络');
      }
      notifyListeners();
    } finally {
      setDetecting(false);
    }
  }

  /* ---------------- 真实后端状态（Phase 1 新增） ---------------- */

  /// 后端是否可用（false = 界面显示 `Backend Unavailable` 并有限重连）。
  bool get backendAvailable => _backendAvailable;
  bool _backendAvailable = false;

  /// 最近一次与后端交互的说明（成功=已同步；失败=原因）。
  String? get backendMessage => _backendMessage;
  String? _backendMessage;

  /// 真实 SSID（浅探测下后端给占位串 → 保留上一次已知真值，归一掉占位）。
  String get ssid => _ssid;
  String _ssid = '';

  /// **最近一次真探测**得出公网可达性（三态；浅探测给 null 时保留上一次已知值）。
  ///
  /// ⚠ 它**不等于**"已完成校园网认证"：认证结果看 [lastResult]。
  ///
  /// ⚠ GAP-03：这个"保留旧值"**只**用于"没有当下证据时**不推翻**已知结论"
  /// （`NetworkUiStateResolver.statusFromBackend` 的 `lastMeasured`），
  /// **不是**给状态兜底 —— 任何新的 backend evidence（本轮 `online` 布尔、
  /// 守望阶段的反证）都会覆盖它。后端浅探测（`?deep=0`）下 `network.online`
  /// **恒为 null**（语义 = 本轮没做网络探测），所以这个保留是必要的，
  /// 否则健康会话会每 10 秒被自己的浅探测判成断线。
  bool? get online => _online;
  bool? _online;

  /// 后端累计自动认证次数（`service.login_count`）——历史页只读汇总。
  int get loginCount => _loginCount;
  int _loginCount = 0;

  /// 后端事件台账现状**原文**（`service.db_text`，含条数与一致性结论）。
  ///
  /// 历史页用它说明"后端确实有台账"，但**台账内容没有只读端点**给界面。
  String get dbText => _dbText;
  String _dbText = '';

  /// 网关 / DNS / WiFi 文案（Devices 页只读展示，全部来自 `/api/status`）。
  ///
  /// ⚠ 浅探测下 DNS 是 `未测`、SSID 是 `未检测`（占位串）→ 这里**原样保留**，
  /// 由界面按"未测/占位"处理，不在这里编造值。
  String get gateway => _gateway;
  String _gateway = '';
  String get dns => _dns;
  String _dns = '';
  String get wifiText => _wifiText;
  String _wifiText = '';

  /// 网络体检的**一句现场说明**（`network.detail`，v1.1 GAP-12）。
  ///
  /// 后端深探测给具体原因（如 `WiFi/IP 正常但公网不可达…`），**浅探测为空串**
  /// （本轮没做体检）—— 与 `online` 的三态同一个道理：空 = 本轮没测。
  /// 界面按既有空值规则显示「暂未获取」，**绝不**编造一句"正常"。
  String get detail => _detail;
  String _detail = '';

  /// 六个结果词之一（`online`/`login-ok`/`unconfirmed`/`takeover-need`/
  /// `failed`/`skipped`，后端给什么就是什么，UI 不造词）。
  String get lastResult => _lastResult;
  String _lastResult = '';

  String get lastResultText => _lastResultText;
  String _lastResultText = '';

  /// 守望是否在跑（判据是后端的 `watch_running` 布尔，不是文案）。
  bool get watchRunning => _watchRunning;
  bool _watchRunning = false;

  /// 当前状态是否真的来自后端（false = 仍是本地默认值）。
  bool get statusFromBackend => _statusFromBackend;
  bool _statusFromBackend = false;

  /// 快照生成时间（后端 `meta.generated_at`；用于判断数据新鲜度）。
  DateTime? get snapshotAt => _snapshotAt;
  DateTime? _snapshotAt;

  Timer? _statusTimer;
  int _failureStreak = 0;
  bool _unavailableLogged = false;

  /// 轮询间隔：用户设置与下限 10 s 取较大者（**不做高频轮询**）。
  Duration get _pollInterval {
    final sec = _config.checkIntervalSec <= 0 ? 10 : _config.checkIntervalSec;
    return Duration(seconds: sec < 10 ? 10 : sec);
  }

  /// 失败时的有限退避：15 → 30 → 60 秒封顶（不无限高速重连，
  /// 也**不干扰后端自己的 retry policy**）。
  Duration get _backoffInterval {
    const steps = <int>[15, 30, 60];
    final idx = (_failureStreak - 1).clamp(0, steps.length - 1);
    return Duration(seconds: steps[idx]);
  }

  /// 启动阶段的**有界**短重试窗口（毫秒步进，累计 ≈2.2 s）。
  ///
  /// 只为吸收"开机时 UI 与后端同时起"这个真实竞态：隔离实测（`tests/discovery`
  /// 的纳秒埋点）后端从进程启动到 `data/api.json` 落盘只要 ~400 ms，但计划任务
  /// 的进程启动 + 解释器冷启动会把它推到秒级。**不改**下面的 15/30/60 退避策略
  /// ——那个管的是"启动之后"的重连节奏。
  static const List<int> startupGraceStepsMs = <int>[150, 250, 400, 600, 800];

  /// 启动真实后端同步：浅探测（秒回）→ 定时浅探测 + 一次后台深探测。
  ///
  /// 深探测会真的做 DNS/HTTPS/门户探测（后端文档要求"调用方必须放后台"），
  /// 因此只在**启动**与**用户手动重新检测**时各跑一次，不进入定时轮询。
  Future<void> startBackendSync() async {
    if (backendStatus == null) return;
    // 启动窗口内成功 → 已经把快照落到 UI 状态，不必再打一次请求；
    // 窗口内全失败 → 走原来的"立刻刷一次 + 有限退避"，行为与修复前一致。
    final early = await _awaitBackendStartupWindow();
    if (!early) await refreshBackendStatus();
    _schedulePoll();
    unawaited(refreshBackendStatus(deep: true, quiet: true));
    await _refreshLogsIfSupported();
  }

  /// 启动窗口：在有界的短步进里试连；成功即返回 `true`。
  ///
  /// 窗口期内失败**完全静默** —— 不写 `Backend unavailable` 横幅、不排退避、
  /// 不记日志。这正是修复前最刺眼的体验缺陷：UI 比后端早 0.5 秒启动，
  /// 首屏就挂一句"找不到后端地址"，然后要等 15 秒退避才可能恢复。
  Future<bool> _awaitBackendStartupWindow() async {
    for (final ms in startupGraceStepsMs) {
      await Future<void>.delayed(Duration(milliseconds: ms));
      if (_disposed || backendStatus == null) return false;
      if (await _tryBackendQuietly()) return true;
    }
    return false;
  }

  /// 试一次浅探测；成功就落到 UI 状态，失败**什么都不改**。
  Future<bool> _tryBackendQuietly() async {
    final service = backendStatus;
    if (service == null) return false;
    try {
      final snapshot = await service.fetchStatus();
      _applySnapshot(snapshot);
      _failureStreak = 0;
      _backendAvailable = true;
      _backendMessage = '已同步（浅探测）';
      notifyListeners();
      return true;
    } on BackendFailure {
      return false;                   // 窗口期内静默：不进入 error 状态
    }
  }

  /// 刷新一次后端状态。
  ///
  /// [deep] true = 触发后端真实网络探测（慢，用户主动操作时才用）；
  /// [quiet] true = 不写"后端不可用"日志（后台补探测用，避免噪音）。
  Future<void> refreshBackendStatus({bool deep = false, bool quiet = false}) async {
    final service = backendStatus;
    if (service == null || _disposed) return;
    try {
      final snapshot = await service.fetchStatus(deep: deep);
      final recovered = _unavailableLogged; // 上一次还处于"后端不可用"
      _applySnapshot(snapshot);
      _failureStreak = 0;
      _backendAvailable = true;
      if (recovered) {
        _unavailableLogged = false;
        _backendMessage = '已重新连接本地后端';
        // 恢复时**必须复位**错误横幅与错误状态：否则浅探测（online=null，
        // 未判定）会保持上一次的 error 状态 —— 实测出现过"后端已经好了，
        // 界面还挂着 Backend unavailable，却显示着新鲜 IP/延迟"这种自相矛盾。
        _lastError = null;
        if (_status == ConnectionStatus.error) {
          _status = ConnectionStatus.disconnected;
        }
        if (!quiet) _notifyLog(LogLevel.info, '本地后端已恢复：$_backendMessage');
        // 恢复后补一次深探测，把可达性/SSID 这些浅探测给不了的信息拿回来
        if (!deep) unawaited(refreshBackendStatus(deep: true, quiet: true));
      } else {
        _backendMessage = snapshot.deep ? '已同步（深探测）' : '已同步（浅探测）';
      }
      // 客户端实测往返耗时（Dashboard 的 Latency 用它，标注为客户端测量）
      try {
        final latency = await service.measureLatency();
        _latency = latency.inMilliseconds;
      } catch (_) {
        _latency = 0; // 测不到 → 界面显示 Not available，不编造数字
      }
      await _refreshLogsIfSupported();
      notifyListeners();
    } on BackendFailure catch (e) {
      _applyBackendFailure(e, quiet: quiet);
    }
  }

  /// 拉一次后端日志（`LogService` 是同步接口，这里靠可选的窄接口触发）。
  Future<void> _refreshLogsIfSupported() async {
    final source = logService;
    if (source is! BackendLogSource) return;
    try {
      await (source as BackendLogSource).refresh();
    } on BackendFailure {
      // 日志拉取失败不影响状态显示；原因留在 RealLogService.lastError 里
    }
  }

  /// 快照 → UI 状态。**映射只在这一处**（页面不碰 DTO）。
  ///
  /// 判定**唯一**交给 `NetworkUiStateResolver.statusFromBackend`（GAP-03），
  /// 这里只负责喂证据 + 顺带更新非状态类字段。要点：
  /// - `online == true/false` → 本轮真的测了 ⇒ connected / disconnected
  ///   （并把后端给的真实原因带进 [lastError]）；
  /// - `online == null` → **浅探测的构造性 null**（后端 `?deep=0` 恒为 null，
  ///   语义是"本轮没做网络探测"，见 `status_manager._collect_network`）⇒
  ///   改用**当下的守望证据**（`watch_running` / `watch_phase` / `watch_stale`）
  ///   判断：认证中 → connecting，退避/非校园网/离线/失败 → **撤销 connected**。
  /// - ⚠ `wifi_text`（WiFi 已连）**不参与**判定：WiFi 已连 ≠ 校园网已认证。
  void _applySnapshot(BackendSnapshot s) {
    _statusFromBackend = true;
    _snapshotAt = s.generatedAt;
    _lastResult = s.lastResult;
    _lastResultText = s.lastResultText;
    _watchRunning = s.watchRunning;
    // 自动连接的**真实状态**（GAP-01/GAP-02）：唯一来源就是后端这位布尔。
    // 界面开关、托盘标签都读它 —— 三处入口不得各存一份（§十八）。
    _autoConnectActual = s.watchRunning;
    // 自启状态（后端管理）：设置页只读显示真值，UI 不控制
    _autostartOk = s.autostartOk;
    _autostartText = s.autostartText;
    _autostartMode = s.autostartMode;
    // 设备页要用的网络细节（浅探测下可能仍是占位串，原样保留）
    _gateway = s.gateway;
    _dns = s.dns;
    _wifiText = s.wifiText;
    // GAP-12：后端网络体检的那句现场说明（浅探测为空串 → 界面显示「暂未获取」）
    _detail = s.detail;
    // 历史页的只读汇总（后端真值）
    _loginCount = s.loginCount;
    _dbText = s.dbText;

    final ssid = s.ssid.trim();
    if (ssid.isNotEmpty && ssid != '未检测') _ssid = ssid; // 占位串不覆盖已知真值

    final online = s.online;
    if (online != null) _online = online; // 浅探测(null)不覆盖已知值

    final ip = s.ip.trim();
    _ip = (ip.isEmpty || ip == '无' || ip == '未检测') ? 'Not available' : ip;
    // 后端不提供公网 IP：保持占位，**绝不**随机生成
    _publicIp = 'Not available';

    // 状态判定：**唯一**解析函数（GAP-03，判定表见 NetworkUiStateResolver）。
    // `_online` 此刻已是"最近一次**测量**的结论"，正好作为"无当下证据时的
    // 回落值"（撤回上一轮由守望阶段设出的过渡态）。缓存**只**用于这一处：
    // 任何新的 backend evidence 都能推翻它（§十二）。
    _status = NetworkUiStateResolver.statusFromBackend(
      online: online,
      watchRunning: s.watchRunning,
      watchStale: s.watchStale,
      watchPhase: s.watchPhase,
      current: _status,
      lastMeasured: _online == true
          ? ConnectionStatus.connected
          : ConnectionStatus.disconnected,
    );

    if (s.online == true) {
      final at = s.lastLoginAt;
      if (at != null) _lastConnectedAt = at;
      _lastError = null;
    } else if (s.online == false) {
      _lastError = s.lastResultText.isNotEmpty
          ? s.lastResultText
          : (s.detail.isNotEmpty ? s.detail : '未联网');
    } else if (_status == ConnectionStatus.connected) {
      // 由守望证据收尾成"已连接"（AUTHENTICATING → SUCCESS）：旧错误要一起清掉，
      // 否则状态行写着已连接、颜色却是 error 色。
      _lastError = null;
    }
  }

  /// 后端交互失败 → UI 状态（四类词汇，见 `core/services/backend_failure.dart`）。
  void _applyBackendFailure(BackendFailure failure, {bool quiet = false}) {
    _failureStreak++;
    _backendMessage = failure.userMessage;
    _statusFromBackend = false;

    switch (failure.kind) {
      // 四类文案与任务书 §9 的措辞一一对应（英文类别词 + 具体原因），
      // 全部**不含堆栈**：用户看到的是"发生了什么"，不是内部异常。
      case BackendFailureKind.backendUnavailable:
        // 后端没起：显示 Backend Unavailable（不是"网络离线"）
        _backendAvailable = false;
        _status = ConnectionStatus.error;
        _lastError = 'Backend unavailable — ${failure.userMessage}';
        // 连带确认自动连接的真实状态（GAP-01/GAP-02）：生产形态下 localhost API
        // **由守望进程承载**（`cli/main.py::_start_embedded_api` 只在 `--watch`
        // 分支被调用；安装的 ONLOGON 任务也只跑 `--watch`），所以"后端不可达"
        // ⇒ "守望没在跑"。这是**真值回落**，不是猜测 —— 否则外部 kill 掉守望后
        // 界面会永远停在 ON（§场景 B）。
        _autoConnectActual = false;
        // 连同运行时值一起清掉：横幅写着"后端不可用"却还显示上次的 IP/延迟，
        // 就是"假连接数据"（实测截图里出现过 192.168.1.50 / 134 ms 这种陈旧值）。
        _clearBackendRuntimeValues();
      case BackendFailureKind.timeout:
        // 超时说明后端在（只是慢）：**不改状态**，只提示可重试；
        // 数据可能是旧的，但后端是活的 → 不值得把已知值抹掉。
        _backendAvailable = true;
        _lastError = 'Request timeout — ${failure.userMessage}';
      case BackendFailureKind.serverError:
        _backendAvailable = true;
        _status = ConnectionStatus.error;
        _lastError = 'Server error — ${failure.userMessage}';
        _clearBackendRuntimeValues();
      case BackendFailureKind.invalidResponse:
        _backendAvailable = true;
        _status = ConnectionStatus.error;
        _lastError = 'Invalid response — ${failure.userMessage}';
        _clearBackendRuntimeValues();
    }

    if (!quiet && !_unavailableLogged && !_backendAvailable) {
      _notifyLog(LogLevel.warning, '本地后端不可用：${failure.userMessage}');
      _unavailableLogged = true;
    }
    notifyListeners();
    _schedulePoll();
  }

  /// 清掉**随时间失效的运行时值**（IP / 延迟 / 可达性）。
  ///
  /// 用在"后端不可用 / 后端答错"这两类：此时最后一次同步的数据不再可信，
  /// 继续显示就等于编造"当前"状态（实测出现过横幅 unavailable 却还挂着
  /// 上次的 `192.168.1.50 / 134 ms`）。
  void _clearBackendRuntimeValues() {
    _ip = 'Not available';
    _latency = 0;
    _online = null;
    // 设备页的网络细节同样是"随连接变化的运行时值"，一并清掉（不显示陈旧值）
    _gateway = '';
    _dns = '';
    _wifiText = '';
    _statusFromBackend = false;
  }

  /// 控制器是否已销毁。
  ///
  /// 用途：`dispose()` 之后**后台任务仍可能落地**（后端轮询、认证后的深探测、
  /// 日志刷新）——它们不该再通知 UI，也不该再排新定时器。
  /// 实测踩到：用例收尾时关掉桩后端 → 在飞的深探测失败回调里
  /// `notifyListeners()` 打在已销毁的控制器上，直接抛
  /// "A AppController was used after being disposed"。
  bool _disposed = false;

  @override
  void notifyListeners() {
    if (_disposed) return;
    super.notifyListeners();
  }

  /// 安排下一次轮询（成功用设置间隔，失败用有限退避）。
  void _schedulePoll() {
    _statusTimer?.cancel();
    if (_disposed || backendStatus == null) return;
    final failed = !_backendAvailable;
    _statusTimer = Timer(failed ? _backoffInterval : _pollInterval, () async {
      await refreshBackendStatus();
      _schedulePoll();
    });
  }

  /* ---------------- 后端生效配置（Phase 2 新增，只读） ---------------- */

  /// 后端自启状态（**后端管理，UI 不控制**；设置页只显示）。
  bool get autostartOk => _autostartOk;
  bool _autostartOk = false;
  String get autostartText => _autostartText;
  String _autostartText = '';
  String get autostartMode => _autostartMode;
  String _autostartMode = '';

  /// 后端生效配置五项（**只读**；空列表 = 还没取到或取不到）。
  List<BackendConfigItem> get backendConfigItems => _backendConfigItems;
  List<BackendConfigItem> _backendConfigItems = const [];

  /// 凭据状态（**只有布尔 + 一句说明**，永远没有明文）。
  BackendCredentialsStatus get backendCredentials => _backendCredentials;
  BackendCredentialsStatus _backendCredentials =
      BackendCredentialsStatus.unknown;

  /// 配置端点自带的总说明（**原文显示**，UI 不重新解释）。
  String get backendConfigNote => _backendConfigNote;
  String _backendConfigNote = '';

  /// 是否成功取到过后端配置。
  ///
  /// `false` 表示"取不到"，界面要显示 `Backend unavailable` ——
  /// **不是**"后端配置是空的"。
  bool get backendConfigLoaded => _backendConfigLoaded;
  bool _backendConfigLoaded = false;

  /// 是否正在取（用于刷新态）。
  bool get backendConfigLoading => _backendConfigLoading;
  bool _backendConfigLoading = false;

  /// 取失败的分类文案（成功时 null）。
  ///
  /// **刻意不复用 Dashboard 的 `lastError`**：配置取不到不该把首页状态打成 error。
  String? get backendConfigError => _backendConfigError;
  String? _backendConfigError;

  /// 取一次后端生效配置（`GET /api/config`）。
  ///
  /// - 失败只更新本组的错误文案，**不动** Dashboard 状态；
  /// - **绝不**用默认值兜底（界面宁可显示 `Backend unavailable`）；
  /// - 并发调用被合并（不会每次 rebuild 都打后端）。
  Future<void> refreshBackendConfig({bool quiet = false}) async {
    final service = backendConfig;
    if (service == null || _disposed) return;
    if (_backendConfigLoading) return;

    _backendConfigLoading = true;
    if (!quiet) notifyListeners();
    try {
      final snapshot = await service.fetchConfig();
      if (_disposed) return;
      _applyConfigSnapshot(snapshot);
    } on BackendFailure catch (e) {
      if (_disposed) return;
      // 失败：如实标记"取不到"，并清掉旧数据（**不用旧值冒充最新值**）
      _backendConfigItems = const [];
      _backendCredentials = BackendCredentialsStatus.unknown;
      _backendConfigNote = '';
      _backendConfigLoaded = false;
      _backendConfigError = configFailureText(e);
    } finally {
      _backendConfigLoading = false;
      if (!_disposed) notifyListeners();
    }
  }

  void _applyConfigSnapshot(BackendConfigSnapshot snapshot) {
    _backendConfigItems = snapshot.items;
    _backendCredentials = snapshot.credentials;
    _backendConfigNote = snapshot.note;
    _backendConfigLoaded = true;
    _backendConfigError = null;
  }

  /// **保证**真读一次后端配置（不理会"已有刷新在飞"的守卫）。
  ///
  /// 为什么单独一个方法：清除凭据后必须重读真值来判定成败，而 [refreshBackendConfig]
  /// 在"已有刷新在飞"时会**直接返回**（那是给轮询/页面进出用的防抖）—— 用在
  /// 这里就等于"复核被静默跳过"，会让状态停留在旧值。失败时照旧落地为
  /// `Backend unavailable`（宁可说不知道，也不给假值）。
  Future<void> _refreshBackendConfigNow() async {
    final service = backendConfig;
    if (service == null || _disposed) return;
    try {
      final snapshot = await service.fetchConfig();
      if (_disposed) return;
      _applyConfigSnapshot(snapshot);
    } on BackendFailure catch (e) {
      if (_disposed) return;
      _backendConfigItems = const [];
      _backendCredentials = BackendCredentialsStatus.unknown;
      _backendConfigNote = '';
      _backendConfigLoaded = false;
      _backendConfigError = configFailureText(e);
    }
  }

  /// 配置读取失败的显示文案：沿用四类词汇（不含堆栈）。
  static String configFailureText(BackendFailure failure) {
    switch (failure.kind) {
      case BackendFailureKind.backendUnavailable:
        return 'Backend unavailable — ${failure.userMessage}';
      case BackendFailureKind.timeout:
        return 'Request timeout — ${failure.userMessage}';
      case BackendFailureKind.serverError:
        return 'Server error — ${failure.userMessage}';
      case BackendFailureKind.invalidResponse:
        return 'Invalid response — ${failure.userMessage}';
    }
  }

  /* ---------------- 内部 ---------------- */

  /// 记录一条连接事件（新→旧，最多 [._historyLimit] 条）。
  void _record(ConnectionEventKind kind, String detail) {
    _history.insert(
      0,
      ConnectionEvent(time: DateTime.now(), kind: kind, detail: detail),
    );
    if (_history.length > _historyLimit) _history.removeLast();
  }

  void _startLatencyLoop() {
    _latencyTimer?.cancel();
    _latencyTimer = Timer.periodic(const Duration(seconds: 3), (t) async {
      if (_status != ConnectionStatus.connected) {
        t.cancel();
        return;
      }
      _latency = await networkService.pingLatency();
      notifyListeners();
    });
  }

  void _notifyLog(LogLevel level, String message) {
    logService.add(LogEntry(DateTime.now(), level, message));
    notifyListeners();
  }

  void clearLogs() {
    logService.clear();
    notifyListeners();
  }

  /* ---------------- 持久化（只存配置；密码走 CredentialStore） ---------------- */

  /// 连续型设置（滑杆 / 焦点拖拽）的合并写入窗口。
  ///
  /// 来源为 `core` 的持久化常量（**不是** design motion 令牌）：
  /// UI 层不自行写死时长，规则与 `verify-ui-doc.ps1` 一致。
  static const Duration _saveDebounce = SettingsRepository.saveDebounce;

  Timer? _saveTimer;
  bool _applyingSettings = false;

  /// 内存状态修订号：任何会进入快照的改动都 +1（见 [_markChanged]）。
  int _revision = 0;

  /// 已成功落盘对应的修订号（`-1` = 从未写过）。
  ///
  /// **单调推进**：即使某次较旧的写入较晚完成，也不会把标记回退，
  /// 从而保证「最终内存状态 = 最终持久化状态」。
  int _persistedRevision = -1;

  /// 标记「可持久化状态发生变化」，并按需触发落盘。
  ///
  /// - [immediate] `true`：开关 / 昵称 / 换背景等**离散**设置 → 立即写；
  /// - `false`：滑杆 / 焦点拖拽等**连续**设置 → 合并写入（防抖）。
  void _markChanged({bool immediate = false}) {
    _revision++;
    if (immediate) {
      _saveNow();
    } else {
      _saveDebounced();
    }
  }

  /// 内存状态 → 可持久化配置。
  ///
  /// **不含**运行时状态（连接状态 / IP / 延迟 / 最近连接 / 事件历史 /
  /// 侧栏开合 / 检测上下文 / 日志内容）。
  AppSettings _snapshot() => AppSettings(
        closeToTray: CloseBehavior.instance.toTray,
        nickname: _nickname,
        textContrast: _textContrast,
        account: _credential?.account ?? '',
        school: _credential?.school ?? '',
        autoLogin: _credential?.autoLogin ?? false,
        connection: _config,
        background: BackgroundSettings(
          imagePath: _background.imagePath,
          isAsset: _background.isAsset,
          alignmentX: _background.alignment.x,
          alignmentY: _background.alignment.y,
          scale: _background.scale,
          overlayOpacity: _background.overlayOpacity,
          enabled: _background.enabled,
          autoFocus: _background.autoFocus,
        ),
      );

  /// 启动恢复：把配置写进内存状态（首帧前调用，不回写）。
  void _applySettings(AppSettings settings) {
    _applyingSettings = true;
    try {
      _nickname = settings.nickname;
      _textContrast = settings.textContrast.clamp(0.0, 1.0);
      _config = settings.connection;

      final bg = settings.background;
      _background = BackgroundConfig(
        imagePath: bg.imagePath,
        isAsset: bg.isAsset,
        alignment: Alignment(bg.alignmentX, bg.alignmentY),
        scale: bg.scale,
        overlayOpacity: bg.overlayOpacity,
        enabled: bg.enabled,
        autoFocus: bg.autoFocus,
      );

      // 背景图安全降级：本地文件被删除 / 路径失效 → 回落默认背景（不崩溃）
      if (!_background.isAsset &&
          (_background.imagePath ?? '').isNotEmpty &&
          !File(_background.imagePath!).existsSync()) {
        _background = BackgroundConfig.defaults();
      }

      // 关闭行为（app 层单例）
      if (CloseBehavior.instance.toTray != settings.closeToTray) {
        CloseBehavior.instance.toTray = settings.closeToTray;
      }
    } finally {
      _applyingSettings = false;
    }
  }

  /// 立即保存（开关 / 昵称 / 关闭行为 / 换背景等离散设置）
  void _saveNow() {
    _saveTimer?.cancel();
    _saveTimer = null;
    unawaited(_persist());
  }

  /// 防抖保存（滑杆 / 焦点拖拽等连续设置）
  void _saveDebounced() {
    _saveTimer?.cancel();
    _saveTimer = Timer(_saveDebounce, () {
      _saveTimer = null;
      unawaited(_persist());
    });
  }

  Future<void> _persist() async {
    final repo = settingsRepository;
    if (repo == null || _applyingSettings) return;
    // 写入（异步）期间若又发生变化，循环补写最终值：
    // 保证「最终内存状态 = 最终文件内容」。上限 8 次仅作保险。
    for (var guard = 0; guard < 8; guard++) {
      final rev = _revision;
      if (rev == _persistedRevision) return; // 无变化 → 不重复写入
      try {
        // 保存失败不影响当前内存体验（仓储契约本身也不抛出）
        await repo.save(_snapshot());
      } catch (_) {
        return; // 兜底：任何异常都不影响内存状态
      }
      if (rev > _persistedRevision) _persistedRevision = rev;
      if (rev == _revision) return; // 写入期间无新变化 → 完成
    }
  }

  /// 让挂起的防抖写入立即落盘（异步版，供测试与非退出场景调用）。
  Future<void> flushSettings() async {
    if (_saveTimer != null) {
      _saveTimer!.cancel();
      _saveTimer = null;
    }
    await _persist();
  }

  /// **退出兜底**：同步落盘挂起的防抖设置。**不等待、绝不抛出。**
  ///
  /// 场景：用户刚拖完 Text Enhancement 滑杆就关闭程序，400ms 防抖尚未触发。
  /// 此时事件循环随时可能停止，`await` 来不及完成 → 必须同步写。
  ///
  /// 保证：① 不等待防抖窗口；② 无待写内容时不写（不重复写入）；
  /// ③ 保存失败只吞异常，不影响退出；④ 同步原子写 → 不存在写入竞态。
  void flushSettingsSync() {
    _saveTimer?.cancel();
    _saveTimer = null;

    final repo = settingsRepository;
    if (repo == null || _applyingSettings) return;
    if (_revision == _persistedRevision) return; // 无待写入内容

    final snapshot = _snapshot();
    try {
      repo.saveSync(snapshot);
      _persistedRevision = _revision;
    } catch (_) {
      // 退出路径绝不允许抛出
    }
  }

  void _onCloseBehaviorChanged() {
    if (_applyingSettings) return;
    _markChanged(immediate: true);
  }

  /// **凭据完整性**前置判定（GAP-04）：账号与口令必须来自**同一份**当前有效凭据。
  ///
  /// ## 病根（实证，不是推测）
  ///
  /// `connect()` 的顺序是「写凭据库 → 凭据权威迁移 → 认证」，而
  /// [_saveCredentialBeforeLogin] 在口令为空时**直接跳过写入**，却**不区分
  /// 账号有没有变**；于是 [_syncCredentialToAuthority] 仍会跑，而后端
  /// `--migrate-credential-authority`（`cli/main.py::cmd_migrate_credential_authority`）
  /// 的迁移来源正是**凭据库里那份旧凭据**（`read_wincred()`），它还会把
  /// `conf["username"]` 一并覆盖成旧账号。⇒ 用户改了账号、没给新口令，
  /// 程序会**静默地**继续用旧账号+旧口令认证，而界面显示的是新账号。
  ///
  /// ## 判据（三个事实，不引入新的全局状态机）
  ///
  /// * **本次带了口令** ⇒ 这是一份完整的新凭据 ⇒ 照走（改账号 / 改口令都允许）；
  /// * **口令为空 + 账号与已存凭据一致 + 已存凭据确实有口令** ⇒ 沿用现有凭据。
  ///   这是快捷连接（Ctrl+Space / 托盘 / 首页）的正常路径：§八 在认证成功后
  ///   就把内存里的明文口令清掉了，所以"输入框为空"**不等于**"机器上没有有效凭据"；
  /// * **其余**（账号变了 / 根本没有可用凭据 / 读凭据库失败）⇒ **停下**，
  ///   让用户重新输入口令 —— 宁可明确要求重输，也不拿一份对不上号的旧凭据去认证。
  ///
  /// 返回 `null` = 可以继续；返回字符串 = **可直接显示**的失败原因
  /// （不含任何内部安全细节：不出现凭据库 / DPAPI / 口令本身）。
  Future<String?> _checkCredentialIntegrity(Credential credential) async {
    if (credential.password.isNotEmpty) return null; // 完整的新凭据

    const needPassword = '账号已修改，请重新输入密码';
    final StoredCredential? stored;
    try {
      stored = await credentialStore?.read(CredentialStore.loginTarget);
    } catch (_) {
      // ⚠ 读凭据库失败 = **不知道有没有可用凭据** ⇒ 按"没有"处理（安全方向）
      return needPassword;
    }
    if (stored == null || stored.password.isEmpty) {
      return '请重新输入密码（本机没有可用的已保存凭据）';
    }
    if (stored.account.trim() != credential.account.trim()) {
      return needPassword; // 账号变了却没有新口令 ⇒ 绝不拿旧口令凑一对
    }
    return null;
  }

  /// 认证**之前**把凭据写进系统凭据库（后端从那里读）—— 2026-10-05 硬化。
  ///
  /// 返回 `null` = 成功，或"没有可写的存储"（单测 / 预览 / 只改账号没填口令）；
  /// 返回字符串 = 失败原因，调用方**不得继续认证**。
  ///
  /// 明文口令只在这个方法里出现；调用方在它返回后立即丢弃（长期状态只留账号）。
  /// 日志只写 §18 允许的固定句式，**绝不**拼账号或口令。
  Future<String?> _saveCredentialBeforeLogin(Credential credential) async {
    final store = credentialStore;
    if (store == null || credential.password.isEmpty) return null;
    try {
      final ok = await store.save(
        CredentialStore.loginTarget,
        account: credential.account,
        password: credential.password,
      );
      if (!ok) return '系统凭据库未接受写入（CredWrite 失败）';
      _notifyLog(LogLevel.info, 'Credentials updated');
      return null;
    } catch (e) {
      // ⚠ 只带异常**类型**：异常 message 里可能带内容
      return '凭据库异常：${e.runtimeType}';
    }
  }

  /// **GAP-1**：把"当前写入方"（刚写进 Windows 凭据库的那份口令）刷进后端的
  /// **权威位置**（`config.json` 的 `password_dpapi`）。
  ///
  /// 返回 `null` = 成功 / **没接后端**（测试、预览：跳过，行为与改造前逐字一致）；
  /// 返回字符串 = 失败原因，调用方**不得继续认证**。
  ///
  /// 明文口令**不经过这里** —— 这条命令不收口令参数：后端自己从凭据库读、
  /// 自己用 DPAPI 加密、自己在 `update_conf()` 里原子写 config + `.bak` +
  /// DB 镜像 + 跨进程锁。界面只认退出码，**不解析 stdout**。
  Future<String?> _syncCredentialToAuthority() async {
    final sync = credentialAuthoritySync;
    if (sync == null) return null;
    try {
      return await sync.syncToAuthority();
    } catch (e) {
      // ⚠ 只带异常**类型**：异常 message 里可能带内容
      return '后端凭据写入异常：${e.runtimeType}';
    }
  }

  @override
  void dispose() {
    _disposed = true; // 先立旗：之后落地的后台任务不再通知 UI、不再排新定时器
    if (settingsRepository != null) {
      CloseBehavior.instance.removeListener(_onCloseBehaviorChanged);
    }
    // 生命周期终点：补齐挂起的防抖写入（同退出兜底），随后释放计时器
    flushSettingsSync();
    _latencyTimer?.cancel();
    _statusTimer?.cancel(); // 停掉后端轮询，避免退出后还有定时请求
    super.dispose();
  }
}
