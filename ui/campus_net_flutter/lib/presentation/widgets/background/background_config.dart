import 'package:flutter/material.dart';

/// 背景配置。
///
/// 用于保护图片主体（Focal Point）与控制可读性遮罩强度。
class BackgroundConfig {
  /// 图片路径（asset 或本地文件）；null 表示回退到纯色背景
  final String? imagePath;

  /// 是否来自 assets（false 表示本地文件路径）
  final bool isAsset;

  /// 焦点位置：决定 cover 裁切时保留图片哪一部分（主体保护）
  final Alignment alignment;

  /// 缩放：>1 轻微放大以避开边缘裁切；1.0 为原始
  final double scale;

  /// 可读性遮罩强度（0.15–0.25，按页面动态调整）
  final double overlayOpacity;

  /// 是否启用图片背景
  final bool enabled;

  /// 自动焦点（启动时按主体质心调整 Focal Point，保护主体不被裁切）
  final bool autoFocus;

  const BackgroundConfig({
    this.imagePath,
    this.isAsset = true,
    this.alignment = Alignment.center,
    this.scale = 1.0,
    this.overlayOpacity = 0.0,
    this.enabled = true,
    this.autoFocus = true,
  });

  /// 默认背景资源（夜景，暗背景 → 遮罩取较低值）
  static const String defaultAsset =
      'assets/images/background/background.jpg';

  /// 默认配置（使用打包的背景图）
  ///
  /// 暗背景按规格自动降低遮罩；构图接近窗口比例，居中完整展示主体。
  factory BackgroundConfig.defaults() => const BackgroundConfig(
        imagePath: defaultAsset,
        alignment: Alignment(0.0, 0.0),
        scale: 1.0,
        overlayOpacity: 0.10,
      );

  /// 无背景（纯色）
  factory BackgroundConfig.none() =>
      const BackgroundConfig(imagePath: null, enabled: false);

  bool get hasImage => enabled && imagePath != null && imagePath!.isNotEmpty;

  BackgroundConfig copyWith({
    String? imagePath,
    bool? isAsset,
    Alignment? alignment,
    double? scale,
    double? overlayOpacity,
    bool? enabled,
    bool? autoFocus,
  }) =>
      BackgroundConfig(
        imagePath: imagePath ?? this.imagePath,
        isAsset: isAsset ?? this.isAsset,
        alignment: alignment ?? this.alignment,
        scale: scale ?? this.scale,
        overlayOpacity: overlayOpacity ?? this.overlayOpacity,
        enabled: enabled ?? this.enabled,
        autoFocus: autoFocus ?? this.autoFocus,
      );
}
