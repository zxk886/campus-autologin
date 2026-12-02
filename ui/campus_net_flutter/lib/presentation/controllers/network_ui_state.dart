import 'package:flutter/material.dart';

import '../../core/models/connection_status.dart';
import '../../design/colors.dart';

/// UI 层的网络状态（v2.6.2 §21）。
///
/// **与业务状态解耦**：业务枚举 `ConnectionStatus` 保持 4 态不动
/// （disconnected / connecting / connected / error），UI 需要的
/// 「Checking network」由 [NetworkUiStateResolver] 结合操作上下文推导，
/// 不污染 `core`。
enum NetworkUiState { detecting, disconnected, connecting, connected, error }

/// 后端**没有**该能力时的统一文案（首页主按钮 / 连接页断开按钮共用一份）。
///
/// 之所以做成常量：这三处（首页、连接页、托盘）必须说同一句话，
/// 否则用户会在不同页面看到不同的"不支持"表述。
const String kNotSupportedLabel = 'Not supported';

/// 一个状态的完整 UI 表达。
///
/// 【清理 v2.6.3】原来还带 `title` / `icon` 两个字段：
/// - `title`（Disconnected / Connected …）在首页状态大字与状态球移除后只剩
///   托盘状态行一个消费者，且是英文，与托盘菜单中文文案混排；
/// - `icon`（wifi / sync / wifi_off / error）自状态球整层移除后**全库 0 引用**。
/// 现改为：[subtitle] 承担首页唯一状态行；[trayLabel] 承担托盘/system 表面
/// 的本地化短标签；其余表达由 [color] / [actionLabel] / [busy] 负责。
@immutable
class NetworkUiCopy {
  final NetworkUiState state;

  /// 状态行 / 副标题（首页唯一状态锚点；Error 时为具体失败原因）
  final String subtitle;

  /// 状态色（状态行颜色；勿用于大面积填充）
  final Color color;

  /// 主按钮文案
  final String actionLabel;

  /// 主按钮是否为加载态
  final bool busy;

  /// 托盘 / 系统表面的短状态标签（中文，与托盘菜单语言一致）
  final String trayLabel;

  const NetworkUiCopy({
    required this.state,
    required this.subtitle,
    required this.color,
    required this.actionLabel,
    required this.busy,
    required this.trayLabel,
  });
}

/// 后端「守望阶段」（`watch.watch_phase`）的取值。
///
/// **唯一真相在后端** `src/core/constants.py` 的 `PHASE_*`（守望每 15 秒把当前
/// 阶段写进 state.json 的心跳）。这里只是 UI 侧的**解读表**，不改后端语义，
/// 也不新增后端字段。
abstract final class BackendWatchPhase {
  static const String starting = 'STARTING';
  static const String networkUnknown = 'NETWORK_UNKNOWN';
  static const String notCampus = 'NOT_CAMPUS';
  static const String online = 'ONLINE';
  static const String offline = 'OFFLINE';
  static const String waitingBackoff = 'WAITING_BACKOFF';
  static const String authenticating = 'AUTHENTICATING';
  static const String success = 'SUCCESS';
  static const String unconfirmed = 'UNCONFIRMED';
  static const String failed = 'FAILED';

  /// 认证**正在进行**（后台 worker 在跑；`STARTING` 是守望刚起、启动检查/认证
  /// 正在跑的那几秒）⇒ 真实的过渡态。
  static const Set<String> transitional = {authenticating, starting};

  /// 守望的最近一次结果**不是成功** ⇒ 有反证，不得再显示"已连接"。
  ///
  /// `WAITING_BACKOFF` 的语义（`watch_manager.py::_backoff_reason` + `_watch_phase`）：
  /// 本轮**本该认证**但上一次尝试留下的 `next_attempt_at` 未到点 —— 也就是
  /// 「上一次尝试没成功 + 正在等下一次自动尝试」。它优先于
  /// `last_result ∈ {online, login-ok} → ONLINE`，所以"在等退避"永远不等于"在线"。
  static const Set<String> notConnected = {
    waitingBackoff,
    notCampus,
    networkUnknown,
    offline,
    failed,
    unconfirmed,
  };
}

/// 把「业务状态 + 操作上下文」解析为唯一的 UI 表达。
///
/// 所有页面（首页 / 连接页 / 侧栏 Tooltip / 托盘）都从这里取文案，
/// 避免各页各写一套状态逻辑。
class NetworkUiStateResolver {
  const NetworkUiStateResolver._();

