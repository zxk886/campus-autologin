import 'package:flutter/material.dart';

import '../../design/spacing.dart';
import '../../design/typography.dart';

/// 统一空状态。
///
/// 结构：Icon + 标题 + 描述；**不使用 Card**，保持安静克制。
/// 所有可能为空的列表都必须提供空状态，并说明「这里为什么没有内容」。
///
/// - 【清理】`icon` 由 `IconData` 改为 `Widget`：调用方以 `const Icon(Icons.x)`
///   传入（尺寸与颜色由内部 `IconTheme` 统一），否则非 const `IconData`
///   会导致 MaterialIcons 无法 tree-shake。
/// - 【v2.6.3】新增 [contrast]（文字对比度）：直接叠在**背景图**上的空状态
///   （如连接历史）此前用 0.75/0.5 的灰字，在亮色照片上几乎不可读；
///   现在与首页同机制 —— 提高不透明度 + 叠加 `AppTypography.shadowFor`。
///   落在深色面板内的空状态（如日志终端）保持 `contrast = 0` 即可。
class EmptyState extends StatelessWidget {
  final Widget icon;
  final String title;
  final String? description;

  /// 文字对比度（0–1，来自 设置 → 外观 → 文字增强）
  final double contrast;

  const EmptyState({
    super.key,
    required this.icon,
    required this.title,
    this.description,
    this.contrast = 0,
  });

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final onImage = contrast > 0.01;
    final shadow = AppTypography.shadowFor(contrast);

    return Center(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          IconTheme(
            data: IconThemeData(
              size: 32,
              // 叠在图片上时略提高，保证图标不至于「消失」
              color: scheme.onSurface.withValues(alpha: onImage ? 0.55 : 0.35),
            ),
            child: icon,
          ),
          const SizedBox(height: AppSpacing.md),
          Text(
            title,
            textAlign: TextAlign.center,
            style: TextStyle(
              fontSize: AppTypography.body,
              fontWeight: FontWeight.w600,
              color: scheme.onSurface.withValues(alpha: onImage ? 0.94 : 0.75),
              shadows: shadow,
            ),
          ),
          if (description != null) ...[
            const SizedBox(height: AppSpacing.xs),
            ConstrainedBox(
              // 描述较长（说明为什么为空）：限定行宽，避免贴到内容区两侧
              constraints: const BoxConstraints(maxWidth: 420),
              child: Text(
                description!,
                textAlign: TextAlign.center,
                style: TextStyle(
                  fontSize: AppTypography.caption,
                  height: 1.5,
                  color:
                      scheme.onSurface.withValues(alpha: onImage ? 0.78 : 0.5),
                  shadows: shadow,
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }
}
