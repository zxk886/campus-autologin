import 'package:flutter/material.dart';

import '../../../../design/spacing.dart';
import '../../../../design/typography.dart';
import '../logs_page.dart';

/// 日志等级过滤 Chips（替代 SegmentedButton，更轻量）。
class LogFilterChips extends StatelessWidget {
  final LogFilter value;
  final ValueChanged<LogFilter> onChanged;

  const LogFilterChips({
    super.key,
    required this.value,
    required this.onChanged,
  });

  @override
  Widget build(BuildContext context) {
    // 【Fix #8-3】Row → Wrap：窄窗口（侧栏展开 / 内容区变窄）时
    // 4 个 Chip 会自动换行，而不是横向溢出（RenderFlex overflow）。
    return Wrap(
      spacing: AppSpacing.sm,
      runSpacing: AppSpacing.sm,
      children: [
        _Chip(
          label: '全部',
          selected: value == LogFilter.all,
          onTap: () => onChanged(LogFilter.all),
        ),
        _Chip(
          label: 'INFO',
          selected: value == LogFilter.info,
          onTap: () => onChanged(LogFilter.info),
        ),
        _Chip(
          label: 'WARNING',
          selected: value == LogFilter.warning,
          onTap: () => onChanged(LogFilter.warning),
        ),
        _Chip(
          label: 'ERROR',
          selected: value == LogFilter.error,
          onTap: () => onChanged(LogFilter.error),
        ),
      ],
    );
  }
}

class _Chip extends StatelessWidget {
  final String label;
  final bool selected;
  final VoidCallback onTap;

  const _Chip({
    required this.label,
    required this.selected,
    required this.onTap,
  });

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;

    return FilterChip(
      label: Text(label,
          style: const TextStyle(fontSize: AppTypography.caption)),
      selected: selected,
      onSelected: (_) => onTap(),
      showCheckmark: false,
      materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
      visualDensity: VisualDensity.compact,
      backgroundColor: Colors.transparent,
      selectedColor: scheme.primary.withValues(alpha: 0.12),
      side: BorderSide(
        color: selected
            ? scheme.primary.withValues(alpha: 0.4)
            : scheme.outline,
      ),
      labelStyle: TextStyle(
        color: selected ? scheme.primary : scheme.onSurface.withValues(alpha: 0.7),
      ),
    );
  }
}
