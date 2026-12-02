import 'dart:math' as math;
import 'dart:ui' as ui;

import 'package:flutter/material.dart';

import 'background_brightness.dart';

/// 背景主色（ambientColor）提取。
///
/// 启动 / 换图时对图片做一次 48px 采样，按**色相分桶**取占比最大的桶均值，
/// 避免直接取平均得到灰扑扑的颜色。结果仅用于材质层（侧栏玻璃、状态球光晕），
/// **不写入主题、不改变主题色**。
class BackgroundTint {
  const BackgroundTint._();

  static const int _sampleWidth = 48;

  /// 提取环境主色；失败返回 null。
  ///
  /// 【优化】入参改为 [ImageConfiguration]（调用方在 `await` 之前构造），
  /// 不再持有 `BuildContext`。
  static Future<Color?> extract(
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

      final bytes = data.buffer.asUint8List();
      final buckets = List.generate(12, (_) => _Bucket());

      for (var i = 0; i < bytes.length; i += 4) {
        if (bytes[i + 3] < 32) continue; // 透明像素

        final r = bytes[i];
        final g = bytes[i + 1];
        final b = bytes[i + 2];

        final max = math.max(r, math.max(g, b));
        final min = math.min(r, math.min(g, b));

        // 跳过近黑 / 近白 / 低饱和像素，保留真正的彩色信息
        if (max < 40 || min > 215) continue;
        final saturation = max == 0 ? 0.0 : (max - min) / max;
        if (saturation < 0.15) continue;

        final hue = _hue(r, g, b, max, min);
        final index = (hue / 30).floor().clamp(0, 11);
        buckets[index].add(r, g, b);
      }

      final best = buckets.reduce((a, b) => a.count > b.count ? a : b);
      if (best.count == 0) return null;

      return Color.fromARGB(
        255,
        best.r ~/ best.count,
        best.g ~/ best.count,
        best.b ~/ best.count,
      );
    } catch (_) {
      return null;
    }
  }

  /// 计算色相（0–360）。
  static double _hue(int r, int g, int b, int max, int min) {
    final d = (max - min).toDouble();
    if (d == 0) return 0;
    double h;
    if (max == r) {
      h = ((g - b) / d) % 6;
    } else if (max == g) {
      h = (b - r) / d + 2;
    } else {
      h = (r - g) / d + 4;
    }
    h *= 60;
    if (h < 0) h += 360;
    return h;
  }
}

/// 色相桶累加器。
class _Bucket {
  int count = 0;
  int r = 0;
  int g = 0;
  int b = 0;

  void add(int red, int green, int blue) {
    count++;
    r += red;
    g += green;
    b += blue;
  }
}
