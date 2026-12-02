import 'package:flutter/material.dart';

import '../../app/navigation/app_navigation.dart';
import '../../design/micro_motion.dart';
import '../../design/motion.dart';

/// 页面内容切换器（v2.6.3 Motion Refinement · 进出错峰版）。
///
/// 关键：**不让两个整页同时半透明**（那会发灰、显得拖沓）。
/// ```
/// 总窗口 180ms（AppMotion.pageIn）
/// Outgoing：先走 —— 110ms 内淡出（AppMotion.pageOut），曲线 easeIn（加速离场）
/// Incoming：错峰 10% 后进场 —— opacity 0→1 ｜ scale 0.992→1 ｜ translateY +4px→0
/// ```
/// 一次性动画，无常驻 controller；`AnimatedBuilder` 使用 `child` 缓存页面子树。
class PageSwitcher extends StatelessWidget {
  final AppPage page;
  final Map<AppPage, Widget> pages;

  const PageSwitcher({
    super.key,
    required this.page,
    required this.pages,
  });

  @override
  Widget build(BuildContext context) {
    final reduceMotion = MediaQuery.of(context).disableAnimations;

    // 旧页面在总窗口内提前走完的比例（pageOut / pageIn ≈ 0.61）
    final outBegin = 1.0 -
        (AppMotion.pageOut.inMilliseconds /
            AppMotion.pageIn.inMilliseconds)
            .clamp(0.0, 1.0);

    return AnimatedSwitcher(
      duration: reduceMotion ? Duration.zero : AppMotion.pageIn,
      switchInCurve: AppMicroMotion.curve,
      // 加速离场：旧页面「让位」而不是「悠悠淡出」
      switchOutCurve: Curves.easeIn,
      transitionBuilder: (child, animation) {
        /* ---------- 出场：压缩到窗口前段，仅淡出 ---------- */
        if (animation.status == AnimationStatus.reverse) {
          final opacity = CurvedAnimation(
            parent: animation,
            curve: Interval(outBegin, 1.0, curve: Curves.easeIn),
          );
          return FadeTransition(opacity: opacity, child: child);
        }

        /* ---------- 进场：错峰 + 淡入 / 极轻放大 / 4px 上移 ---------- */
        final curved = CurvedAnimation(
          parent: animation,
          curve: Interval(
            AppMotion.pageEnterDelay,
            1.0,
            curve: AppMicroMotion.curve,
          ),
        );
        final scale = Tween<double>(
          begin: AppMotion.pageEnterScaleFrom,
          end: 1.0,
        ).animate(curved);
        final offsetY = Tween<double>(
          begin: AppMotion.pageEnterOffsetY,
          end: 0.0,
        ).animate(curved);

        return FadeTransition(
          opacity: curved,
          child: AnimatedBuilder(
            animation: curved,
            // 缓存页面子树，动画帧不重建页面
            child: child,
            builder: (context, cached) => Transform.translate(
              offset: Offset(0, offsetY.value),
              child: Transform.scale(scale: scale.value, child: cached),
            ),
          ),
        );
      },
      child: KeyedSubtree(
        key: ValueKey(page),
        child: pages[page] ?? const SizedBox.shrink(),
      ),
    );
  }
}
