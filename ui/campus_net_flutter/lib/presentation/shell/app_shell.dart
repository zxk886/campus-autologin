import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import 'package:window_manager/window_manager.dart';

import '../../app/navigation/app_navigation.dart';
import '../../core/models/connection_status.dart';
import '../controllers/network_ui_state.dart';
import '../../design/colors.dart';
import '../../design/micro_motion.dart';
import '../../design/spacing.dart';
import '../widgets/background/background_brightness.dart';
import '../controllers/app_controller.dart';
import '../pages/dashboard/dashboard_page.dart';
import '../pages/connection/connection_page.dart';
import '../pages/logs/logs_page.dart';
import '../pages/history/history_page.dart';
import '../widgets/background/app_background.dart';
import '../pages/devices/devices_page.dart';
import '../pages/settings/settings_page.dart';
import 'app_drag_bar.dart';
import 'app_tray.dart';
import 'page_switcher.dart';
import 'quick_connect_shortcuts.dart';
import 'personal_splash.dart';
import 'sidebar.dart';
import '../../app/close_behavior.dart';

/// 主壳（MainShell）：自绘标题栏 + 自定义侧边栏 + 动画内容区。
///
/// 布局常量全部取自 [AppSpacing]，不做硬编码。
class AppShell extends StatefulWidget {
  const AppShell({super.key});

  @override
  State<AppShell> createState() => _AppShellState();
}

class _AppShellState extends State<AppShell> {
  /// 页面注册表，仅由 PageSwitcher 消费（切换后保持状态）。
  final Map<AppPage, Widget> _pages = const {
    AppPage.dashboard: DashboardPage(),
    AppPage.connection: ConnectionPage(),
    AppPage.logs: LogsPage(),
    AppPage.history: HistoryPage(),
    AppPage.devices: DevicesPage(),
    AppPage.settings: SettingsPage(),
  };

  ConnectionStatus _prevStatus = ConnectionStatus.disconnected;

