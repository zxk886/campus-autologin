import 'package:flutter/material.dart';

import '../../../../core/models/connection_config.dart';
import '../../../widgets/info_group.dart';
import '../../../widgets/setting_tile.dart';

/// 网络检测分组：检测间隔滑块（5–60 秒）。
class NetworkSettingsGroup extends StatelessWidget {
  final ConnectionConfig config;
  final ValueChanged<ConnectionConfig> onChanged;

  const NetworkSettingsGroup({
    super.key,
    required this.config,
    required this.onChanged,
  });

  @override
  Widget build(BuildContext context) {
    return InfoGroup(
      title: '网络检测（本地）',
      children: [
        SettingTile(
          title: '检测间隔',
          // Phase 2：明确口径 —— 这是 **UI 轮询间隔**，后端健康检查节奏由后端自己定
          // （5s worker tick / 60s health cadence 都是后端内部策略，界面改不了也不该改）
          subtitle: '仅影响 UI 轮询后端的间隔（当前 ${config.checkIntervalSec} 秒）；'
              '不改变后端健康检查节奏',
          trailing: SizedBox(
            width: 180,
            child: Slider(
              value: config.checkIntervalSec.toDouble(),
              min: 5,
              max: 60,
              divisions: 55,
              label: '${config.checkIntervalSec} 秒',
              onChanged: (v) =>
                  onChanged(config.copyWith(checkIntervalSec: v.round())),
            ),
          ),
        ),
      ],
    );
  }
}
