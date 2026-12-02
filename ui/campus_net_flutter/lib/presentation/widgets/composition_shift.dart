import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../design/spacing.dart';
import '../controllers/app_controller.dart';

/// Composition Zones（v2.6.2 §27 / 主体位置自适应避让）。
///
/// 依据背景焦点（Focal Point）的水平位置，对**内容视觉中心**做极小偏移：
/// ```
/// Focal X < -0.35 → 主体偏左 → 内容右移（+24px）
/// Focal X >  0.35 → 主体偏右 → 内容左移（-24px）
/// 其余           → 标准居中
/// ```
/// 约束：
/// - Sidebar **永不移动**
/// - 偏移上限 `AppSpacing.compositionShift`（24px），不跟随图片乱跑
/// - 使用 `Transform.translate`，不参与布局，不会引发溢出
class CompositionShift extends StatelessWidget {
  final Widget child;

  const CompositionShift({super.key, required this.child});

  /// 依据焦点水平位置计算内容偏移（-24 ~ +24px）。
  ///
  /// 供页面直接参与自身 padding 计算使用（避免嵌套变换）。
  static double offsetFor(double focalX) {
    final band = AppSpacing.compositionCenterBand;
    if (focalX < -band) return AppSpacing.compositionShift;
    if (focalX > band) return -AppSpacing.compositionShift;
    return 0;
  }

  @override
  Widget build(BuildContext context) {
    final focalX = context.select<AppController, double>(
      (c) => c.background.alignment.x,
    );

    final band = AppSpacing.compositionCenterBand;
    final double dx;
    if (focalX < -band) {
      dx = AppSpacing.compositionShift;
    } else if (focalX > band) {
      dx = -AppSpacing.compositionShift;
    } else {
      dx = 0.0;
    }

    if (dx == 0) return child;
    return Transform.translate(offset: Offset(dx, 0), child: child);
  }
}