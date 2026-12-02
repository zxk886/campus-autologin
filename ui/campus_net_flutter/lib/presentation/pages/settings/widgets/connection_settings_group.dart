import 'package:flutter/material.dart';

import '../../../../core/models/connection_config.dart';
import '../../../widgets/info_group.dart';
import '../../../widgets/setting_tile.dart';

/// 连接分组。
///
/// | 项 | 后端真实行为 | 界面能不能改 |
/// |---|---|---|
/// | 开机启动 | 计划任务（ONLOGON，界面直接建/删） | **能改**（v1.1 GAP-05；开关显示**真实**状态） |
/// | 自动连接 | 守望负责断线自愈 | 首页 / 侧栏 / 托盘三个入口控制（GAP-01/02） |
/// | 失败重试 | 退避 + watchdog（策略冻结） | 不能 —— 重试策略是内部实现，不是 UI 设置项 |
/// | 连接模式 | 后端始终走守望循环 | 不能 —— 后端无 mode 概念 |
///
/// 不能改的那几项**一律置灰**（让它们看起来能改就是"假能力"），
/// 且开关的值显示的是**后端真实状态**（不是本地存的那个可能过期的值）。
class ConnectionSettingsGroup extends StatelessWidget {
  const ConnectionSettingsGroup({
    super.key,
    required this.config,
    required this.autostartOk,
    required this.autostartText,
    required this.autostartMode,
    required this.watchRunning,
    required this.backendAvailable,
    this.autostartError,
    this.onAutostartChanged,
  });

  /// 仅用于显示已存的"连接模式"选择（该控件禁用）。
  final ConnectionConfig config;

  /// 后端真实自启状态（来自 `GET /api/status` 的 `service.autostart_*`）。
  final bool autostartOk;
  final String autostartText;
  final String autostartMode;

  /// 最近一次切换开机自启的失败原因（成功时 null）。
  final String? autostartError;

  /// 切换开机自启；`null` = 本机没有这个能力（开关置灰，不假装能改）。
  ///
  /// 即使有能力，**后端不可用时也置灰**：那意味着真实状态读不到，
  /// 点了只会有一次注定失败的尝试（改完无法确认）。
  final ValueChanged<bool>? onAutostartChanged;

  /// 后端**守望进程**的真实运行状态（`GET /api/status` 的 `watch.running`）。
  ///
  /// 断线自愈就是守望在做 —— 所以"自动连接"这一项显示它，而不是硬编码 `true`：
  /// 守望没在跑的时候还显示"开着"，就是另一种假能力（与"置灰"同样的诚实问题）。
  final bool watchRunning;

  /// 是否取到了后端状态：取不到时不下结论（宁可说"未取到"，也不显示成"关"）。
  final bool backendAvailable;

  @override
  Widget build(BuildContext context) {
    // 开机自启：有实现 + 后端可用才允许改（否则置灰）。
    final canToggleAutostart =
        onAutostartChanged != null && backendAvailable;
    final autostartSubtitle = autostartError != null
        ? autostartError!
        : (autostartText.isEmpty
            ? 'Managed by Campus Link service（未取到后端状态）'
            : 'Managed by ${_ownerLabel(autostartMode)} · $autostartText');

    return InfoGroup(
      title: '连接',
      children: [
        SettingTile(
          title: '自动连接',
          subtitle: !backendAvailable
              ? 'Automatic recovery is managed by Campus Link backend'
                  '（未取到后端状态）'
              : (watchRunning
                  ? 'Automatic recovery is managed by Campus Link backend'
                      '（守望运行中）'
                  : 'Automatic recovery is managed by Campus Link backend'
                      '（守望未运行）'),
          trailing: Switch(
            // 断线自愈由**守望**在跑，所以这里显示的就是守望的真实状态；
            // 取不到后端状态时显示 false + 副标题说明"未取到"，绝不当成"开着"。
            // 控制入口在首页 / 侧栏 / 托盘（GAP-01/02），这里只报状态。
            value: watchRunning,
            onChanged: null,
            materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
          ),
        ),
        SettingTile(
          title: '开机启动',
          subtitle: autostartSubtitle,
          trailing: Switch(
            // v1.1 GAP-05：值 = 后端判定的**真实**自启状态（开机后真的会不会跑）。
            value: autostartOk,
            onChanged: canToggleAutostart ? onAutostartChanged : null,
            materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
          ),
        ),
        SettingTile(
          title: '失败重试',
          subtitle: 'Managed by backend（重试策略已冻结，界面不可改）',
          trailing: Switch(
            value: true, // 后端确实会退避重试（策略冻结）
            onChanged: null,
            materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
          ),
        ),
        SettingTile(
          title: '连接模式',
          // 后端没有 mode 概念，也不在任何路线图里 → 说清楚"不支持"，
          // 不用 "Coming later" 这种暗示"以后能用"的含糊表述。
          subtitle: 'Not supported（后端无连接模式概念，界面不可改）',
          trailing: SegmentedButton<ConnectionMode>(
            style: SegmentedButton.styleFrom(
              visualDensity: VisualDensity.compact,
            ),
            segments: const [
              ButtonSegment(value: ConnectionMode.auto, label: Text('自动')),
              ButtonSegment(value: ConnectionMode.manual, label: Text('手动')),
            ],
            selected: {config.mode},
            onSelectionChanged: null, // 禁用：后端没有 mode 概念
          ),
        ),
      ],
    );
  }

  /// 自启方式 → 归属文案（后端给的是封闭词表 service / task / both / none）。
  static String _ownerLabel(String mode) {
    switch (mode) {
      case 'service':
        return 'Windows 服务';
      case 'task':
        return '计划任务';
      case 'both':
        return '服务 + 计划任务';
      default:
        return 'Campus Link service';
    }
  }
}
