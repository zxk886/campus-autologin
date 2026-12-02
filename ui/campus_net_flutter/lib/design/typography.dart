import 'package:flutter/material.dart';

/// 设计系统 · 字体与字号令牌。
///
/// 英文：Segoe UI（Windows 原生）
/// 代码：JetBrains Mono（未安装时回退 Consolas）
/// 中文：Microsoft YaHei
class AppTypography {
  const AppTypography._();

  static const String fontFamily = 'Segoe UI';
  static const String fontFamilyMono = 'JetBrains Mono';

  /// 正文字体回退链
  static const List<String> fallback = [
    'Microsoft YaHei UI',
    'Microsoft YaHei',
    'PingFang SC',
    'Noto Sans SC',
  ];

  /// 等宽字体回退链（主字体已随 assets/fonts 打包）
  static const List<String> monoFallback = [
    'Consolas',
    'Courier New',
  ];

  /* ---------------- 字号层级 ---------------- */

  /// 大标题（状态主文案）
  static const double display = 24;

  /// 页面标题
  static const double pageTitle = 20;

  /// 区块标题
  static const double sectionTitle = 16;

  /// 正文
  static const double body = 14;

  /// 行标签 / 控件文字（统一替代散落的 13 / 13.5）
  static const double label = 13;

  /// 辅助 / 说明
  static const double caption = 12;

  /// 微型标签（分组头、快捷键提示）
  static const double micro = 11;

  /// 极小字（标题栏副标题）
  static const double nano = 10;

  /* ---------------- 图片上的文字 ---------------- */

  /// 叠在背景图上的文字投影（默认强度，不依赖加大遮罩）
  static const List<Shadow> onImageShadow = [
    Shadow(color: Color(0xB3000000), blurRadius: 12, offset: Offset(0, 1)),
  ];

  /// Text Enhancement 默认强度（v2.6.2：默认**很弱**，仅复杂背景才需调高）
  static const double enhancementDefault = 0.22;

  /// Text Enhancement（0–1）：综合「微弱投影 + 极轻描边」。
  ///
  /// - 低强度：只做一层柔和投影
  /// - 中高：追加 0.6px 的四向描边（复杂照片上的局部对比保护）
  static List<Shadow> shadowFor(double enhancement) {
    final c = enhancement.clamp(0.0, 1.0);
    if (c <= 0.01) return const [];

    return [
      Shadow(
        color: Color.fromRGBO(0, 0, 0, 0.55 * c),
        blurRadius: 3 + 6 * c,
        offset: const Offset(0, 1),
      ),
      if (c > 0.75) ...[
        Shadow(
          color: Color.fromRGBO(0, 0, 0, 0.18 * c),
          blurRadius: 0,
          offset: const Offset(0.6, 0.6),
        ),
        Shadow(
          color: Color.fromRGBO(0, 0, 0, 0.18 * c),
          blurRadius: 0,
          offset: const Offset(-0.6, -0.6),
        ),
      ],
    ];
  }

  /// 按对比度（0–1）计算文字不透明度：0 → [min]，1 → [max]。
  static double alphaFor(double contrast, {double min = 0.55, double max = 0.95}) {
    final c = contrast.clamp(0.0, 1.0);
    return (min + (max - min) * c).clamp(0.0, 1.0);
  }

  /* ---------------- 快捷样式 ---------------- */

  /// 等宽文本样式（IP / 延迟 / 日志）
  static TextStyle mono({
    double size = body,
    Color? color,
    FontWeight weight = FontWeight.w500,
    double? height,
    List<Shadow>? shadows,
  }) =>
      TextStyle(
        fontFamily: fontFamilyMono,
        fontFamilyFallback: monoFallback,
        fontSize: size,
        fontWeight: weight,
        color: color,
        height: height,
        shadows: shadows,
      );

  /// 构建 Material 3 文本主题
  static TextTheme build({
    required Color textColor,
    required Color mutedColor,
  }) {
    return TextTheme(
      displaySmall: TextStyle(
        fontSize: display,
        fontWeight: FontWeight.w600,
        color: textColor,
        letterSpacing: -0.2,
      ),
      headlineMedium: TextStyle(
        fontSize: display,
        fontWeight: FontWeight.w600,
        color: textColor,
        letterSpacing: -0.2,
      ),
      titleLarge: TextStyle(
        fontSize: pageTitle,
        fontWeight: FontWeight.w600,
        color: textColor,
      ),
      titleMedium: TextStyle(
        fontSize: sectionTitle,
        fontWeight: FontWeight.w600,
        color: textColor,
      ),
      titleSmall: TextStyle(
        fontSize: body,
        fontWeight: FontWeight.w600,
        color: mutedColor,
      ),
      bodyMedium: TextStyle(
        fontSize: body,
        color: textColor,
        height: 1.45,
      ),
      bodySmall: TextStyle(
        fontSize: caption,
        color: mutedColor,
        height: 1.4,
      ),
      labelLarge: TextStyle(
        fontSize: body,
        fontWeight: FontWeight.w600,
        color: textColor,
      ),
      labelMedium: TextStyle(
        fontSize: caption,
        fontWeight: FontWeight.w500,
        color: mutedColor,
      ),
    );
  }
}
