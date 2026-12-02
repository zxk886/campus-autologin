import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../app/navigation/app_navigation.dart';
import '../../../design/interactions/focus.dart';
import '../../../design/micro_motion.dart';
import '../../../design/radius.dart';
import '../../../design/spacing.dart';
import '../../../design/typography.dart';
import '../../controllers/app_controller.dart';
import '../../controllers/network_ui_state.dart';
import '../../widgets/animated_number.dart';
import '../../widgets/app_tooltip.dart';
import '../../widgets/composition_shift.dart';

import 'widgets/network_preference_rows.dart';
import 'widgets/primary_action_button.dart';

/// Network Center（v2.6.3 重排版）。
///
/// ```
///              Campus Network              ← 12px 弱化小标签
///              （32）
///              Campus WiFi                ← 状态行（16px / w600 / 状态色，唯一状态锚点）
///              （8）
///              10.xx.xx.xx    12 ms       ← 辅助指标（小标签 + 等宽数值）
///              （28）
///              [ Connect ]                ← 唯一主行动（240×44）
///              （28）
///              ─────────────
///              Auto Connect          ON
///              Last Connected     08:20
/// ```
/// 原则：同一信息只出现一次；背景图片优先，UI 不遮挡主体；不引入任何图形元素。
class DashboardPage extends StatelessWidget {
  const DashboardPage({super.key});

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<AppController>();
    final scheme = Theme.of(context).colorScheme;

    // 统一的 UI 状态表达（业务枚举保持 4 态，检测中由 UI 层推导）
    // Error 时带上真实失败原因（controller.lastError），不再显示写死的文案
    //
    // 【Phase 1】`networkName` 传真实 SSID：Connected 时状态行显示的就是后端
    // `status.network.ssid`（浅探测拿到占位串时控制器会保留上一次已知真值，
    // 都没有则回落到默认文案，不会显示"未检测"这种后端内部占位）。
    final ui = NetworkUiStateResolver.resolve(
      controller.status,
      isDetecting: controller.isDetecting,
      networkName: controller.ssid,
      errorMessage: controller.lastError,
      disconnectSupported: controller.disconnectSupported,
    );

    // 文字对比度（可在 设置 → 外观 调整）
    final contrast = controller.textContrast;
    final textShadow = AppTypography.shadowFor(contrast);
    final mutedAlpha = AppTypography.alphaFor(contrast);

