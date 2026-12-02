import 'package:flutter/material.dart';

import '../../../../design/colors.dart';
import '../../../../design/radius.dart';
import '../../../../design/spacing.dart';
import '../../../../design/typography.dart';
import '../../../widgets/background/background_config.dart';
import '../../../widgets/background/image_background.dart';
import '../../../widgets/info_group.dart';
import '../../../widgets/setting_tile.dart';

/// 外观分组（v2.6.1 规格第十五节）。
///
/// 背景图片 / 可拖动焦点预览 / 缩放 / 额外遮罩 / Text Enhancement /
/// Personalization（个性化名称）/ 恢复默认。
class AppearanceSettingsGroup extends StatefulWidget {
  final BackgroundConfig background;
  final ValueChanged<BackgroundConfig> onChanged;
  final VoidCallback onReset;

  /// 个性化名称输入
  final TextEditingController nicknameCtrl;
  final ValueChanged<String> onNicknameChanged;

  /// 当前展示名（留空时为 Personal Edition）——统一来自控制器的 `displayName`
  final String displayName;

  /// Text Enhancement 强度
  final double textContrast;
  final ValueChanged<double> onTextContrastChanged;

  /// 收纳一张本地图片作为背景（复制到 AppData 副本），返回是否成功
  final Future<bool> Function(String path) onAdoptBackground;

  const AppearanceSettingsGroup({
    super.key,
    required this.background,
    required this.onChanged,
    required this.onReset,
    required this.nicknameCtrl,
    required this.onNicknameChanged,
    required this.displayName,
    required this.textContrast,
    required this.onTextContrastChanged,
    required this.onAdoptBackground,
  });

  @override
  State<AppearanceSettingsGroup> createState() =>
      _AppearanceSettingsGroupState();
}

class _AppearanceSettingsGroupState extends State<AppearanceSettingsGroup> {
  late final TextEditingController _pathCtrl;

  @override
  void initState() {
    super.initState();
    _pathCtrl = TextEditingController();
  }

  @override
  void dispose() {
    _pathCtrl.dispose();
    super.dispose();
  }

