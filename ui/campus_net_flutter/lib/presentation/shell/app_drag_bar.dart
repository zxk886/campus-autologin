import 'package:flutter/material.dart';
import 'package:window_manager/window_manager.dart';

import '../../design/colors.dart';
import '../../design/motion.dart';
import '../../design/spacing.dart';
import '../../design/typography.dart';
import '../widgets/app_tooltip.dart';
import '../widgets/kai_logo.dart';

/// 自绘标题栏：两段式布局。
///
/// ```
/// 左：Logo + Campus Link / Personal Edition        右：最小化 / 关闭
/// ```
/// **标题栏不再显示页面标题**（页面自身已表达当前所在位置，避免重复与视觉噪音）。
/// 窗口固定（无最大化）；关闭按钮 Hover 为 Windows 红色危险态。
class AppDragBar extends StatelessWidget {
  const AppDragBar({super.key});

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;

    return Container(
      height: AppSpacing.titleBarHeight,
      decoration: BoxDecoration(
        border: Border(
          bottom: BorderSide(color: scheme.outline, width: 1),
        ),
      ),
      child: GestureDetector(
        behavior: HitTestBehavior.translucent,
        onPanStart: (_) => windowManager.startDragging(),
        child: Row(
          children: [
            /* ---------- 左：品牌 ---------- */
            const SizedBox(width: AppSpacing.md),
            const KaiLogo(size: 30),
            const SizedBox(width: AppSpacing.md),
            Column(
              mainAxisAlignment: MainAxisAlignment.center,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Campus Link',
                  style: TextStyle(
                    fontSize: AppTypography.label,
                    fontWeight: FontWeight.w600,
                    color: scheme.onSurface.withValues(alpha: 0.9),
                  ),
                ),
                Text(
                  // v2.6.1：标题栏固定品牌文案，不显示用户昵称
                  'Personal Edition',
                  style: TextStyle(
                    fontSize: AppTypography.nano,
                    color: scheme.secondary.withValues(alpha: 0.85),
                  ),
                ),
              ],
            ),
            const SizedBox(width: AppSpacing.md),

            // 中间留空（不再显示页面标题），窗口按钮靠右
            const Spacer(),

            /* ---------- 右：窗口控制（应用固定深色，无主题切换） ---------- */
            _WindowButton(
              tooltip: '最小化',
              onPressed: () => windowManager.minimize(),
            ),
            _WindowButton(
              tooltip: '关闭',
              onPressed: () => windowManager.close(),
              danger: true,
            ),
          ],
        ),
      ),
    );
  }
}

/// Windows 风格窗口按钮（最小化 / 关闭）。
///
/// 【清理】不再传入 `IconData`：图标在 build 内以**常量分支**构造，
/// 否则非 const `IconData` 会导致 MaterialIcons 无法 tree-shake。
class _WindowButton extends StatefulWidget {
  final String tooltip;
  final VoidCallback onPressed;

  /// true = 关闭按钮（危险态 + close 图标），false = 最小化
  final bool danger;

  const _WindowButton({
    required this.tooltip,
    required this.onPressed,
    this.danger = false,
  });

  @override
  State<_WindowButton> createState() => _WindowButtonState();
}

class _WindowButtonState extends State<_WindowButton> {
  bool _hover = false;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    // 常规按钮 Hover 用 surfaceVariant；关闭按钮 Hover 用 error 底色
    final hoverBg =
        widget.danger ? AppColors.error : scheme.surfaceContainerHighest;
    final fg = widget.danger && _hover
        ? Colors.white
        : scheme.onSurface.withValues(alpha: _hover ? 0.9 : 0.7);

    return SizedBox(
      width: 45,
      height: AppSpacing.titleBarHeight,
      child: AppTooltip(
        message: widget.tooltip,
        child: MouseRegion(
          onEnter: (_) => setState(() => _hover = true),
          onExit: (_) => setState(() => _hover = false),
          cursor: SystemMouseCursors.click,
          child: GestureDetector(
            behavior: HitTestBehavior.opaque,
            onTap: widget.onPressed,
            child: AnimatedContainer(
              duration: AppMotion.fast,
              color: _hover ? hoverBg : Colors.transparent,
              // 常量 IconData 分支（保证图标字体可被裁剪）
              child: widget.danger
                  ? Icon(Icons.close, size: 15, color: fg)
                  : Icon(Icons.remove, size: 15, color: fg),
            ),
          ),
        ),
      ),
    );
  }
}
