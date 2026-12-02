import 'package:flutter/material.dart';

import '../micro_motion.dart';

/// 按下反馈包装器（v2.6.3）。
///
/// `1.0 → 0.985 → 1.0`，时长 80ms（`AppMicroMotion.press`），曲线 `easeOutCubic`。
/// 「按下 → 恢复」由 `AnimatedScale` 隐式完成，不做停留缩小。
/// 系统关闭动画时立即反馈（无过渡）。
class AppPress extends StatefulWidget {
  final Widget child;
  final VoidCallback? onTap;

  /// 按下时的缩放
  final double pressedScale;

  final bool enabled;

  const AppPress({
    super.key,
    required this.child,
    this.onTap,
    this.pressedScale = 0.985,
    this.enabled = true,
  });

  @override
  State<AppPress> createState() => _AppPressState();
}

class _AppPressState extends State<AppPress> {
  bool _pressed = false;

  @override
  Widget build(BuildContext context) {
    final active = widget.enabled && widget.onTap != null;

    return GestureDetector(
      behavior: HitTestBehavior.opaque,
      onTapDown: active ? (_) => setState(() => _pressed = true) : null,
      onTapUp: active ? (_) => setState(() => _pressed = false) : null,
      onTapCancel: active ? () => setState(() => _pressed = false) : null,
      onTap: active ? widget.onTap : null,
      child: AnimatedScale(
        scale: _pressed ? widget.pressedScale : 1.0,
        duration: MediaQuery.of(context).disableAnimations
            ? Duration.zero
            : AppMicroMotion.press,
        curve: AppMicroMotion.curve,
        child: widget.child,
      ),
    );
  }
}
