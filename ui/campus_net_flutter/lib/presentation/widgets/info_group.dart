import 'package:flutter/material.dart';

import '../../design/radius.dart';
import '../../design/spacing.dart';
import '../../design/typography.dart';

/// 通用信息分组容器（Windows / macOS 设置风格）。
///
/// Group Header：11px、uppercase、secondary 色；
/// 容器：surfaceVariant 圆角；行间分隔线 8% 透明度。
class InfoGroup extends StatelessWidget {
  final String title;
  final List<Widget> children;

  const InfoGroup({
    super.key,
    required this.title,
    required this.children,
  });

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(
          padding: const EdgeInsets.only(left: 2, bottom: AppSpacing.sm),
          child: Text(
            title.toUpperCase(),
            style: TextStyle(
              fontSize: AppTypography.micro,
              fontWeight: FontWeight.w600,
              letterSpacing: 0.8,
              color: scheme.secondary.withValues(alpha: 0.85),
            ),
          ),
        ),
        Container(
          decoration: BoxDecoration(
            color: scheme.surfaceContainerHighest,
            borderRadius: BorderRadius.circular(AppRadius.lg),
          ),
          child: Column(children: _withDividers(context)),
        ),
      ],
    );
  }

  /// 在行之间插入弱化分隔线（8%）。
  List<Widget> _withDividers(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final result = <Widget>[];
    for (var i = 0; i < children.length; i++) {
      result.add(children[i]);
      if (i != children.length - 1) {
        // 统一使用 outline 分隔线（与全局一致）
        result.add(Divider(height: 1, thickness: 1, color: scheme.outline));
      }
    }
    return result;
  }
}
