import 'package:flutter/material.dart';

import '../../design/micro_motion.dart';
import '../../design/motion.dart';
import '../widgets/kai_logo.dart';

/// Personal Splash 启动动画（总时长 < 1000ms）。
///
/// 流程：
/// ```
/// 黑色 → 个人背景图出现 → KAI Logo 形成 → 淡出进入主页
/// ```
/// 使用单个 AnimationController + Interval 分段，播放完即移除遮罩
/// （非常驻，不产生额外开销）。
class PersonalSplash extends StatefulWidget {
  final Widget child;

  const PersonalSplash({super.key, required this.child});

  @override
  State<PersonalSplash> createState() => _PersonalSplashState();
}

class _PersonalSplashState extends State<PersonalSplash>
    with SingleTickerProviderStateMixin {
  static const Duration _total = AppMicroMotion.splash;

  late final AnimationController _controller;
  late final Animation<double> _backgroundIn;
  late final Animation<double> _logoIn;
  late final Animation<double> _logoOut;
  bool _done = false;

  @override
  void initState() {
    super.initState();
    _controller = AnimationController(vsync: this, duration: _total);

    _backgroundIn = CurvedAnimation(
      parent: _controller,
      curve: const Interval(0.0, 0.35, curve: Curves.easeOut),
    );
    _logoIn = CurvedAnimation(
      parent: _controller,
      curve: const Interval(0.3, 0.7, curve: AppMotion.standard),
    );
    _logoOut = CurvedAnimation(
      parent: _controller,
      curve: const Interval(0.7, 1.0, curve: Curves.easeIn),
    );

    _controller.addStatusListener((status) {
      if (status == AnimationStatus.completed && mounted) {
        setState(() => _done = true);
      }
    });
    _controller.forward();
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Stack(
      fit: StackFit.expand,
      children: [
        widget.child,
        if (!_done) _buildOverlay(),
      ],
    );
  }

  Widget _buildOverlay() {
    return AnimatedBuilder(
      animation: _controller,
      builder: (context, _) {
        final bg = _backgroundIn.value;
        final logoVisible = _logoIn.value * (1 - _logoOut.value);

        return Stack(
          fit: StackFit.expand,
          children: [
            // 黑色幕布淡出 → 露出个人背景图
            Opacity(
              opacity: (1 - bg).clamp(0.0, 1.0),
              child: const ColoredBox(color: Colors.black),
            ),
            // KAI Logo 形成后淡出
            if (logoVisible > 0.01)
              Opacity(
                opacity: logoVisible.clamp(0.0, 1.0),
                child: Center(
                  child: Transform.scale(
                    scale: 0.9 + 0.1 * _logoIn.value,
                    child: const KaiLogo(size: 88),
                  ),
                ),
              ),
          ],
        );
      },
    );
  }
}