  /// 已检测过亮度的背景路径（换图时重新检测）
  String? _detectedImagePath;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) context.read<AppController>().detectBackgroundEnvironment(context);
    });
    // 托盘菜单回调绑定控制器
    final controller = context.read<AppController>();
    appTray.onQuickConnect = () => _quickConnect(controller);
    appTray.onDisconnect = controller.disconnect;
    appTray.onOpenSettings = () => controller.setPage(AppPage.settings);
    // 托盘「自动连接」那一项：**按真实守望状态取反**，并走与其他两个入口
    // 同一条通道（`AppController.setAutoConnect`）—— 三处不得各存一份 bool。
    appTray.onToggleAutoConnect = controller.toggleAutoConnect;
    appTray.isAutoConnectOn = () => controller.autoConnectOn;
    // 后端没有断开端点 → 托盘那一项置灰（与首页/连接页同一判定来源）
    appTray.isDisconnectSupported = () => controller.disconnectSupported;
  }

  /// 是否正在展示「首次关闭」说明（防止重复弹窗）
  bool _closeTipVisible = false;

  @override
  Widget build(BuildContext context) {
    // 【Fix #6】必须显式监听 CloseBehavior：
    // 点击标题栏 X 时，window_manager 只调用 requestTip() 并通知监听者。
    // 若此处不监听，且此刻没有其它 notifyListeners（例如未连接、统计定时器未运行），
    // 本页不会重建 → 既不显示说明也不隐藏窗口 → 表现为「点 X 关不掉」。
    return ListenableBuilder(
      listenable: CloseBehavior.instance,
      builder: (context, _) {
        _handleCloseTipRequest();
        return _buildShell(context);
      },
    );
  }

  /// 首次关闭窗口：一次性说明（由 `main.dart` 的关闭监听触发）。
  void _handleCloseTipRequest() {
    final behavior = CloseBehavior.instance;
    if (!behavior.tipRequested || _closeTipVisible) return;
    _closeTipVisible = true;

    WidgetsBinding.instance.addPostFrameCallback((_) async {
      if (!mounted) {
        _closeTipVisible = false;
        return;
      }
      behavior.dismissTip();
      await showDialog<void>(
        context: context,
        builder: (dialogContext) => AlertDialog(
          title: const Text('Campus Link 会继续在后台运行'),
          content: const Text(
            '关闭窗口后程序仍会保持后台运行，以便自动连接校园网、定时网络检测，'
            '并可随时从系统托盘快速访问。\n\n如需完全退出，请使用托盘菜单中的「退出」，'
            '或在 设置 → 高级 中改为「直接退出」。',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(dialogContext).pop(),
              child: const Text('知道了'),
            ),
          ],
        ),
      );
      _closeTipVisible = false;
      await windowManager.hide();
    });
  }

  Widget _buildShell(BuildContext context) {
    final controller = context.watch<AppController>();

    /// 侧边栏收缩状态（用户手动切换）
    final collapsed = controller.sidebarCollapsed;

    // 状态变化时弹出 SnackBar 反馈，并同步托盘状态行
    if (controller.status != _prevStatus) {
      final prev = _prevStatus;
      _prevStatus = controller.status;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        _showStatusSnackBar(
          context,
          controller.status,
          prev,
          controller.lastError,
        );
      });
      // 托盘状态文案同样只来自统一解析器，避免多处各写一套
      // 【统一】用 trayLabel（中文，与托盘菜单语言一致），此前用英文 title
      // 会导致托盘状态行「先中文后英文」。
      final copy = NetworkUiStateResolver.resolve(
        controller.status,
        isDetecting: controller.isDetecting,
      );
      appTray.refreshMenu(
        statusLabel: copy.trayLabel,
        connected: controller.status == ConnectionStatus.connected,
      );
    }

    // 换图后重新检测亮度
    if (controller.background.imagePath != _detectedImagePath) {
      _detectedImagePath = controller.background.imagePath;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) controller.detectBackgroundEnvironment(context);
      });
    }

    // 背景作为 MainShell 最底层（图片 → 遮罩 → UI）
    // 首次关闭说明已上移到 build() 的监听分支（见 _handleCloseTipRequest）

    // 遮罩由内容区按页面绘制（见 _overlayForPage），此处不再叠加全局暗幕
    return AppBackground(
      config: controller.background,
      overlayOpacity: 0.0,
      // 启动动画由 PersonalSplash 统一负责（不再叠加窗口缩放，避免双重动画）
      child: PersonalSplash(
      child: QuickConnectShortcuts(
        onQuickConnect: () => _quickConnect(controller),
        onEscape: () => FocusManager.instance.primaryFocus?.unfocus(),
        child: Scaffold(
          backgroundColor: Colors.transparent,
          body: Column(
            children: [
              const AppDragBar(),
              Expanded(
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    AnimatedContainer(
                      duration: AppMicroMotion.page,
                      curve: AppMicroMotion.curve,
                      width: collapsed
                          ? AppSpacing.sidebarWidthCollapsed
                          : AppSpacing.sidebarWidth,
                      child: Sidebar(
                        page: controller.page,
                        onSelected: controller.setPage,
                        collapsed: collapsed,
                        onToggleCollapse: controller.toggleSidebar,
                        autoConnect: controller.autoConnectOn,
                        onAutoConnectChanged: (v) =>
                            controller.setAutoConnect(v),
                        badges: controller.logs.isNotEmpty
                            ? {AppPage.logs: controller.logs.length}
                            : const {},
                        acrylicOpacity: controller.brightnessStyle.sidebarOpacity,
                        ambientColor: controller.ambientColor,
                      ),
                    ),
                    const VerticalDivider(width: 1, thickness: 1),
                    Expanded(
                      // 内容遮罩随页面平滑过渡（避免切换时明暗跳变）
                      child: AnimatedContainer(
                        duration: AppMicroMotion.page,
                        curve: AppMicroMotion.curve,
                        color: AppColors.scrim.withValues(
                          alpha: (_overlayForPage(
                                      controller.page,
                                      controller.brightness) +
                                  controller.background.overlayOpacity)
                              .clamp(0.0, 0.45),
                        ),
                        child: PageSwitcher(
                          page: controller.page,
                          pages: _pages,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
      ),
    );
  }

  /// 页面 → 内容区遮罩强度（v2.6.1 规格第四节）。
  ///
  /// 每页有规格区间，实际值由**图片亮度**在该区间内插值：
  /// 暗图取下限（图片保持明亮），亮图取上限（保证文字可读）。
  /// ```
  /// Network Center 8%–16%    Connection 15%–22%   History 12%–20%
  /// Network        15%–22%   Settings   18%–26%   Logs    25%–35%
  /// ```
  double _overlayForPage(AppPage page, BackgroundBrightness brightness) {
    final (min, max) = switch (page) {
      AppPage.dashboard => (0.08, 0.16),
      AppPage.connection => (0.15, 0.22),
      AppPage.history => (0.12, 0.20),
      AppPage.devices => (0.15, 0.22),
      AppPage.settings => (0.18, 0.26),
      AppPage.logs => (0.25, 0.35),
    };

    final t = switch (brightness) {
      BackgroundBrightness.dark => 0.0,
      BackgroundBrightness.medium => 0.5,
      BackgroundBrightness.bright => 1.0,
    };

    return min + (max - min) * t;
  }

  /// 快速连接（Ctrl + Space / 托盘）。
  ///
  /// 【Fix #7】**只负责连接，永不主动断开**：
  /// 旧实现「已连接时执行断开」会让一个叫"快速连接"的快捷键产生
  /// 破坏性误触（误断开校园网）；`connecting` 时重复提交也无反馈。
  void _quickConnect(AppController controller) {
    if (controller.isDetecting) {
      _snack('正在检测网络，请稍候…');
      return;
    }
    if (controller.status == ConnectionStatus.connected) {
      _snack('当前已连接校园网');
      return;
    }
    if (controller.status == ConnectionStatus.connecting) {
      _snack('正在连接，请稍候…');
      return;
    }
    final credential = controller.credential;
    if (credential == null) {
      controller.setPage(AppPage.connection);
      _snack('请先在「连接管理」中配置账号与密码');
      return;
    }
    controller.connect(credential);
  }

  void _snack(String message) {
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(message),
        behavior: SnackBarBehavior.floating,
        duration: const Duration(seconds: 2),
      ),
    );
  }

  void _showStatusSnackBar(
    BuildContext context,
    ConnectionStatus status,
    ConnectionStatus prev,
    String? errorMessage,
  ) {
    // 状态判定与颜色一律来自统一解析器，AppShell 不再自写状态映射（v2.6.2 §7）
    // 【Fix】错误文案此前硬编码为「账号或密码错误」，与实际失败原因无关；
    // 现取控制器记录的 lastError（与首页/连接页同源）。
    final copy = NetworkUiStateResolver.resolve(status);
    final prevState = NetworkUiStateResolver.resolve(prev).state;

    String? message;
    if (copy.state == NetworkUiState.connected) {
      message = '校园网连接成功';
    } else if (copy.state == NetworkUiState.error) {
      message = errorMessage ?? '连接失败';
    } else if (copy.state == NetworkUiState.disconnected &&
        prevState == NetworkUiState.connected) {
      message = '已断开连接';
    }
    if (message == null) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(message),
        backgroundColor: copy.color.withValues(alpha: 0.92),
        behavior: SnackBarBehavior.floating,
        duration: const Duration(seconds: 2),
      ),
    );
  }
}
