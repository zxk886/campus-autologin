import 'package:flutter/material.dart';

import '../../../../core/models/log_entry.dart';
import '../../../../design/colors.dart';
import '../../../../design/spacing.dart';
import '../../../../design/typography.dart';

/// 单条日志项（含时间轴：左侧圆点 + 细线连接）。
class LogListItem extends StatelessWidget {
  final LogEntry entry;

  const LogListItem(this.entry, {super.key});

  Color _levelColor(LogLevel level) {
    switch (level) {
      case LogLevel.success:
        return AppColors.success;
      case LogLevel.error:
        return AppColors.error;
      case LogLevel.warning:
        return AppColors.warning;
      // INFO 保持普通文本观感，仅用弱化灰，不高亮
      case LogLevel.info:
        return AppColors.textSecondaryDark;
    }
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final color = _levelColor(entry.level);

    return IntrinsicHeight(
      child: Padding(
        padding: const EdgeInsets.only(bottom: AppSpacing.md),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            /* ---------- 时间轴：圆点 + 细线 ---------- */
            SizedBox(
              width: 14,
              child: Column(
                children: [
                  const SizedBox(height: 5),
                  Container(
                    width: 6,
                    height: 6,
                    decoration: BoxDecoration(
                      color: color,
                      shape: BoxShape.circle,
                    ),
                  ),
                  Expanded(
                    child: Container(
                      width: 1,
                      color: scheme.outline,
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(width: AppSpacing.sm),

            /* ---------- 内容 ---------- */
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  RichText(
                    text: TextSpan(
                      children: [
                        TextSpan(
                          text: '${entry.formattedTime}  ',
                          style: AppTypography.mono(
                            size: AppTypography.caption,
                            color: AppColors.textTertiaryDark,
                          ),
                        ),
                        TextSpan(
                          text: entry.level.name.toUpperCase(),
                          style: AppTypography.mono(
                            size: AppTypography.caption,
                            color: color,
                            weight: FontWeight.w700,
                          ),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: 4),
                  SelectableText(
                    entry.message,
                    style: AppTypography.mono(
                      size: AppTypography.label,
                      color: AppColors.terminalForeground,
                      weight: FontWeight.w400,
                      height: 1.5,
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
