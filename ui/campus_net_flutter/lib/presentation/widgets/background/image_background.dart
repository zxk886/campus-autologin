import 'dart:io';

import 'package:flutter/material.dart';

/// 背景图片层。
///
/// - `BoxFit.cover` 铺满，不做简单拉伸
/// - [alignment] 作为 Focal Point，保护图片主体不被裁掉
/// - [scale] 轻微放大以避开边缘
/// - 画质：`FilterQuality.high` 高质量重采样；[cacheWidth] 控制解码尺寸
/// - 性能：`ImageProvider` 缓存，整张图只 decode 一次，页面切换不重复解码
class ImageBackground extends StatelessWidget {
  final String path;
  final Alignment alignment;
  final double scale;
  final bool isAsset;

  /// 解码缓存宽度（null 表示按原始尺寸解码）
  final int? cacheWidth;

  const ImageBackground({
    super.key,
    required this.path,
    this.alignment = Alignment.center,
    this.scale = 1.0,
    this.isAsset = true,
    this.cacheWidth,
  });

  @override
  Widget build(BuildContext context) {
    final ImageProvider<Object> provider =
        isAsset ? AssetImage(path) : FileImage(File(path));

    // 画质拉满：原始分辨率解码 + 高质量重采样 + 抗锯齿
    final image = Image(
      // 仅在需要时降采样（避免超大图占用内存）；小图保持原始分辨率
      image: ResizeImage.resizeIfNeeded(cacheWidth, null, provider),
      fit: BoxFit.cover,
      alignment: alignment,
      filterQuality: FilterQuality.high, // Flutter 最高档
      isAntiAlias: true,
      gaplessPlayback: true,
    );

    return SizedBox.expand(
      // scale 为 1 时不套 Transform，避免多一次栅格化重采样导致轻微发虚
      child: scale == 1.0 ? image : Transform.scale(scale: scale, child: image),
    );
  }
}