    return CustomScrollView(
      slivers: [
        SliverFillRemaining(
          hasScrollBody: false,
          child: Align(
            alignment: const Alignment(0, -0.1),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 420),
              child: Padding(
                padding: EdgeInsets.only(
                  // Composition Zones：内容视觉中心按焦点位置微偏（±24px）
                  left: AppSpacing.xl + CompositionShift.offsetFor(
                    controller.background.alignment.x,
                  ),
                  right: AppSpacing.xl - CompositionShift.offsetFor(
                    controller.background.alignment.x,
                  ),
                  top: AppSpacing.lg,
                  bottom: AppSpacing.lg,
                ),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    /* ---------- 顶部小标题 ---------- */
                    Text(
                      'Campus Network',
                      style: TextStyle(
                        fontSize: AppTypography.caption,
                        letterSpacing: 0.6,
                        color: scheme.onSurface.withValues(alpha: mutedAlpha),
                        shadows: textShadow,
                      ),
                    ),
                    const SizedBox(height: AppSpacing.xxl),

                    /* ---------- 状态行（唯一状态锚点，v2.6.3 重排） ----------
                       不再有状态球 / 状态大字；本行同时承担「状态 + 网络名」：
                       - Connected → 网络名（Campus WiFi），状态色 Success
                       - Detecting → Detecting campus network…，Primary
                       - Disconnected → No campus network，Secondary Text
                       - Error → 失败原因，Error
                       颜色随状态平滑过渡（350ms），文字本身不做位移。 */
                    AnimatedDefaultTextStyle(
                      duration: AppMicroMotion.state,
                      curve: AppMicroMotion.curve,
                      style: TextStyle(
                        fontSize: AppTypography.sectionTitle,
                        fontWeight: FontWeight.w600,
                        color: ui.color,
                        shadows: textShadow,
                      ),
                      // 【防溢出】失败原因可能很长（来自真实认证结果）：
                      // 单行省略，绝不允许换行把下方内容推走（§五.2）。
                      child: Text(
                        ui.subtitle,
                        textAlign: TextAlign.center,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                    const SizedBox(height: AppSpacing.sm),

                    /* ---------- 辅助信息（单行，小标签，不做 Card） ---------- */
                    _MetricsRow(
                      ip: _hasValue(controller.ip)
                          ? controller.ip
                          : 'Not available',
                      latencyMs: controller.latency,
                      contrast: contrast,
                      detecting: controller.isDetecting,
                      onRecheck: controller.recheckNetwork,
                    ),
                    const SizedBox(height: AppSpacing.sectionGap),

                    /* ---------- 底部主行动 ---------- */
                    PrimaryActionButton(
                      copy: ui,
                      onConnect: () {
                        final credential = controller.credential;
                        if (credential != null) {
                          controller.connect(credential);
                        } else {
                          controller.setPage(AppPage.connection);
                        }
                      },
                      onDisconnect: controller.disconnect,
                      disconnectEnabled: controller.disconnectSupported,
                    ),
                    const SizedBox(height: AppSpacing.sectionGap),

                    /* ---------- 偏好 ---------- */
                    Divider(color: scheme.outline, height: 1),
                    const SizedBox(height: AppSpacing.md),
                    PreferenceToggleRow(
                      title: 'Auto Connect',
                      // 显示的是**真实守望状态**（不是本地意图）—— GAP-01：
                      // 只读 settings 里的 bool 曾让"按钮 ON、守望没跑"成为常态。
                      value: controller.autoConnectOn,
                      contrast: contrast,
                      onChanged: (v) => controller.setAutoConnect(v),
                    ),
                    const SizedBox(height: AppSpacing.sm),
                    Divider(color: scheme.outline, height: 1),
                    const SizedBox(height: AppSpacing.md),
                    PreferenceInfoRow(
                      title: 'Last Connected',
                      value: _formatLastConnected(controller.lastConnectedAt),
                      contrast: contrast,
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ],
    );
  }

  /// 判断指标是否有有效值（空状态不使用「-」）。
  bool _hasValue(String? v) {
    if (v == null) return false;
    final s = v.trim();
    return s.isNotEmpty && s != '—' && s != '-';
  }

  /// 最近连接时间：今天显示「Today HH:mm」，否则「MM-DD HH:mm」。
  ///
  /// 【Fix #8-2】原实现输出中文「今天」，与首页全英文文案（Campus Network /
  /// Auto Connect / Last Connected）混排；统一为英文，保持一致。
  String _formatLastConnected(DateTime? time) {
    if (time == null) return 'No record yet';
    String p(int n) => n.toString().padLeft(2, '0');
    final hm = '${p(time.hour)}:${p(time.minute)}';
    final now = DateTime.now();
    final isToday = time.year == now.year &&
        time.month == now.month &&
        time.day == now.day;
    return isToday ? 'Today $hm' : '${p(time.month)}-${p(time.day)} $hm';
  }
}

/// 辅助信息行：IP 与延迟并列一行，数值等宽、标签极小，行尾带「重新检测」。
///
/// 行尾微按钮是 `NetworkUiState.detecting`（Checking network）的**唯一可达入口**：
/// 点击走 `AppController.recheckNetwork()` —— 接了真实后端时它触发一次**深探测**
/// （`GET /api/status?deep=true`），Mock/预览路径仍是本地模拟；检测中换成同尺寸
/// 转圈，命中区与相邻元素不发生位移。
class _MetricsRow extends StatelessWidget {
  final String ip;
  final int latencyMs;
  final double contrast;
  final bool detecting;
  final VoidCallback onRecheck;

  const _MetricsRow({
    required this.ip,
    required this.latencyMs,
    required this.contrast,
    required this.detecting,
    required this.onRecheck,
  });

  @override
  Widget build(BuildContext context) {
    // 【Fix #8-1】未连接时 latency 为 0：不能显示「0 ms」（假数据），
    // 与 IP 一致地显示可读空状态文案。
    final hasLatency = latencyMs > 0;

    // 【压力测试驱动修复】两个指标改为 Flexible（loose）：字体偏宽
    // （不同字体回退 / 本地化）时自动收缩省略，而不是横向溢出。
    // 正常字体下每个 Flexible 仍取自身固有宽度 → 视觉与之前完全一致。
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Flexible(
          child: _MiniMetric(label: 'IP', value: ip, contrast: contrast),
        ),
        const SizedBox(width: AppSpacing.xl),
        Flexible(
          // 【Phase 1】后端没有 latency 字段：这里的数值是**客户端实测**的
          // 一次 HTTP 往返（不是后端上报值）。用 tooltip 把口径写清楚 ——
          // 显示样式与之前完全一致，不改视觉。
          child: AppTooltip(
            message: 'Latency：客户端实测的一次本地 HTTP 往返（非后端上报值）',
            child: _MiniMetric(
              label: 'Latency',
              value: hasLatency ? '$latencyMs ms' : 'Not available',
              contrast: contrast,
              animated: hasLatency,
            ),
          ),
        ),
        const SizedBox(width: AppSpacing.sm),
        _RecheckButton(
          detecting: detecting,
          contrast: contrast,
          onTap: onRecheck,
        ),
      ],
    );
  }
}

/// 「重新检测网络」微按钮：14px 图标 / 24×24 命中区 / 与状态文字同一投影。
///
/// 套用 [AppFocus]：可 Tab 聚焦 + Enter 触发（键盘可达），
/// 聚焦描边取 `AppColors.focusOutlineAlpha`。
class _RecheckButton extends StatefulWidget {
  final bool detecting;
  final double contrast;
  final VoidCallback onTap;

  const _RecheckButton({
    required this.detecting,
    required this.contrast,
    required this.onTap,
  });

  @override
  State<_RecheckButton> createState() => _RecheckButtonState();
}

class _RecheckButtonState extends State<_RecheckButton> {
  bool _hover = false;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final shadow = AppTypography.shadowFor(widget.contrast);
    final busy = widget.detecting;
    final alpha = busy ? 0.9 : (_hover ? 0.92 : 0.55);

    return AppTooltip(
      message: busy ? '正在检测网络…' : '重新检测网络',
      child: AppFocus(
        onTap: busy ? null : widget.onTap,
        radius: AppRadius.sm,
        child: MouseRegion(
          cursor: busy ? SystemMouseCursors.basic : SystemMouseCursors.click,
          onEnter: (_) => setState(() => _hover = true),
          onExit: (_) => setState(() => _hover = false),
          child: SizedBox(
            width: 24,
            height: 24,
            child: Center(
              child: busy
                  ? SizedBox(
                      width: 13,
                      height: 13,
                      child: CircularProgressIndicator(
                        strokeWidth: 1.6,
                        color: scheme.primary,
                      ),
                    )
                  : Icon(
                      Icons.refresh,
                      size: 14,
                      color: scheme.onSurface.withValues(alpha: alpha),
                      shadows: shadow,
                    ),
            ),
          ),
        ),
      ),
    );
  }
}

/// 单个辅助指标：极小标签 + 等宽数值，**同行**呈现（v2.6.2 §7）。
///
/// 格式：`IP  10.xx.xx.xx` / `Latency  12 ms`
class _MiniMetric extends StatelessWidget {
  final String label;
  final String value;
  final double contrast;
  final bool animated;

