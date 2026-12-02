import 'package:flutter/material.dart';

import '../../../../design/interactions/hover.dart';
import '../../../../design/interactions/press.dart';
import '../../../../design/micro_motion.dart';
import '../../../../design/radius.dart';
import '../../../../design/spacing.dart';
import '../../../../design/typography.dart';
import '../../../controllers/network_ui_state.dart';

/// 首页主行动按钮：Floating Action Capsule（240×44）。
///
/// **只消费 [NetworkUiCopy]**（v2.6.2 §5）：文案、加载态、语义全部来自
/// 统一状态解析器，按钮内部不再自行判断连接状态。
class PrimaryActionButton extends StatelessWidget {
  final NetworkUiCopy copy;
  final VoidCallback onConnect;
  final VoidCallback onDisconnect;

  /// 后端是否支持断开。false → Disconnect 置灰（文案已在 [copy] 里显示为
  /// `Not supported`），**不伪造断开**（Phase 1B §13）。
  final bool disconnectEnabled;

  const PrimaryActionButton({
    super.key,
    required this.copy,
    required this.onConnect,
    required this.onDisconnect,
    this.disconnectEnabled = true,
  });

  static const double _width = AppSpacing.primaryButtonWidth;
  static const double _height = AppSpacing.primaryButtonHeight;

  @override
  Widget build(BuildContext context) {
    final capsule = SizedBox(
      width: _width,
      height: _height,
      // 状态切换（Connect ↔ Loading ↔ Disconnect）交叉淡入，不硬切
      child: AnimatedSwitcher(
        duration: AppMicroMotion.page,
        switchInCurve: AppMicroMotion.curve,
        switchOutCurve: AppMicroMotion.curve,
        child: KeyedSubtree(
          key: ValueKey(copy.state),
          child: _buildButton(context),
        ),
      ),
    );

    return AppHover(
      lift: true,
      radius: AppRadius.pill,
      child: AppPress(child: capsule),
    );
  }

  Widget _buildButton(BuildContext context) {
    final shape = RoundedRectangleBorder(
      borderRadius: BorderRadius.circular(AppRadius.pill),
    );
    final sizeStyle = ButtonStyle(
      minimumSize: WidgetStateProperty.all(const Size(_width, _height)),
      shape: WidgetStateProperty.all(shape),
      textStyle: WidgetStateProperty.all(
        const TextStyle(fontSize: AppTypography.body, fontWeight: FontWeight.w600),
      ),
    );

    // 加载态：Detecting / Connecting
    if (copy.busy) {
      // 【场景驱动修复】此前用默认禁用态样式（`onSurface` 12% 背景）：
      // 在「认证卡住 / captcha」场景下，Loading 按钮压在亮色背景图上
      // **几乎完全看不见**（Detecting 同理）。这里显式给出半透明主色底
      // 与 onPrimary 前景，保证 Loading 状态始终可见、尺寸与 Connect 一致。
      // 说明：底色为「主色令牌 + 派生透明度」，未新增 design token。
      final scheme = Theme.of(context).colorScheme;
      final loadingStyle = sizeStyle.copyWith(
        backgroundColor: WidgetStatePropertyAll<Color?>(
          scheme.primary.withValues(alpha: 0.55),
        ),
        foregroundColor: WidgetStatePropertyAll<Color?>(scheme.onPrimary),
      );
      return FilledButton(
        style: loadingStyle,
        onPressed: null,
        child: Row(
          mainAxisAlignment: MainAxisAlignment.center,
          mainAxisSize: MainAxisSize.min,
          children: [
            SizedBox(
              width: 16,
              height: 16,
              child: CircularProgressIndicator(
                strokeWidth: 2,
                color: Theme.of(context).colorScheme.onPrimary,
              ),
            ),
            const SizedBox(width: AppSpacing.sm),
            Text(copy.actionLabel),
          ],
        ),
      );
    }

    // 已连接：次要按钮（Disconnect / 后端不支持时置灰的 Not supported）
    if (copy.state == NetworkUiState.connected) {
      return FilledButton.tonal(
        style: sizeStyle,
        onPressed: disconnectEnabled ? onDisconnect : null,
        child: Text(copy.actionLabel),
      );
    }

    // Disconnected → Connect；Error → Retry
    return FilledButton(
      style: sizeStyle,
      onPressed: onConnect,
      child: Text(copy.actionLabel),
    );
  }
}
