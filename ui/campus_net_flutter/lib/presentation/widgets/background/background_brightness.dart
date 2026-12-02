import 'dart:async';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';

/// 背景图片亮度分档。
enum BackgroundBrightness { dark, medium, bright }

/// 亮度派生的适配样式（遮罩强度 / 侧栏透明度）。
class BackgroundBrightnessStyle {
  /// 背景遮罩强度（亮图加深，暗图减少）
  final double overlayOpacity;

  /// 侧栏 Acrylic 不透明度
  final double sidebarOpacity;

  const BackgroundBrightnessStyle({
    required this.overlayOpacity,
    required this.sidebarOpacity,
  });
}

/// 各亮度档位的适配参数。
extension BackgroundBrightnessStyleOf on BackgroundBrightness {
  BackgroundBrightnessStyle get style => switch (this) {
        BackgroundBrightness.dark =>
          const BackgroundBrightnessStyle(overlayOpacity: 0.10, sidebarOpacity: 0.60),
        BackgroundBrightness.medium =>
          const BackgroundBrightnessStyle(overlayOpacity: 0.20, sidebarOpacity: 0.65),
        BackgroundBrightness.bright =>
          const BackgroundBrightnessStyle(overlayOpacity: 0.32, sidebarOpacity: 0.75),
      };
}

/// 背景亮度检测器。
///
/// 启动时对图片做一次小尺寸采样（48px），计算平均亮度后分档，
/// 据此自动调整遮罩强度与侧栏透明度，保证文字可读且不过度压暗图片。
class BackgroundBrightnessDetector {
  static const int _sampleWidth = 48;

  /// 检测图片平均亮度；失败返回 null（沿用当前档位）。
  ///
  /// 【优化】只接收 [ImageConfiguration]（由调用方在 `await` **之前**
  /// 构造一次），不再持有 `BuildContext` → 不触发
  /// `use_build_context_synchronously`，也让本层与 Widget 树解耦。
  static Future<BackgroundBrightness?> detect(
    ImageConfiguration config,
    ImageProvider<Object> provider,
  ) async {
    try {
      final image =
          await resolveImage(ResizeImage(provider, width: _sampleWidth), config);
      final data = await image.toByteData(format: ui.ImageByteFormat.rawRgba);
      if (data == null) return null;

      final bytes = data.buffer.asUint8List();
      double sum = 0;
      int count = 0;
      for (var i = 0; i < bytes.length; i += 4) {
        final a = bytes[i + 3];
        if (a < 16) continue; // 跳过透明像素
        final r = bytes[i];
        final g = bytes[i + 1];
        final b = bytes[i + 2];
        sum += (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0;
        count++;
      }
      if (count == 0) return null;

      final avg = sum / count;
      if (avg < 0.33) return BackgroundBrightness.dark;
      if (avg > 0.62) return BackgroundBrightness.bright;
      return BackgroundBrightness.medium;
    } catch (_) {
      return null;
    }
  }

  /// 解析图片（供亮度 / 主色检测共用，只解码一次）。
  static Future<ui.Image> resolveImage(
    ImageProvider<Object> provider,
    ImageConfiguration config,
  ) {
    final completer = Completer<ui.Image>();
    final stream = provider.resolve(config);
    late final ImageStreamListener listener;
    listener = ImageStreamListener(
      (info, _) {
        stream.removeListener(listener);
        if (!completer.isCompleted) completer.complete(info.image);
      },
      onError: (error, stack) {
        stream.removeListener(listener);
        if (!completer.isCompleted) completer.completeError(error, stack);
      },
    );
    stream.addListener(listener);
    return completer.future;
  }
}
