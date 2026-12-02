import 'package:flutter/material.dart';

import '../micro_motion.dart';
import '../radius.dart';

/// Hover 交互包装器。
///
/// 统一：120ms 背景/前景过渡；可选 [lift] 实现 hover 微上浮（translateY -1px）。
/// 时长与曲线全部取自 [AppMicroMotion]，禁止硬编码。
class AppHover extends StatefulWidget {
  final Widget child;
  final VoidCallback? onTap;

  /// Hover 背景色（默认由调用方传入，通常取 surfaceVariant）
  final Color? hoverColor;

  /// 圆角
  final double radius;

  /// 内边距
  final EdgeInsetsGeometry? padding;

  /// 是否 hover 微上浮 -1px
  final bool lift;

  final bool enabled;

  const AppHover({
    super.key,
    required this.child,
    this.onTap,
    this.hoverColor,
    this.radius = AppRadius.md,
    this.padding,
    this.lift = false,
    this.enabled = true,
  });

  @override
  State<AppHover> createState() => _AppHoverState();
}

class _AppHoverState extends State<AppHover> {
  bool _hover = false;

  @override
  Widget build(BuildContext context) {
    return MouseRegion(
      onEnter: widget.enabled ? (_) => setState(() => _hover = true) : null,
      onExit: widget.enabled ? (_) => setState(() => _hover = false) : null,
      cursor: widget.enabled && widget.onTap != null
          ? SystemMouseCursors.click
          : SystemMouseCursors.basic,
      child: GestureDetector(
        behavior: HitTestBehavior.opaque,
        onTap: widget.enabled ? widget.onTap : null,
        child: AnimatedContainer(
          duration: AppMicroMotion.hover,
          curve: AppMicroMotion.curve,
          transform: Matrix4.translationValues(0, widget.lift && _hover ? -1 : 0, 0),
          transformAlignment: Alignment.center,
          padding: widget.padding,
          decoration: BoxDecoration(
            color: _hover ? widget.hoverColor : Colors.transparent,
            borderRadius: BorderRadius.circular(widget.radius),
          ),
          child: widget.child,
        ),
      ),
    );
  }
}
