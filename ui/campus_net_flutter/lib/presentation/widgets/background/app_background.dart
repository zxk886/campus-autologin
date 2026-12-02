import 'package:flutter/material.dart';

import 'background_config.dart';
import 'background_depth.dart';
import 'image_background.dart';

/// 应用背景容器：整个 MainShell 的最底层。
///
/// v2.4 分层（Dynamic Acrylic Environment）：
/// ```
/// Layer 1  原始图片（cover + Focal + 高清重采样）+ 极弱视差景深（±3px）
/// Layer 2  颜色适配层：可读性遮罩（按页面 / 亮度动态）
/// Layer 3  UI（侧栏 Acrylic、内容半透明面板）
/// ```
///
/// 背景不做持续性动画；视差由鼠标位置驱动且幅度极小。
class AppBackground extends StatelessWidget {
  final BackgroundConfig config;

  /// 覆盖遮罩强度（不同页面可传入不同值）
  final double? overlayOpacity;

  /// 视差幅度（0 表示关闭）
  final double depthAmount;

  final Widget child;

  const AppBackground({
    super.key,
    required this.config,
    required this.child,
    this.overlayOpacity,
    this.depthAmount = 3,
  });

  @override
  Widget build(BuildContext context) {
    final overlay = overlayOpacity ?? config.overlayOpacity;

    return Stack(
      fit: StackFit.expand,
      children: [
        // Layer 1：原始图片 + 景深（独立子树，仅此处随鼠标位移）
        if (config.hasImage)
          BackgroundDepth(
            amount: depthAmount,
            child: ImageBackground(
              path: config.imagePath!,
              alignment: config.alignment,
              scale: config.scale,
              isAsset: config.isAsset,
            ),
          ),

        // Layer 2：颜色适配层（轻量可读性遮罩，不使用大面积模糊或纯黑覆盖）
        ColoredBox(
          color: Colors.black.withValues(alpha: overlay.clamp(0.0, 0.6)),
        ),

        // Layer 3：UI
        child,
      ],
    );
  }
}
