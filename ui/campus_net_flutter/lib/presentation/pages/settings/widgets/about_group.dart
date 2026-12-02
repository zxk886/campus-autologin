import 'package:flutter/material.dart';

import '../../../../app/app_info.dart';
import '../../../../design/typography.dart';
import '../../../widgets/info_group.dart';

/// 关于分组：版本信息 + 关于对话框（文案全部取自 [AppInfo] 单一来源）。
class AboutGroup extends StatelessWidget {
  const AboutGroup({super.key});

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final muted = scheme.onSurface.withValues(alpha: 0.6);

    return InfoGroup(
      title: '关于',
      children: [
        ListTile(
          title: const Text(AppInfo.name),
          subtitle: const Text(AppInfo.tagline),
          subtitleTextStyle: TextStyle(
            fontSize: AppTypography.caption,
            color: muted,
          ),
        ),
        ListTile(
          title: const Text('版本信息'),
          trailing: Text(
            'v${AppInfo.version}',
            style: TextStyle(fontSize: AppTypography.label, color: muted),
          ),
        ),
        ListTile(
          title: const Text('关于本软件'),
          trailing: TextButton(
            onPressed: () => showAboutDialog(
              context: context,
              applicationName: AppInfo.name,
              applicationVersion: AppInfo.version,
              applicationLegalese: AppInfo.legalese,
              children: const [
                Text('${AppInfo.tagline} · ${AppInfo.platform}'),
              ],
            ),
            child: const Text('查看'),
          ),
        ),
      ],
    );
  }
}
