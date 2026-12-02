import 'package:flutter/material.dart';

/// 设计系统 · 配色令牌。
///
/// 气质：Apple / Windows 原生深色，克制、安静、低饱和。
/// 不使用蓝紫 AI 风配色，不做渐变。
class AppColors {
  const AppColors._();

  /* ---------------- 语义色 ---------------- */
  static const primary = Color(0xFF3AA8FF);

  /// 主色 Hover 态
  static const primaryHover = Color(0xFF55B8FF);

  /// 主色 Active / 按下态
  static const primaryActive = Color(0xFF78C8FF);

  /// 主色之上的前景色（深色主题下按钮文字）
  static const onPrimaryDark = Color(0xFF06121A);

  /* ---------------- 状态球透明度（v2.6.2） ---------------- */
  /// 环境柔光：仅作空间感，禁止强烈发光
  static const double orbGlowConnected = 0.08;
  static const double orbGlowConnecting = 0.06;
  static const double orbGlowIdle = 0.04;

  /// 状态环描边透明度
  static const double orbRingAlpha = 0.34;

  /// 侧边栏导航项 Hover 背景（v2.6.2：更轻，不形成深色墙体）
  static const double sidebarHoverAlpha = 0.04;

  /// 背景预览 Safe Zone 虚线透明度（非常轻，不影响图片判断）
  static const double safeZoneAlpha = 0.26;

  /// 内玻璃衬底透明度（极轻，不形成圆形深色块）
  static const double orbGlassAlpha = 0.04;

  static const secondary = Color(0xFF64D2FF);
  static const success = Color(0xFF30D158);
  static const warning = Color(0xFFFF9F0A);
  static const error = Color(0xFFFF453A);

  /* ---------------- 深色 ---------------- */
  static const backgroundDark = Color(0xFF0D0F12);
  static const surfaceDark = Color(0xFF15171C);
  static const surfaceVariantDark = Color(0xFF20232A);

  /// 文本层级（深色）
  static const textPrimaryDark = Color(0xFFF2F3F5);
  static const textSecondaryDark = Color(0xFF9BA1A9);
  static const textTertiaryDark = Color(0xFF6B7280);

  /// 描边（深色）
  static const outlineDark = Color(0x1AFFFFFF); // 10% 白
  static const outlineStrongDark = Color(0x2EFFFFFF); // 18% 白

  /* ---------------- 浅色 ---------------- */
  static const backgroundLight = Color(0xFFF5F6F8);
  static const surfaceLight = Color(0xFFFFFFFF);
  static const surfaceVariantLight = Color(0xFFEDEFF3);

  /// 文本层级（浅色）
  static const textPrimaryLight = Color(0xFF1C1C1E);
  static const textSecondaryLight = Color(0xFF6B6B70);
  static const textTertiaryLight = Color(0xFF9A9AA0);

  /// 描边（浅色）
  static const outlineLight = Color(0x14000000); // 8% 黑
  static const outlineStrongLight = Color(0x24000000); // 14% 黑

  /* ---------------- 派生 / 材质 ---------------- */

  /// 内容区可读性遮罩底色（与背景近黑一致）
  static const scrim = backgroundDark;

  /// 侧栏 Acrylic 玻璃底色（略亮于背景，形成层次）
  static const acrylicBase = Color(0xFF141419);

  /// 环境色（图片主色）在玻璃材质上的叠加强度
  static const double ambientOverlayAlpha = 0.08;

  /// 键盘焦点描边强度（primary 40%）
  static const double focusOutlineAlpha = 0.40;

  /// 统一分隔线强度（与 outline 一致，保证全局一致）
  static const double dividerSubtleAlpha = 0.10;

  /// 统一 Hover 叠加强度（行 / 导航项 / 图标按钮）
  static const double hoverAlpha = 0.06;

  /* ---------------- 终端（日志页） ---------------- */
  static const terminalBackground = Color(0xFF090909);
  static const terminalForeground = Color(0xFFD4D4D4);
}
