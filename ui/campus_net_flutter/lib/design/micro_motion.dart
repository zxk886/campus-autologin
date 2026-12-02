import 'package:flutter/material.dart';

/// 微动效语义令牌（v2.4）。
///
/// 全应用动效时长的**唯一语义来源**：UI 层禁止再写 `Duration(milliseconds: …)`，
/// 一律使用此处常量，保证交互节奏统一（克制的四档）。
///
/// 禁止无限动画；唯一常驻动画为首页状态球呼吸（见 [AppMotion.breathe]）。
abstract final class AppMicroMotion {
  const AppMicroMotion._();

  /// 页面 / 窗口级过渡
  static const Duration page = Duration(milliseconds: 220);

  /// Hover（背景、前景、微上浮）
  static const Duration hover = Duration(milliseconds: 120);

  /// 按下反馈
  static const Duration press = Duration(milliseconds: 80);

  /// 状态切换（状态球变色、数字过渡）
  static const Duration state = Duration(milliseconds: 350);

  /// 启动动画总时长（Personal Splash）
  static const Duration splash = Duration(milliseconds: 900);

  /// 统一曲线：easeOutCubic
  static const Curve curve = Curves.easeOutCubic;

  /// 对称曲线（呼吸 / 往复）
  static const Curve symmetric = Curves.easeInOutSine;
}
