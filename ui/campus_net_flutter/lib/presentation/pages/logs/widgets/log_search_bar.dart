import 'package:flutter/material.dart';

import '../../../../design/colors.dart';
import '../../../../design/radius.dart';
import '../../../../design/spacing.dart';
import '../../../../design/typography.dart';
import '../../../widgets/app_tooltip.dart';

/// 日志搜索 Command Bar（Raycast Console 风格）。
///
/// 支持 Ctrl+K 聚焦（由页面 Shortcuts 请求 [focusNode]）。
///
/// 【重构 v2.6.3】原实现把放大镜 / hint / `Ctrl+K` 全部交给
/// `InputDecoration.prefixIcon/suffixIcon`，实测在 Release 下**前缀图标与
/// hint 不渲染、`Ctrl+K` 徽标被挤到输入框正中**。现改为显式布局：
/// `Row(放大镜 · Expanded(TextField) · 清除/Ctrl+K)`，
/// 视觉与命中区不再依赖装饰器的图标槽位。
class LogSearchBar extends StatelessWidget {
  final TextEditingController controller;
  final FocusNode focusNode;
  final ValueChanged<String> onChanged;
  final VoidCallback onClear;
  final bool hasQuery;

  const LogSearchBar({
    super.key,
    required this.controller,
    required this.focusNode,
    required this.onChanged,
    required this.onClear,
    required this.hasQuery,
  });

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;

    return SizedBox(
      height: AppSpacing.commandBarHeight,
      child: DecoratedBox(
        decoration: BoxDecoration(
          color: scheme.surfaceContainerHighest,
          borderRadius: BorderRadius.circular(AppRadius.md),
          border: Border.all(color: scheme.outline),
        ),
        child: Row(
          children: [
            const SizedBox(width: AppSpacing.md),
            Icon(
              Icons.search,
              size: 15,
              color: scheme.onSurface.withValues(alpha: 0.55),
            ),
            const SizedBox(width: AppSpacing.sm),

            /* ---------- 输入 ---------- */
            Expanded(
              child: TextField(
                controller: controller,
                focusNode: focusNode,
                onChanged: onChanged,
                cursorColor: scheme.primary,
                style: const TextStyle(fontSize: AppTypography.label),
                decoration: const InputDecoration(
                  isDense: true,
                  filled: false,
                  border: InputBorder.none,
                  enabledBorder: InputBorder.none,
                  focusedBorder: InputBorder.none,
                  contentPadding: EdgeInsets.zero,
                  hintText: '搜索日志',
                  hintStyle: TextStyle(
                    fontSize: AppTypography.label,
                    color: AppColors.textTertiaryDark,
                  ),
                ),
              ),
            ),
            const SizedBox(width: AppSpacing.sm),

            /* ---------- 尾部：清除（有输入） / Ctrl+K 提示 ---------- */
            if (hasQuery)
              AppTooltip(
                message: '清除搜索',
                child: MouseRegion(
                  cursor: SystemMouseCursors.click,
                  child: GestureDetector(
                    behavior: HitTestBehavior.opaque,
                    onTap: onClear,
                    child: SizedBox(
                      width: 28,
                      height: 28,
                      child: Center(
                        child: Icon(
                          Icons.close,
                          size: 15,
                          color: scheme.onSurface.withValues(alpha: 0.7),
                        ),
                      ),
                    ),
                  ),
                ),
              )
            else
              Container(
                alignment: Alignment.center,
                padding: const EdgeInsets.symmetric(
                  horizontal: AppSpacing.sm,
                  vertical: AppSpacing.xxs,
                ),
                decoration: BoxDecoration(
                  color: scheme.onSurface.withValues(alpha: AppColors.hoverAlpha),
                  borderRadius: BorderRadius.circular(AppRadius.sm),
                  border: Border.all(color: scheme.outline),
                ),
                child: Text(
                  'Ctrl+K',
                  style: AppTypography.mono(
                    size: AppTypography.micro,
                    color: scheme.onSurface.withValues(alpha: 0.55),
                  ),
                ),
              ),
            const SizedBox(width: AppSpacing.md),
          ],
        ),
      ),
    );
  }
}
