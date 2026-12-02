import 'package:flutter/material.dart';

import '../../../../app/close_behavior.dart';
import '../../../../design/spacing.dart';
import '../../../../design/typography.dart';
import '../../../widgets/info_group.dart';
import '../../../widgets/setting_tile.dart';

/// 高级分组（可折叠：代理设置 / 高级网络）。
class AdvancedSettingsGroup extends StatelessWidget {
  const AdvancedSettingsGroup({super.key});

  @override
  Widget build(BuildContext context) {
    return InfoGroup(
      title: '高级',
      children: [
        /* ---------- 关闭窗口行为（v2.6.1 规格第十六节） ---------- */
        ListenableBuilder(
          listenable: CloseBehavior.instance,
          builder: (context, _) => SettingTile(
            title: '关闭窗口行为',
            subtitle: '点击关闭时的动作（默认最小化到托盘，保持后台运行）',
            trailing: SegmentedButton<bool>(
              segments: const [
                ButtonSegment(value: true, label: Text('最小化到托盘')),
                ButtonSegment(value: false, label: Text('直接退出')),
              ],
              selected: {CloseBehavior.instance.toTray},
              showSelectedIcon: false,
              style: SegmentedButton.styleFrom(
                visualDensity: VisualDensity.compact,
                textStyle: const TextStyle(fontSize: AppTypography.label),
              ),
              onSelectionChanged: (selection) =>
                  CloseBehavior.instance.toTray = selection.first,
            ),
          ),
        ),
        ExpansionTile(
          title: const Text('代理设置', style: TextStyle(fontSize: AppTypography.body)),
          // 【对齐】与「高级网络」及网络信息页统一：展开内容左侧留同量缩进
          tilePadding: const EdgeInsets.symmetric(horizontal: AppSpacing.lg),
          childrenPadding: const EdgeInsets.fromLTRB(
            AppSpacing.lg,
            0,
            AppSpacing.lg,
            AppSpacing.md,
          ),
          children: const [
            SettingTile(
              title: '启用代理',
              subtitle: '通过代理服务器进行认证',
              trailing: _DisabledSwitch(),
            ),
          ],
        ),
        ExpansionTile(
          title: const Text('高级网络', style: TextStyle(fontSize: AppTypography.body)),
          tilePadding: const EdgeInsets.symmetric(horizontal: AppSpacing.lg),
          childrenPadding: const EdgeInsets.fromLTRB(
            AppSpacing.lg,
            0,
            AppSpacing.lg,
            AppSpacing.md,
          ),
          children: const [
            Text(
              'DNS、MTU 等参数将在接入真实网络服务后开放。',
              style: TextStyle(fontSize: AppTypography.label),
            ),
          ],
        ),
      ],
    );
  }
}

/// 预留项开关（暂不可变更，保持视觉一致）。
class _DisabledSwitch extends StatelessWidget {
  const _DisabledSwitch();

  @override
  Widget build(BuildContext context) {
    return Switch(
      value: false,
      onChanged: null,
      materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
    );
  }
}
