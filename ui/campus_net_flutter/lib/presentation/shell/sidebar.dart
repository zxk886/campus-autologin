import 'dart:ui' as ui;

import 'package:flutter/material.dart';

import '../../app/navigation/app_navigation.dart';
import '../../design/colors.dart';
import '../../design/interactions/focus.dart';
import '../../design/motion.dart';
import '../../design/radius.dart';
import '../../design/spacing.dart';
import '../../design/typography.dart';
import '../widgets/app_tooltip.dart';

/// 自定义侧边栏（v2.4 精修）。
///
/// - 宽度 196px（令牌 [AppSpacing.sidebarWidth]），收缩 56
/// - 品牌区：Logo + Campus Link + 小字幕 Campus Network Assistant
/// - 导航项：38px 高、10px 圆角、左侧 2px accent indicator（Linear 风格）、140ms
/// - 底部：状态区（自动连接 / 当前网络状态）
/// - Acrylic：模糊 20 + 深灰底 + 8% 环境色叠加
class Sidebar extends StatelessWidget {
  final AppPage page;
  final ValueChanged<AppPage> onSelected;
  final bool collapsed;
  final VoidCallback onToggleCollapse;
  final bool autoConnect;
  final ValueChanged<bool> onAutoConnectChanged;
  final Map<AppPage, int> badges;

  /// Acrylic 底色不透明度（由背景亮度自适应）
  final double acrylicOpacity;

  /// 图片主色（环境色），用于玻璃轻微染色
  final Color? ambientColor;

  const Sidebar({
    super.key,
    required this.page,
    required this.onSelected,
    required this.onToggleCollapse,
    required this.autoConnect,
    required this.onAutoConnectChanged,
    this.collapsed = false,
    this.badges = const {},
    this.acrylicOpacity = 0.65,
    this.ambientColor,
  });