  /// **后端证据 → 业务状态**的唯一判定点（GAP-03）。
  ///
  /// 调用方只传证据，不做任何自己的判断（§十一：不要在 Dashboard / Sidebar /
  /// Controller / Tray 分别判断）。判定表（优先级从上到下）：
  ///
  /// | online | 守望 | 阶段 | → |
  /// |---|---|---|---|
  /// | `true`  | * | * | connected（**本轮真的探测到公网可达** —— 唯一能断言已连接的证据）|
  /// | `false` | * | * | disconnected（本轮真的探测到不可达）|
  /// | `null`  | 未跑 / 心跳过期 | * | 保持已知结论（无当下证据）|
  /// | `null`  | 在跑且新鲜 | AUTHENTICATING / STARTING | connecting（过渡态）|
  /// | `null`  | 在跑且新鲜 | WAITING_BACKOFF / NOT_CAMPUS / NETWORK_UNKNOWN / OFFLINE / FAILED / UNCONFIRMED | disconnected（**有反证**）|
  /// | `null`  | 在跑且新鲜 | SUCCESS / ONLINE / 空 / 未知 | 保持已知结论（历史结果不是证据）|
  ///
  /// 三条纪律：
  /// 1. `online == null` **不是 offline**：后端浅探测（`?deep=0`）下这个键
  ///    **恒为 null**，语义是"本轮没做网络探测"（`status_manager._collect_network`
  ///    的 deep=0 分支，注释写明"未测量"）。所以它**既不能强转 false**（会把
  ///    健康会话每 10 秒判成断线），**也不能无条件保留上一次 connected**
  ///    （那正是 GAP-03 的状态滞后）—— 必须看**当下的守望证据**。
  /// 2. **只有测量能上调**：`watch_phase` 是 state 里的**历史记录**，
  ///    `SUCCESS/ONLINE` 都不足以断言"现在在线"（§三：不接受"上一次成功状态"）。
  ///    它们只用于**收尾过渡态**（认证中 → 已连接），否则一律保持已知结论。
  /// 3. **`error` 态不归阶段推断管**：登录失败 / 后端答错这类 error 由
  ///    **测量证据**或下一次认证结果改写；守望阶段的推断把它抹掉，就等于
  ///    把用户刚看到的失败原因从界面上拿走（实测：登录失败后控制器立刻
  ///    浅探测一次，浅探测 online=null ⇒ 会被"未连接"顶掉）。
  ///
  /// [current] 当前业务状态；[lastMeasured] 最近一次**测量**得出的结论
  /// （`_online == true → connected`，否则 disconnected）。后者只在"撤回过渡态"时
  /// 用得上：`connecting` 是我们按阶段设的，阶段消失了就不该继续停在那儿。
  static ConnectionStatus statusFromBackend({
    required bool? online,
    required bool watchRunning,
    required bool watchStale,
    required String watchPhase,
    required ConnectionStatus current,
    required ConnectionStatus lastMeasured,
  }) {
    // ① 本轮真的测了 —— 只有它能断言"已连接"。
    if (online == true) return ConnectionStatus.connected;
    if (online == false) return ConnectionStatus.disconnected;

    // ② 本轮未测：守住 error（纪律 3）。
    if (current == ConnectionStatus.error) return ConnectionStatus.error;

    // ③ 没有**当下**的守望证据（没在跑 / 心跳过期 → 阶段不是现在的）⇒ 不改结论。
    if (!watchRunning || watchStale) return _carry(current, lastMeasured);

    if (BackendWatchPhase.transitional.contains(watchPhase)) {
      return ConnectionStatus.connecting;
    }
    if (BackendWatchPhase.notConnected.contains(watchPhase)) {
      return ConnectionStatus.disconnected;
    }
    // 其余（`SUCCESS` / `ONLINE` / 空串 / 未知值）= **没有新证据**：
    // `SUCCESS`/`ONLINE` 是 state 里的**历史结果**（"最近一次成功/在线"，
    // 可能是一小时前的结论）—— 抬成 connected 就是 §三 禁止的
    // "拿上一次成功状态当现状"；它们也不构成反证。所以只做 carry。
    return _carry(current, lastMeasured);
  }

  /// "没有新证据时保持什么"：过渡态是我们自己按阶段设的 ⇒ 阶段没了就回到
  /// 最近一次**测量**的结论；其余状态（含 error）原样保留。
  static ConnectionStatus _carry(
    ConnectionStatus current,
    ConnectionStatus lastMeasured,
  ) =>
      current == ConnectionStatus.connecting ? lastMeasured : current;

  static NetworkUiCopy resolve(
    ConnectionStatus status, {
    bool isDetecting = false,
    String networkName = '',
    String? errorMessage,
    bool disconnectSupported = true,
  }) {
    final state = switch (status) {
      ConnectionStatus.connected => NetworkUiState.connected,
      ConnectionStatus.connecting => NetworkUiState.connecting,
      ConnectionStatus.error => NetworkUiState.error,
      // 「检测中」只存在于 UI 层：业务仍是 disconnected
      ConnectionStatus.disconnected =>
        isDetecting ? NetworkUiState.detecting : NetworkUiState.disconnected,
    };

    return switch (state) {
      NetworkUiState.detecting => NetworkUiCopy(
          state: state,
          subtitle: 'Detecting campus network…',
          color: AppColors.primary,
          actionLabel: 'Checking…',
          busy: true,
          trayLabel: '正在检测网络…',
        ),
      NetworkUiState.disconnected => NetworkUiCopy(
          state: state,
          subtitle: 'No campus network',
          color: AppColors.textSecondaryDark,
          actionLabel: 'Connect',
          busy: false,
          trayLabel: '未连接',
        ),
      NetworkUiState.connecting => NetworkUiCopy(
          state: state,
          subtitle: 'Authenticating…',
          color: AppColors.primary,
          actionLabel: 'Connecting…',
          busy: true,
          trayLabel: '连接中…',
        ),
      NetworkUiState.connected => NetworkUiCopy(
          state: state,
          subtitle: networkName.trim().isEmpty ? 'Campus WiFi' : networkName,
          color: AppColors.success,
          // Phase 1B：后端没有断开端点时**不假装能断开** —— 文案如实写 Not supported，
          // 按钮同时置灰（见 PrimaryActionButton.disconnectEnabled）。
          actionLabel: disconnectSupported ? 'Disconnect' : kNotSupportedLabel,
          busy: false,
          trayLabel: '已连接',
        ),
      NetworkUiState.error => NetworkUiCopy(
          state: state,
          subtitle:
              (errorMessage == null || errorMessage.trim().isEmpty)
                  ? 'Authentication failed'
                  : errorMessage,
          color: AppColors.error,
          actionLabel: 'Retry',
          busy: false,
          trayLabel: '连接失败',
        ),
    };
  }
}
