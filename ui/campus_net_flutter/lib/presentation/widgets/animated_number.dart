import 'package:flutter/material.dart';

import '../../design/motion.dart';

/// 数字平滑过渡（TweenAnimationBuilder），用于延迟 / 速率等实时数值。
class AnimatedNumber extends StatefulWidget {
  final int value;
  final String suffix;
  final TextStyle? style;

  const AnimatedNumber({
    super.key,
    required this.value,
    this.suffix = '',
    this.style,
  });

  @override
  State<AnimatedNumber> createState() => _AnimatedNumberState();
}

class _AnimatedNumberState extends State<AnimatedNumber> {
  int _old = 0;

  @override
  void didUpdateWidget(covariant AnimatedNumber oldWidget) {
    if (oldWidget.value != widget.value) _old = oldWidget.value;
    super.didUpdateWidget(oldWidget);
  }

  @override
  Widget build(BuildContext context) {
    return TweenAnimationBuilder<int>(
      tween: IntTween(begin: _old, end: widget.value),
      duration: AppMotion.slow,
      builder: (_, value, _) =>
          Text('$value${widget.suffix}', style: widget.style),
    );
  }
}
