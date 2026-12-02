import 'package:flutter/material.dart';

import '../../design/colors.dart';
import '../../design/motion.dart';
import '../../design/radius.dart';
import '../../design/spacing.dart';
import '../../design/typography.dart';

/// 根据深浅模式构建 Material 3 ThemeData。
///
/// 设计取向：Apple / Windows 原生深色，克制、安静、低饱和。
/// 所有颜色 / 圆角 / 字体均来自 design/ 令牌，禁止在此硬编码。
ThemeData buildTheme({required bool dark}) {
  final scheme = _buildScheme(dark);
  final text = scheme.onSurface;
  final muted = scheme.onSurfaceVariant;

  return ThemeData(
    useMaterial3: true,
    brightness: scheme.brightness,
    colorScheme: scheme,

    /* ---------------- 字体 ---------------- */
    fontFamily: AppTypography.fontFamily,
    fontFamilyFallback: AppTypography.fallback,
    textTheme: AppTypography.build(textColor: text, mutedColor: muted),

    /* ---------------- 桌面感：去掉移动端水波纹 ---------------- */
    splashFactory: NoSplash.splashFactory,
    hoverColor: scheme.onSurface.withValues(alpha: 0.06),
    focusColor: scheme.onSurface.withValues(alpha: 0.08),
    highlightColor: Colors.transparent,

    scaffoldBackgroundColor:
        dark ? AppColors.backgroundDark : AppColors.backgroundLight,

    /* ---------------- 容器组件 ---------------- */
    cardTheme: CardThemeData(
      elevation: 0,
      margin: EdgeInsets.zero,
      color: scheme.surface,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(AppRadius.card),
        side: BorderSide(color: scheme.outline),
      ),
    ),
    dialogTheme: DialogThemeData(
      elevation: 0,
      backgroundColor: scheme.surface,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(AppRadius.card),
      ),
    ),
    popupMenuTheme: PopupMenuThemeData(
      elevation: 0,
      color: scheme.surface,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(AppRadius.md),
        side: BorderSide(color: scheme.outline),
      ),
    ),

    /* ---------------- 列表 ---------------- */
    listTileTheme: ListTileThemeData(
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(AppRadius.md),
      ),
      iconColor: muted,
      textColor: text,
      contentPadding: const EdgeInsets.symmetric(horizontal: AppSpacing.md),
      titleTextStyle: TextStyle(fontSize: AppTypography.body, color: text),
      subtitleTextStyle:
          TextStyle(fontSize: AppTypography.caption, color: muted),
    ),
    expansionTileTheme: ExpansionTileThemeData(
      backgroundColor: Colors.transparent,
      collapsedBackgroundColor: Colors.transparent,
      iconColor: muted,
      collapsedIconColor: muted,
      textColor: text,
      collapsedTextColor: text,
      shape: const Border(),
      collapsedShape: const Border(),
    ),
    dividerTheme: DividerThemeData(
      color: scheme.outline,
      thickness: 1,
      space: 1,
    ),

    /* ---------------- 顶部 ---------------- */
    appBarTheme: AppBarTheme(
      centerTitle: false,
      elevation: 0,
      scrolledUnderElevation: 0,
      backgroundColor: Colors.transparent,
      surfaceTintColor: Colors.transparent,
      titleTextStyle: TextStyle(
        fontSize: AppTypography.pageTitle,
        fontWeight: FontWeight.w600,
        color: text,
      ),
    ),

    /* ---------------- 输入 ---------------- */
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: scheme.surfaceContainerHighest,
      contentPadding: const EdgeInsets.symmetric(
        horizontal: AppSpacing.md,
        vertical: AppSpacing.md,
      ),
      hintStyle: TextStyle(color: muted, fontSize: AppTypography.body),
      border: OutlineInputBorder(
        borderRadius: BorderRadius.circular(AppRadius.md),
        borderSide: BorderSide.none,
      ),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(AppRadius.md),
        borderSide: BorderSide.none,
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(AppRadius.md),
        borderSide: BorderSide(color: scheme.primary, width: 1.5),
      ),
    ),

    /* ---------------- 按钮 ---------------- */
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        minimumSize: const Size(0, AppSpacing.buttonHeight),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(AppRadius.md),
        ),
        textStyle: const TextStyle(
          fontSize: AppTypography.body,
          fontWeight: FontWeight.w600,
        ),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        minimumSize: const Size(0, AppSpacing.buttonHeight),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(AppRadius.md),
        ),
      ),
    ),
    textButtonTheme: TextButtonThemeData(
      style: TextButton.styleFrom(
        minimumSize: const Size(0, AppSpacing.buttonHeight),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(AppRadius.md),
        ),
      ),
    ),

    /* ---------------- 反馈 ---------------- */
    snackBarTheme: SnackBarThemeData(
      behavior: SnackBarBehavior.floating,
      backgroundColor: scheme.surfaceContainerHighest,
      contentTextStyle: TextStyle(color: text, fontSize: AppTypography.body),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(AppRadius.md),
      ),
    ),
    tooltipTheme: TooltipThemeData(
      decoration: BoxDecoration(
        color: scheme.surfaceContainerHighest,
        borderRadius: BorderRadius.circular(AppRadius.sm),
        border: Border.all(color: scheme.outline),
      ),
      textStyle: TextStyle(
        fontSize: AppTypography.caption,
        color: text,
      ),
      preferBelow: true,
      // 【统一】与 AppTooltip 保持同一延迟令牌（此前为 400ms，两者不一致）
      waitDuration: AppMotion.tooltipWait,
    ),
    /* ---------------- 滑块（v2.6.3：未激活轨道需可见） ---------------- */
    // Material 默认的未激活轨道色与 surfaceContainerHighest 面板同色 →
    // 在深色面板上「只剩一个蓝点」，看起来像坏掉的控件。
    // 统一取 outline（10% 白）作为轨道，thumb 用主色。
    sliderTheme: SliderThemeData(
      activeTrackColor: scheme.primary,
      inactiveTrackColor: scheme.outline,
      thumbColor: scheme.primary,
      overlayColor: scheme.primary.withValues(alpha: AppColors.hoverAlpha),
      trackHeight: 3,
      valueIndicatorTextStyle: TextStyle(
        fontSize: AppTypography.caption,
        color: scheme.onSurface,
      ),
    ),
    scrollbarTheme: ScrollbarThemeData(
      thickness: WidgetStateProperty.all(8),
      radius: const Radius.circular(4),
      thumbColor: WidgetStateProperty.all(
        scheme.onSurface.withValues(alpha: 0.22),
      ),
    ),
  );
}