  Future<void> _applyPath() async {
    final path = _pathCtrl.text.trim();
    if (path.isEmpty) return;

    final ok = await widget.onAdoptBackground(path);
    if (!mounted) return;

    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(ok ? '背景已更新' : '图片不可用，已保持原背景'),
        behavior: SnackBarBehavior.floating,
        duration: const Duration(seconds: 2),
      ),
    );
    if (ok) _pathCtrl.clear();
  }

  @override
  Widget build(BuildContext context) {
    final bg = widget.background;

    return InfoGroup(
      title: '外观',
      children: [
        /* ---------- 背景图片 + 可拖动焦点预览 ---------- */
        Padding(
          padding: const EdgeInsets.all(AppSpacing.lg),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Text('背景图片', style: TextStyle(fontSize: AppTypography.body)),
              const SizedBox(height: AppSpacing.sm),
              _FocusPreview(
                config: bg,
                onChanged: widget.onChanged,
              ),
              const SizedBox(height: AppSpacing.sm),
              Text(
                // 状态球已在 v2.6.3 整层移除：此处不能再宣称虚线是「状态球区域」
                '拖动圆点调整焦点 · 虚线为侧栏覆盖区域（内容区不受影响）',
                style: TextStyle(
                  fontSize: AppTypography.caption,
                  color: Theme.of(context)
                      .colorScheme
                      .onSurface
                      .withValues(alpha: 0.6),
                ),
              ),
            ],
          ),
        ),

        /* ---------- 应用本地图片（生命周期：复制到 AppData 副本） ---------- */
        SettingTile(
          title: '使用本地图片',
          subtitle: '填入图片完整路径后应用（会自动复制到应用目录）',
          trailing: SizedBox(
            width: 240,
            child: Row(
              children: [
                Expanded(
                  child: TextField(
                    controller: _pathCtrl,
                    style: const TextStyle(fontSize: AppTypography.label),
                    decoration: const InputDecoration(
                      hintText: 'C:\\图片\\bg.png',
                      hintStyle: TextStyle(fontSize: AppTypography.label),
                      contentPadding:
                          EdgeInsets.symmetric(horizontal: 10, vertical: 8),
                    ),
                    onSubmitted: (_) => _applyPath(),
                  ),
                ),
                const SizedBox(width: AppSpacing.sm),
                TextButton(
                  onPressed: _applyPath,
                  child: const Text('应用'),
                ),
              ],
            ),
          ),
        ),

        /* ---------- 缩放 ---------- */
        SettingTile(
          title: '图片缩放',
          subtitle: '当前 ${bg.scale.toStringAsFixed(2)}×（放大可避开边缘裁切）',
          trailing: SizedBox(
            width: 180,
            child: Slider(
              value: bg.scale.clamp(1.0, 1.6),
              min: 1.0,
              max: 1.6,
              divisions: 12,
              label: '${bg.scale.toStringAsFixed(2)}×',
              onChanged: (v) => widget.onChanged(bg.copyWith(scale: v)),
            ),
          ),
        ),

        /* ---------- 额外遮罩 ---------- */
        SettingTile(
          title: '额外遮罩',
          subtitle:
              '当前 ${(bg.overlayOpacity * 100).round()}%（在各页面基准遮罩之上叠加）',
          trailing: SizedBox(
            width: 180,
            child: Slider(
              value: bg.overlayOpacity.clamp(0.0, 0.15),
              min: 0.0,
              max: 0.15,
              divisions: 15,
              label: '${(bg.overlayOpacity * 100).round()}%',
              onChanged: (v) => widget.onChanged(bg.copyWith(overlayOpacity: v)),
            ),
          ),
        ),

        /* ---------- Text Enhancement ---------- */
        SettingTile(
          title: '文字增强 (Text Enhancement)',
          subtitle:
              '当前 ${(widget.textContrast * 100).round()}%（微弱投影 + 极轻描边，默认低强度）',
          trailing: SizedBox(
            width: 180,
            child: Slider(
              value: widget.textContrast.clamp(0.0, 1.0),
              divisions: 20,
              label: '${(widget.textContrast * 100).round()}%',
              onChanged: widget.onTextContrastChanged,
            ),
          ),
        ),

        /* ---------- Personalization ---------- */
        SettingTile(
          title: 'Nickname',
          subtitle:
              '当前：${widget.displayName}（仅此处展示，永不改变标题栏品牌）',
          trailing: SizedBox(
            width: 160,
            child: TextField(
              controller: widget.nicknameCtrl,
              onChanged: widget.onNicknameChanged,
              style: const TextStyle(fontSize: AppTypography.label),
              decoration: const InputDecoration(
                hintText: '你的名字',
                hintStyle: TextStyle(fontSize: AppTypography.label),
                contentPadding:
                    EdgeInsets.symmetric(horizontal: 12, vertical: 8),
              ),
            ),
          ),
        ),

        /* ---------- 恢复默认 ---------- */
        SettingTile(
          title: '恢复默认',
          subtitle: '还原默认背景、焦点与缩放',
          onTap: widget.onReset,
          trailing: const Icon(Icons.restart_alt_outlined, size: 18),
        ),
      ],
    );
  }
}

/// 可拖动焦点的背景预览（缩略图，低开销解码）。
class _FocusPreview extends StatelessWidget {
  final BackgroundConfig config;
  final ValueChanged<BackgroundConfig> onChanged;

  const _FocusPreview({required this.config, required this.onChanged});

  static const double _height = AppSpacing.backgroundPreviewHeight;

