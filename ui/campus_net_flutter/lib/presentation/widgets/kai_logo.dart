import 'package:flutter/material.dart';

import '../../design/radius.dart';
import '../../design/typography.dart';

/// KAI Logo（核心状态元素）。
///
/// 画质策略：
/// - 按显示尺寸选择**尺寸专用资源**（小尺寸用 48px 小图，避免大图缩放发糊）
/// - `FilterQuality.high` + 抗锯齿，保证下采样锐利
/// - 资源缺失时回退为 KAI 字母组合
class KaiLogo extends StatelessWidget {
  final double size;

  /// 前景色（仅用于回退字母组合）
  final Color? color;

  /// 整体不透明度（状态表现：未连接时降亮）
  final double opacity;

  const KaiLogo({
    super.key,
    this.size = 48,
    this.color,
    this.opacity = 1,
  });

  /// 主图（128px）
  static const String asset = 'assets/images/kai_logo.png';

  /// 小尺寸专用图（48px）
  static const String assetSmall = 'assets/images/kai_logo_small.png';

  /// 小于该尺寸时使用「中心裁剪」的小图资源（更粗、更清晰）
  static const double _smallThreshold = 22;

  @override
  Widget build(BuildContext context) {
    final path = size < _smallThreshold ? assetSmall : asset;

    return Opacity(
      opacity: opacity.clamp(0.0, 1.0),
      child: SizedBox(
        width: size,
        height: size,
        child: Image.asset(
          path,
          fit: BoxFit.contain,
          filterQuality: FilterQuality.high,
          isAntiAlias: true,
          gaplessPlayback: true,
          // 按显示尺寸解码，避免小图标解码大图
          cacheWidth: (size * 3).round().clamp(48, 512),
          errorBuilder: (_, _, _) => _Monogram(size: size, color: color),
        ),
      ),
    );
  }
}

/// 回退：KAI 字母组合。
class _Monogram extends StatelessWidget {
  final double size;
  final Color? color;

  const _Monogram({required this.size, this.color});

  @override
  Widget build(BuildContext context) {
    final c = color ?? Theme.of(context).colorScheme.primary;

    return Container(
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(AppRadius.md),
        border: Border.all(color: c.withValues(alpha: 0.35), width: 1.2),
      ),
      alignment: Alignment.center,
      child: FittedBox(
        child: Text(
          'KAI',
          style: AppTypography.mono(
            size: size * 0.34,
            color: c,
            weight: FontWeight.w700,
          ),
        ),
      ),
    );
  }
}
