import 'dart:ui' as ui;

import 'package:flutter/material.dart';

import 'background_brightness.dart';

/// 背景智能焦点（主体保护）。
///
/// 对图片做 48px 采样，按「饱和度 × 明度」加权求主体质心，
/// 转换为 [Alignment] 作为 Focal Point，使主体尽量落在窗口中心，
/// 避免 cover 裁切切掉核心内容。
class BackgroundFocus {
  const BackgroundFocus._();

  static const int _sampleWidth = 48;

  /// 计算建议焦点；失败返回 null。
  ///
  /// 【优化】入参改为 [ImageConfiguration]（调用方在 `await` 之前构造），
  /// 不再持有 `BuildContext`。
  static Future<Alignment?> suggest(
    ImageConfiguration config,
    ImageProvider<Object> provider,
  ) async {
    try {
      final image = await BackgroundBrightnessDetector.resolveImage(
        ResizeImage(provider, width: _sampleWidth),
        config,
      );
      final data = await image.toByteData(format: ui.ImageByteFormat.rawRgba);
      if (data == null) return null;

      final w = image.width;
      final h = image.height;
      final bytes = data.buffer.asUint8List();

      double sumW = 0;
      double cx = 0;
      double cy = 0;

      for (var y = 0; y < h; y++) {
        for (var x = 0; x < w; x++) {
          final i = (y * w + x) * 4;
          final a = bytes[i + 3];
          if (a < 32) continue;

          final r = bytes[i];
          final g = bytes[i + 1];
          final b = bytes[i + 2];

          final max = r > g ? (r > b ? r : b) : (g > b ? g : b);
          final min = r < g ? (r < b ? r : b) : (g < b ? g : b);
          if (max == 0) continue;

          final saturation = (max - min) / max;
          final luma = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;

          // 兼顾「彩色主体」与「明亮主体」
          final weight = (saturation * 0.7 + luma * 0.3);
          if (weight <= 0.05) continue;

          sumW += weight;
          cx += x * weight;
          cy += y * weight;
        }
      }

      if (sumW == 0) return null;

      final nx = ((cx / sumW) / w) * 2 - 1;
      final ny = ((cy / sumW) / h) * 2 - 1;

      // 限制在 ±0.8，避免裁切到极端边缘
      return Alignment(
        nx.clamp(-0.8, 0.8),
        ny.clamp(-0.8, 0.8),
      );
    } catch (_) {
      return null;
    }
  }
}
