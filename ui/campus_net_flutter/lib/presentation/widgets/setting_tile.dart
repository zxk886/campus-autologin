import 'package:flutter/material.dart';

import '../../design/colors.dart';
import '../../design/interactions/hover.dart';
import '../../design/radius.dart';
import '../../design/spacing.dart';
import '../../design/typography.dart';

/// 统一设置行组件（56 高）。
///
/// 结构：
/// ```
/// 标题
/// 描述                       [控件]
/// ```
/// 所有设置项统一使用它（开关 / 下拉 / 滑块 / 分段按钮都塞入 [trailing]），
/// Hover 与时长统一走 [AppHover] / [AppMicroMotion]。
class SettingTile extends StatelessWidget {
  final String title;

  /// 描述（弱化辅助文字）
  final String? subtitle;

  /// 右侧控件槽位
  final Widget? trailing;

  /// 整行点击回调
  final VoidCallback? onTap;

  const SettingTile({
    super.key,
    required this.title,
    this.subtitle,
    this.trailing,
    this.onTap,
  });

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final interactive = onTap != null;

    return AppHover(
      onTap: onTap,
      enabled: interactive,
      radius: AppRadius.md,
      hoverColor: interactive
          ? scheme.onSurface.withValues(alpha: AppColors.hoverAlpha)
          : null,
      child: SizedBox(
        height: AppSpacing.tileHeight,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: AppSpacing.lg),
          child: Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisAlignment: MainAxisAlignment.center,
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    // 【Fix #8-4】固定 56 高 + 宽 trailing（如 240 宽输入框、
                    // 分段按钮）会把标题/描述压窄导致换行后被裁切；
                    // 统一单行省略，避免出现「半行字」。
                    Text(
                      title,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(fontSize: AppTypography.body),
                    ),
                    if (subtitle != null) ...[
                      const SizedBox(height: 2),
                      Text(
                        subtitle!,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          fontSize: AppTypography.caption,
                          color: scheme.onSurface.withValues(alpha: 0.6),
                        ),
                      ),
                    ],
                  ],
                ),
              ),
              if (trailing != null) ...[
                const SizedBox(width: AppSpacing.md),
                trailing!,
              ],
            ],
          ),
        ),
      ),
    );
  }
}