  const _MiniMetric({
    required this.label,
    required this.value,
    required this.contrast,
    this.animated = false,
  });

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final shadow = AppTypography.shadowFor(contrast);
    final labelAlpha = AppTypography.alphaFor(contrast);
    final valueAlpha = AppTypography.alphaFor(contrast, min: 0.8, max: 1.0);

    final valueStyle = AppTypography.mono(
      size: AppTypography.label,
      color: scheme.onSurface.withValues(alpha: valueAlpha),
      shadows: shadow,
    );

    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        // 标签：Segoe UI，极小、弱化
        Text(
          label,
          style: TextStyle(
            fontSize: AppTypography.nano,
            color: scheme.onSurface.withValues(alpha: labelAlpha),
            shadows: shadow,
          ),
        ),
        const SizedBox(width: AppSpacing.sm),
        // 数值：JetBrains Mono
        // 【防溢出】限定最大宽度（≈18 字符）+ 单行省略 + 可收缩：
        // 异常长的 IP / 文案不会把指标行推出内容区。
        Flexible(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 140),
            child: animated
                ? AnimatedNumber(
                    value: int.tryParse(value.split(' ').first) ?? 0,
                    suffix: ' ms',
                    style: valueStyle,
                  )
                : Text(
                    value,
                    style: valueStyle,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
          ),
        ),
      ],
    );
  }
}
