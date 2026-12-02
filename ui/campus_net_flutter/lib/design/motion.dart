import 'package:flutter/material.dart';

/// 设计系统 · 动效令牌（Motion System）。
///
/// 全应用动画时长与曲线统一取自此处，禁止硬编码 Duration / Curve。
class AppMotion {
  const AppMotion._();

  /* ---------------- 时长 ---------------- */

  /// 快速反馈（Hover）
  static const Duration fast = Duration(milliseconds: 120);

  /// 按下反馈（与 AppMicroMotion.press 对齐）
  static const Duration press = Duration(milliseconds: 80);

  /// Tooltip 延迟
  static const Duration tooltipWait = Duration(milliseconds: 500);

  /// 标准过渡（页面切换、侧边栏高亮）
  static const Duration normal = Duration(milliseconds: 220);

  /// 慢速过渡（状态球变色、大范围布局变化）
  static const Duration slow = Duration(milliseconds: 350);

  /// 状态球呼吸周期
  static const Duration breathe = Duration(milliseconds: 1800);

  /// 侧边栏交互（Hover / 选中高亮）
  static const Duration sidebar = Duration(milliseconds: 140);

  /// 弹层（Dialog / Popover）进场
  ///
  /// 语义对照（v2.6.3 Motion Refinement）：
  /// `micro = press 80ms` / `fast 120ms` / `nav = sidebar 140ms` /
  /// `popover 160ms` / `normal 220ms` / `state = slow 350ms` / `breathe 1800ms`。
  static const Duration popover = Duration(milliseconds: 160);

  /* ---------------- 页面进场参数（v2.6.3） ---------------- */

  /// 页面切换总窗口（进出共用）
  ///
  /// 180ms：比 220ms 更利落，避免整页交叉淡入淡出带来的「拖沓」感。
  static const Duration pageIn = Duration(milliseconds: 180);

  /// 旧页面淡出时长（在总窗口内完成，先走完）
  ///
  /// 旧页面提前离场，避免与新页面同时半透明造成「发灰 / 迟钝」。
  static const Duration pageOut = Duration(milliseconds: 110);

  /// 新页面淡入起点（错峰，避免与新页面抢同一段时间）
  static const double pageEnterDelay = 0.10;

  /// 页面进场初始缩放（0.992 → 1，极小位移避免「切页」感）
  static const double pageEnterScaleFrom = 0.992;

  /// 页面进场初始垂直位移（+4px → 0）
  static const double pageEnterOffsetY = 4;

  /* ---------------- 曲线 ---------------- */

  /// 标准减速（Raycast 风格：easeOutCubic）
  static const Curve standard = Curves.easeOutCubic;

  /// 快速响应（Hover 等微交互）
  static const Curve quick = Curves.easeOut;

  /// 对称过渡（呼吸 / 往复动画）
  static const Curve symmetric = Curves.easeInOutSine;
}
