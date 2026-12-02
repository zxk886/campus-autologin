import 'package:flutter/material.dart';

import '../../../../core/models/connection_config.dart';
import '../../../widgets/info_group.dart';
import '../../../widgets/setting_tile.dart';

/// 日志分组：保存开关 + 保存时间。
class LogSettingsGroup extends StatelessWidget {
  final ConnectionConfig config;
  final ValueChanged<ConnectionConfig> onChanged;

  const LogSettingsGroup({
    super.key,
    required this.config,
    required this.onChanged,
  });

  @override
  Widget build(BuildContext context) {
    return InfoGroup(
      title: '日志',
      children: [
        SettingTile(
          title: '保存日志',
          // Phase 2：日志由**后端**写（data/autologin.log），没有"日志开关"接口 →
          // 开关置灰，值显示后端真实行为（确实在写），归属写在副标题里。
          subtitle: 'Managed by backend（后端自己写 data/autologin.log）',
          trailing: Switch(
            value: true,
            onChanged: null,
            materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
          ),
        ),
        SettingTile(
          title: '保存时间',
          subtitle: 'Not supported（后端日志按行数滚动，无保留期设置）',
          trailing: SizedBox(
            width: 140,
            child: DropdownMenu<String>(
              initialSelection: '7天',
              // 【诚实控件】此前可点但 onSelected 为空 —— 看起来像设置项却不生效；
              // 与「代理设置 → 启用代理」的禁用开关保持一致：预留即为禁用。
              enabled: false,
              requestFocusOnTap: false,
              dropdownMenuEntries: const [
                DropdownMenuEntry(value: '7天', label: '7 天'),
                DropdownMenuEntry(value: '30天', label: '30 天'),
                DropdownMenuEntry(value: '永久', label: '永久'),
              ],
            ),
          ),
        ),
      ],
    );
  }
}
