import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../colors.dart';
import '../micro_motion.dart';
import '../radius.dart';

/// 键盘焦点包装器。
///
/// 支持 Tab 聚焦、Enter 触发；聚焦时显示 primary 40% outline。
/// 键盘导航是无障碍要求的一部分，所有可点击元素应统一套用。
class AppFocus extends StatefulWidget {
  final Widget child;
  final VoidCallback? onTap;

  /// 圆角
  final double radius;

  final bool autofocus;

  const AppFocus({
    super.key,
    required this.child,
    this.onTap,
    this.radius = AppRadius.md,
    this.autofocus = false,
  });

  @override
  State<AppFocus> createState() => _AppFocusState();
}

class _AppFocusState extends State<AppFocus> {
  bool _focused = false;

  @override
  Widget build(BuildContext context) {
    final primary = Theme.of(context).colorScheme.primary;

    return Focus(
      autofocus: widget.autofocus,
      onFocusChange: (f) => setState(() => _focused = f),
      onKeyEvent: (node, event) {
        // Enter 触发
        if (event is KeyDownEvent &&
            event.logicalKey == LogicalKeyboardKey.enter) {
          widget.onTap?.call();
          return KeyEventResult.handled;
        }
        return KeyEventResult.ignored;
      },
      child: GestureDetector(
        behavior: HitTestBehavior.opaque,
        onTap: () {
          Focus.of(context).requestFocus();
          widget.onTap?.call();
        },
        child: AnimatedContainer(
          duration: AppMicroMotion.hover,
          curve: AppMicroMotion.curve,
          // 【不占布局】焦点环画在前景层：不会像普通 border 那样挤压子元素
          // （否则聚焦瞬间图标会位移 1.5px）。
          foregroundDecoration: BoxDecoration(
            borderRadius: BorderRadius.circular(widget.radius),
            border: Border.all(
              color: _focused
                  ? primary.withValues(alpha: AppColors.focusOutlineAlpha)
                  : Colors.transparent,
              width: 1.5,
            ),
          ),
          child: widget.child,
        ),
      ),
    );
  }
}
