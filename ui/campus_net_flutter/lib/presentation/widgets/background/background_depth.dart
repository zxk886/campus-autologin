import 'package:flutter/material.dart';

/// 背景景深（极弱视差）。
///
/// 鼠标移动时背景图片位移 **±3px**，UI 保持固定，营造空间层次。
/// 关键性能约束：
/// - 独立 StatefulWidget，只包裹背景图片层，鼠标移动仅重建该子树
/// - 位移走 `Transform.translate`（合成层位移，不触发重绘）
/// - 内层 `RepaintBoundary` 隔离，避免侧栏 BackdropFilter 反复重算模糊
/// - 位移量小于阈值时不 setState，降低高频事件开销
class BackgroundDepth extends StatefulWidget {
  final Widget child;

  /// 最大位移像素
  final double amount;

  const BackgroundDepth({
    super.key,
    required this.child,
    this.amount = 3,
  });

  @override
  State<BackgroundDepth> createState() => _BackgroundDepthState();
}

class _BackgroundDepthState extends State<BackgroundDepth> {
  double _dx = 0;
  double _dy = 0;

  void _onHover(PointerEvent event) {
    final box = context.findRenderObject();
    if (box is! RenderBox || !box.hasSize) return;

    final size = box.size;
    if (size.width == 0 || size.height == 0) return;

    // 归一化到 -1 ~ 1，取反得到视差方向
    final nx = (event.localPosition.dx / size.width) * 2 - 1;
    final ny = (event.localPosition.dy / size.height) * 2 - 1;
    final dx = -nx * widget.amount;
    final dy = -ny * widget.amount;

    // 节流：位移变化过小则不重建
    if ((dx - _dx).abs() < 0.15 && (dy - _dy).abs() < 0.15) return;
    setState(() {
      _dx = dx;
      _dy = dy;
    });
  }

  void _onExit() {
    if (_dx == 0 && _dy == 0) return;
    setState(() {
      _dx = 0;
      _dy = 0;
    });
  }

  @override
  Widget build(BuildContext context) {
    return MouseRegion(
      onHover: _onHover,
      onExit: (_) => _onExit(),
      child: Transform.translate(
        offset: Offset(_dx, _dy),
        child: RepaintBoundary(child: widget.child),
      ),
    );
  }
}