/// 构建配色方案（深色为主视觉，浅色为其补集）。
ColorScheme _buildScheme(bool dark) {
  final surface = dark ? AppColors.surfaceDark : AppColors.surfaceLight;
  final variant =
      dark ? AppColors.surfaceVariantDark : AppColors.surfaceVariantLight;
  final text = dark ? AppColors.textPrimaryDark : AppColors.textPrimaryLight;
  final muted = dark ? AppColors.textSecondaryDark : AppColors.textSecondaryLight;
  final outline = dark ? AppColors.outlineDark : AppColors.outlineLight;

  if (dark) {
    return ColorScheme.dark(
      primary: AppColors.primary,
      onPrimary: AppColors.onPrimaryDark,
      secondary: AppColors.secondary,
      onSecondary: AppColors.onPrimaryDark,
      error: AppColors.error,
      onError: Colors.white,
      surface: surface,
      onSurface: text,
      surfaceContainerHighest: variant,
      onSurfaceVariant: muted,
      outline: outline,
      surfaceTint: Colors.transparent,
    );
  }
  return ColorScheme.light(
    primary: AppColors.primary,
    onPrimary: Colors.white,
    secondary: AppColors.secondary,
    onSecondary: Colors.white,
    error: AppColors.error,
    onError: Colors.white,
    surface: surface,
    onSurface: text,
    surfaceContainerHighest: variant,
    onSurfaceVariant: muted,
    outline: outline,
    surfaceTint: Colors.transparent,
  );
}