  @override
  Widget build(BuildContext context) {
    return ClipRect(
      child: BackdropFilter(
        filter: ui.ImageFilter.blur(sigmaX: 20, sigmaY: 20),
        child: Container(
          color: AppColors.acrylicBase.withValues(alpha: acrylicOpacity),
          child: Stack(
            children: [
              // 环境色：仅在玻璃材质上叠 8%，不改变主题色
              if (ambientColor != null)
                Positioned.fill(
                  child: ColoredBox(
                    color: ambientColor!
                        .withValues(alpha: AppColors.ambientOverlayAlpha),
                  ),
                ),
              Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  _SidebarHeader(
                    collapsed: collapsed,
                    onToggleCollapse: onToggleCollapse,
                  ),
                  ...navItems.map(
                    (item) => _SidebarItem(
                      item: item,
                      selected: item.page == page,
                      collapsed: collapsed,
                      badge: badges[item.page],
                      onTap: () => onSelected(item.page),
                    ),
                  ),
                  const Spacer(),
                  Divider(height: 1, thickness: 1,
                      color: Theme.of(context).colorScheme.outline),
                  _SidebarStatus(
                    collapsed: collapsed,
                    autoConnect: autoConnect,
                    onAutoConnectChanged: onAutoConnectChanged,
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// 侧栏顶部：仅保留「收起 / 展开」按钮。
///
/// 品牌信息（Campus Link / Personal Edition）统一在标题栏展示，避免重复。
class _SidebarHeader extends StatelessWidget {
  final bool collapsed;
  final VoidCallback onToggleCollapse;

  const _SidebarHeader({
    required this.collapsed,
    required this.onToggleCollapse,
  });

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      // 与标题栏同高（同一令牌），保证两行基线对齐
      height: AppSpacing.titleBarHeight,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: AppSpacing.md),
        child: Align(
          alignment: collapsed ? Alignment.center : Alignment.centerRight,
          child: AppTooltip(
            message: collapsed ? '展开侧边栏' : '收起侧边栏',
            child: _ChevronButton(
              collapsed: collapsed,
              onTap: onToggleCollapse,
            ),
          ),
        ),
      ),
    );
  }
}

/// 单个导航项：38px 高 + 左侧 2px accent indicator。
class _SidebarItem extends StatefulWidget {
  final NavItem item;
  final bool selected;
  final bool collapsed;
  final int? badge;
  final VoidCallback onTap;

  const _SidebarItem({
    required this.item,
    required this.selected,
    required this.collapsed,
    required this.onTap,
    this.badge,
  });

  @override
  State<_SidebarItem> createState() => _SidebarItemState();
}

class _SidebarItemState extends State<_SidebarItem> {
  bool _hover = false;

  /// 标签是否参与布局。
  ///
  /// 【§21.5】收起时标签**不能瞬间消失**：先淡出（`AppMotion.popover`，
  /// 与宽度动画 220ms 形成 ≈60ms 错位），淡出结束后再移出布局，
  /// 避免收缩过程出现硬跳。
  late bool _labelInTree = !widget.collapsed;

  @override
  void didUpdateWidget(covariant _SidebarItem oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.collapsed == widget.collapsed) return;
    if (!widget.collapsed) {
      // 展开：立刻让标签回到布局，由 AnimatedOpacity 淡入
      _labelInTree = true;
      return;
    }
    Future<void>.delayed(AppMotion.popover, () {
      if (mounted) setState(() => _labelInTree = false);
    });
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final selected = widget.selected;

    final iconColor =
        selected ? scheme.primary : scheme.onSurface.withValues(alpha: 0.72);
    final textColor =
        selected ? scheme.onSurface : scheme.onSurface.withValues(alpha: 0.72);

    // Normal 尽量透明 / Hover 轻微背景 4% / Selected primary 10%（v2.6.2 §15）
    final bg = selected
        ? scheme.primary.withValues(alpha: 0.10)
        : (_hover
            ? scheme.onSurface.withValues(alpha: AppColors.sidebarHoverAlpha)
            : Colors.transparent);

    final row = AnimatedContainer(
      duration: AppMotion.sidebar,
      height: AppSpacing.navItemHeight,
      // 【图标稳定性 §21.5】收缩 / 展开使用**同一套**水平边距与内边距，
      // 且图标一律左对齐 → 图标在两种状态下的水平位置完全一致（不再位移）。
      margin: const EdgeInsets.symmetric(
        horizontal: AppSpacing.sm,
        vertical: AppSpacing.xxs,
      ),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(AppRadius.navItem),
      ),
      child: Material(
        color: Colors.transparent,
        child: InkWell(
          borderRadius: BorderRadius.circular(AppRadius.navItem),
          onTap: widget.onTap,
          child: Row(
            children: [
              // 左侧 2px accent indicator
              AnimatedContainer(
                duration: AppMotion.sidebar,
                width: 2,
                decoration: BoxDecoration(
                  color: selected ? scheme.primary : Colors.transparent,
                  borderRadius: BorderRadius.circular(1),
                ),
              ),
              Expanded(
                child: Padding(
                  padding: const EdgeInsets.symmetric(
                    horizontal: AppSpacing.sm,
                  ),
                  child: Row(
                    children: [
                      Badge.count(
                        count: widget.badge ?? 0,
                        isLabelVisible: (widget.badge ?? 0) > 0,
                        // 日志条数是**信息**不是错误：默认的 error 红会误导
                        backgroundColor: scheme.primary,
                        textColor: scheme.onPrimary,
                        child: _navIcon(widget.item.page, iconColor),
                      ),
                      if (_labelInTree) ...[
                        const SizedBox(width: AppSpacing.md),
                        Expanded(
                          child: AnimatedOpacity(
                            opacity: widget.collapsed ? 0 : 1,
                            duration: AppMotion.popover,
                            curve: AppMotion.quick,
                            child: Text(
                              widget.item.label,
                              style: TextStyle(
                                fontSize: AppTypography.label,
                                fontWeight: selected
                                    ? FontWeight.w600
                                    : FontWeight.w400,
                                color: textColor,
                              ),
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );

    return MouseRegion(
      onEnter: (_) => setState(() => _hover = true),
      onExit: (_) => setState(() => _hover = false),
      cursor: SystemMouseCursors.click,
      child: widget.collapsed
          ? AppTooltip(message: widget.item.label, child: row)
          : row,
    );
  }
}

/// 底部区域：**仅**自动连接开关（v2.6.2 §16 —— 侧边栏是导航，不是 Dashboard）。
class _SidebarStatus extends StatelessWidget {
  final bool collapsed;
  final bool autoConnect;
  final ValueChanged<bool> onAutoConnectChanged;

  const _SidebarStatus({
    required this.collapsed,
    required this.autoConnect,
    required this.onAutoConnectChanged,
  });

  @override
  Widget build(BuildContext context) {
    if (collapsed) {
      // 【Fix #7】收缩态下圆点必须**可点击**：侧栏默认收缩，
      // 若此处只画一个静态圆点，用户不展开就无法切换自动连接（交互缺失）。
      return Padding(
        padding: const EdgeInsets.symmetric(vertical: AppSpacing.sm),
        child: Center(
          child: AppTooltip(
            message: autoConnect
                ? '自动连接已开启（点击关闭）'
                : '自动连接已关闭（点击开启）',
            child: MouseRegion(
              cursor: SystemMouseCursors.click,
              // 【键盘可达】收缩态自动连接圆点同样接入 AppFocus
              child: AppFocus(
                onTap: () => onAutoConnectChanged(!autoConnect),
                radius: AppRadius.sm,
                child: SizedBox(
                  // 与导航项同高的命中区，避免 10px 圆点难以点中
                  width: AppSpacing.navItemHeight,
                  height: AppSpacing.navItemHeight,
                  child: Center(
                    child: Icon(
                      Icons.circle,
                      size: 10,
                      color: autoConnect
                          ? Theme.of(context).colorScheme.primary
                          : AppColors.textTertiaryDark,
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
      );
    }

    return Padding(
      padding: const EdgeInsets.symmetric(
        horizontal: AppSpacing.lg,
        vertical: AppSpacing.md,
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(Icons.circle,
                  size: 8,
                  color: autoConnect
                      ? Theme.of(context).colorScheme.primary
                      : AppColors.textTertiaryDark),
              const SizedBox(width: AppSpacing.sm),
              const Expanded(
                child: Text('自动连接',
                    style: TextStyle(fontSize: AppTypography.label)),
              ),
              Switch(
                value: autoConnect,
                onChanged: onAutoConnectChanged,
                materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
              ),
            ],
          ),
        ],
      ),
    );
  }
}

/// 侧栏导航图标：显式常量分支。
///
/// 【清理】不可写成 `Icon(item.icon)`（非 const `IconData`），
/// 否则 Flutter 会放弃 MaterialIcons 的 tree-shaking（保留完整 ≈1.6MB 字体）。
Widget _navIcon(AppPage page, Color color) {
  switch (page) {
    case AppPage.dashboard:
      return Icon(Icons.wifi_outlined, size: 19, color: color);
    case AppPage.connection:
      return Icon(Icons.sync_outlined, size: 19, color: color);
    case AppPage.logs:
      return Icon(Icons.list_alt_outlined, size: 19, color: color);
    case AppPage.history:
      return Icon(Icons.history_outlined, size: 19, color: color);
    case AppPage.devices:
      return Icon(Icons.lan_outlined, size: 19, color: color);
    case AppPage.settings:
      return Icon(Icons.settings_outlined, size: 19, color: color);
  }
}

/// 侧栏收缩 / 展开按钮（带 Hover 背景）。
///
/// 【清理】图标改为常量分支构造，保证图标字体可被裁剪。
class _ChevronButton extends StatefulWidget {
  final bool collapsed;
  final VoidCallback onTap;

  const _ChevronButton({
    required this.collapsed,
    required this.onTap,
  });

  @override
  State<_ChevronButton> createState() => _ChevronButtonState();
}

class _ChevronButtonState extends State<_ChevronButton> {
  bool _hover = false;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return MouseRegion(
      onEnter: (_) => setState(() => _hover = true),
      onExit: (_) => setState(() => _hover = false),
      cursor: SystemMouseCursors.click,
      // 【键盘可达】折叠按钮原本是裸 GestureDetector（Tab 无法聚焦）；
      // 改走统一的 AppFocus（Tab 聚焦 + Enter 触发 + 令牌化焦点环）。
      child: AppFocus(
        onTap: widget.onTap,
        radius: AppRadius.sm,
        child: AnimatedContainer(
          duration: AppMotion.fast,
          width: 28,
          height: 28,
          decoration: BoxDecoration(
            color: _hover
                ? scheme.onSurface.withValues(alpha: AppColors.hoverAlpha)
                : Colors.transparent,
            borderRadius: BorderRadius.circular(AppRadius.sm),
          ),
          // 常量 IconData 分支（保证图标字体可被裁剪）
          child: widget.collapsed
              ? Icon(
                  Icons.chevron_right,
                  size: 18,
                  color: scheme.onSurface.withValues(alpha: _hover ? 0.9 : 0.7),
                )
              : Icon(
                  Icons.chevron_left,
                  size: 18,
                  color: scheme.onSurface.withValues(alpha: _hover ? 0.9 : 0.7),
                ),
        ),
      ),
    );
  }
}