  void _handleDrag(Offset local, Size size) {
    final nx = ((local.dx / size.width) * 2 - 1).clamp(-1.0, 1.0);
    final ny = ((local.dy / size.height) * 2 - 1).clamp(-1.0, 1.0);
    onChanged(config.copyWith(alignment: Alignment(nx, ny)));
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;

    return ClipRRect(
      borderRadius: BorderRadius.circular(AppRadius.md),
      child: SizedBox(
        height: _height,
        width: double.infinity,
        child: LayoutBuilder(
          builder: (context, constraints) {
            final size = Size(constraints.maxWidth, _height);
            final dotX = (config.alignment.x + 1) / 2 * size.width;
            final dotY = (config.alignment.y + 1) / 2 * size.height;

            return GestureDetector(
              behavior: HitTestBehavior.opaque,
              onPanDown: (d) => _handleDrag(d.localPosition, size),
              onPanUpdate: (d) => _handleDrag(d.localPosition, size),
              child: MouseRegion(
                cursor: SystemMouseCursors.grab,
                child: Stack(
                  fit: StackFit.expand,
                  children: [
                    if (config.hasImage)
                      ImageBackground(
                        path: config.imagePath!,
                        alignment: config.alignment,
                        scale: config.scale,
                        isAsset: config.isAsset,
                        cacheWidth: 480, // 预览走缩略图，避免整图重解码
                      )
                    else
                      ColoredBox(color: scheme.surfaceContainerHighest),

                    // UI Safe Zone：1px 虚线（纯 Widget，无 CustomPainter）
                    _SafeZoneOverlay(
                      color: scheme.onSurface
                          .withValues(alpha: AppColors.safeZoneAlpha),
                    ),

                    // 焦点圆点
                    Positioned(
                      left: dotX - 7,
                      top: dotY - 7,
                      child: Container(
                        width: 14,
                        height: 14,
                        decoration: BoxDecoration(
                          shape: BoxShape.circle,
                          color: scheme.primary,
                          border: Border.all(color: Colors.white, width: 2),
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            );
          },
        ),
      ),
    );
  }
}

/// UI Safe Zone 预览（v2.6.2 §13 / §20；v2.6.3 §34 精简）。
///
/// **不使用 `CustomPainter`**（当前全项目 CustomPainter = 0）：虚线由
/// 1px 线段拼接而成，`dash = 4`、`gap = 4`、透明度取 `AppColors.safeZoneAlpha`。
///
/// - **Sidebar Safe Zone**：左侧固定侧栏覆盖区的边界虚线
///
/// 【清理】原先按 `144px` 画的「状态球区域虚线方框」已移除：首页状态球在
/// §26 整层删除，该方框会为**已不存在的组件**占位（幽灵引导）。内容避让仍由
/// Composition Shift（±24px，`AppSpacing.compositionShift`）负责，不在预览里画框。
///
/// 目标：用户平时几乎注意不到。
class _SafeZoneOverlay extends StatelessWidget {
  final Color color;

  const _SafeZoneOverlay({required this.color});

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, constraints) {
        final width = constraints.maxWidth;
        final height = constraints.maxHeight;

        final sidebarWidth =
            width * (AppSpacing.sidebarWidth / AppSpacing.windowWidth);

        final step = AppSpacing.safeZoneDash + AppSpacing.safeZoneGap;
        final columnCount = (height / step).floor();

        return Stack(
          children: [
            // ① Sidebar Safe Zone（侧栏永不移动）
            Positioned(
              left: sidebarWidth,
              top: 0,
              bottom: 0,
              child: _DashedLine(
                axis: Axis.vertical,
                count: columnCount,
                color: color,
              ),
            ),

          ],
        );
      },
    );
  }
}

/// 极轻虚线：1px 宽，线段 / 间隔取 Safe Zone 令牌。
class _DashedLine extends StatelessWidget {
  final Axis axis;
  final int count;
  final Color color;

  const _DashedLine({
    required this.axis,
    required this.count,
    required this.color,
  });

  @override
  Widget build(BuildContext context) {
    final vertical = axis == Axis.vertical;

    return Flex(
      direction: axis,
      mainAxisSize: MainAxisSize.min,
      children: [
        for (var i = 0; i < count; i++) ...[
          if (i > 0)
            SizedBox(
              width: vertical ? 0 : AppSpacing.safeZoneGap,
              height: vertical ? AppSpacing.safeZoneGap : 0,
            ),
          SizedBox(
            width: vertical ? 1 : AppSpacing.safeZoneDash,
            height: vertical ? AppSpacing.safeZoneDash : 1,
            child: ColoredBox(color: color),
          ),
        ],
      ],
    );
  }
}
