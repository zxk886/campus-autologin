import 'package:flutter/material.dart';

import '../../design/motion.dart';

/// 统一 Tooltip。
///
/// 桌面规范要求：所有图标按钮必须有 Tooltip，且延迟统一为 500ms
/// （时长取自 [AppMotion.tooltipWait]，不在 UI 层硬编码）。
class AppTooltip extends StatelessWidget {
  final String message;
  final Widget child;

  const AppTooltip({
    super.key,
    required this.message,
    required this.child,
  });

  @override
  Widget build(BuildContext context) {
    return Tooltip(
      message: message,
      waitDuration: AppMotion.tooltipWait,
      child: child,
    );
  }
}
