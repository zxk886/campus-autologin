import 'package:flutter/material.dart';

import '../../../../design/colors.dart';
import '../../../../design/motion.dart';
import '../../../../design/radius.dart';
import '../../../../design/spacing.dart';
import '../../../../design/typography.dart';

/// 开关行（macOS / Windows 设置风格，无 Card 包裹，带 Hover 反馈）。
class PreferenceToggleRow extends StatefulWidget {
  final String title;
  final bool value;
  final ValueChanged<bool> onChanged;

  /// 文字对比度（0–1，来自 设置 → 外观）
  final double contrast;

  const PreferenceToggleRow({
    super.key,
    required this.title,
    required this.value,
    required this.onChanged,
    this.contrast = 0.65,
  });

  @override
  State<PreferenceToggleRow> createState() => _PreferenceToggleRowState();
}

class _PreferenceToggleRowState extends State<PreferenceToggleRow> {
  bool _hover = false;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;

    return MouseRegion(
      onEnter: (_) => setState(() => _hover = true),
      onExit: (_) => setState(() => _hover = false),
      cursor: SystemMouseCursors.click,
      child: AnimatedContainer(
        duration: AppMotion.fast,
        decoration: BoxDecoration(
          color: _hover
              ? scheme.onSurface.withValues(alpha: AppColors.hoverAlpha)
              : Colors.transparent,
          borderRadius: BorderRadius.circular(AppRadius.sm),
        ),
        padding: const EdgeInsets.symmetric(
          horizontal: AppSpacing.sm,
          vertical: AppSpacing.xs,
        ),
        child: Row(
          children: [
            Expanded(
              child: Text(
                widget.title,
                style: TextStyle(
                  fontSize: AppTypography.body,
                  color: scheme.onSurface.withValues(
                    alpha: AppTypography.alphaFor(widget.contrast, min: 0.7, max: 1.0),
                  ),
                  shadows: AppTypography.shadowFor(widget.contrast),
                ),
              ),
            ),
            Switch(
              value: widget.value,
              onChanged: widget.onChanged,
              materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
            ),
          ],
        ),
      ),
    );
  }
}

/// 只读信息行（标题 + 等宽数值）。
class PreferenceInfoRow extends StatelessWidget {
  final String title;
  final String value;

  /// 文字对比度（0–1，来自 设置 → 外观）
  final double contrast;

  const PreferenceInfoRow({
    super.key,
    required this.title,
    required this.value,
    this.contrast = 0.65,
  });

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final shadow = AppTypography.shadowFor(contrast);

    return Padding(
      padding: const EdgeInsets.symmetric(vertical: AppSpacing.xs),
      // 【压力测试驱动修复】原为 `Text + Spacer + Text`：字体偏宽或数值较长时
      // 会横向溢出。改为「标题固定 + 数值 Expanded 右对齐」——
      // 正常字体下视觉完全一致（数值仍贴右），但数值过长时自动省略。
      child: Row(
        children: [
          Text(
            title,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(
              fontSize: AppTypography.body,
              color: scheme.onSurface.withValues(
                alpha: AppTypography.alphaFor(contrast, min: 0.7, max: 1.0),
              ),
              shadows: shadow,
            ),
          ),
          const SizedBox(width: AppSpacing.md),
          Expanded(
            child: Text(
              value,
              textAlign: TextAlign.right,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: AppTypography.mono(
                size: AppTypography.body,
                color: scheme.onSurface.withValues(
                  alpha: AppTypography.alphaFor(contrast, min: 0.8, max: 1.0),
                ),
                shadows: shadow,
              ),
            ),
          ),
        ],
      ),
    );
  }
}
