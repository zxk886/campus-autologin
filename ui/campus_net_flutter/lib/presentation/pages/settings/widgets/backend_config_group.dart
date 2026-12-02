import 'package:flutter/material.dart';

import '../../../../core/models/backend_config_snapshot.dart';
import '../../../../design/typography.dart';
import '../../../widgets/app_tooltip.dart';
import '../../../widgets/info_group.dart';
import '../../../widgets/setting_tile.dart';

/// 后端**生效配置**分组（Phase 2 · **只读**）。
///
/// 数据来自 `GET /api/config`（后端唯一真相：命令行 > 环境变量 > config.json > 默认值）。
/// **本分组没有任何写控件** —— 后端的 `/api/config` 刻意不设写入口
/// （`POST /api/config` 不在路由表里），所以 UI 能做的只有"如实展示"。
///
/// 每行：左边 `key`，右边 `value`（等宽），副标题写清"值来自哪一层"+覆盖方式。
/// `value` 是**多态**（String / int / bool），这里只做显示格式化，
/// 不改类型、不改值；过长只在视觉上截断，完整值放进 tooltip。
class BackendConfigGroup extends StatelessWidget {
  const BackendConfigGroup({
    super.key,
    required this.items,
    required this.note,
    required this.loaded,
    required this.loading,
    required this.error,
    required this.onRefresh,
  });

  final List<BackendConfigItem> items;

  /// 后端原话（`/api/config.note`），**原文显示**，UI 不重新解释。
  final String note;

  /// 是否成功取到过（false = 取不到，界面显示原因，**不填假值**）。
  final bool loaded;
  final bool loading;

  /// 取失败的原因（四类词汇之一），成功时为 null。
  final String? error;

  final VoidCallback onRefresh;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;

    return InfoGroup(
      title: '后端生效配置（只读）',
      children: [
        if (items.isNotEmpty)
          for (final item in items) _itemRow(context, item)
        else
          SettingTile(
            title: loaded ? '没有可显示的配置项' : 'Backend unavailable',
            subtitle: loaded
                ? '后端返回了空的 items 列表'
                : (error ?? '未取到后端配置（点右侧刷新重试）'),
            trailing: _RefreshButton(loading: loading, onTap: onRefresh),
          ),
        if (items.isNotEmpty)
          SettingTile(
            title: '刷新',
            subtitle: '重新读取 GET /api/config',
            trailing: _RefreshButton(loading: loading, onTap: onRefresh),
          ),
        if (note.isNotEmpty)
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 10, 16, 12),
            child: Text(
              note, // 原文，不改写、不翻译
              style: TextStyle(
                fontSize: AppTypography.caption,
                height: 1.4,
                color: scheme.onSurface.withValues(alpha: 0.6),
              ),
            ),
          ),
      ],
    );
  }

  Widget _itemRow(BuildContext context, BackendConfigItem item) {
    final scheme = Theme.of(context).colorScheme;
    // 副标题：值来自哪一层 + 覆盖方式（后端给的字段，原样拼装）
    final sourceParts = <String>[
      if (item.sourceText.isNotEmpty) item.sourceText,
      if (item.flag.isNotEmpty) item.flag,
    ];
    final subtitle =
        sourceParts.isEmpty ? (item.doc.isEmpty ? '—' : item.doc) : sourceParts.join(' · ');

    final valueText = Text(
      item.displayValue,
      maxLines: 1,
      overflow: TextOverflow.ellipsis,
      style: AppTypography.mono(
        size: AppTypography.caption,
        color: scheme.onSurface.withValues(alpha: 0.85),
      ),
    );

    return SettingTile(
      title: item.key,
      subtitle: subtitle,
      trailing: SizedBox(
        width: 140,
        child: Align(
          alignment: Alignment.centerRight,
          // 过长只截断显示，完整值放 tooltip（**不改值**）
          child: AppTooltip(
            message: '${item.displayValue}'
                '${item.defaultFrom.isEmpty ? '' : '\n默认值出处：${item.defaultFrom}'}',
            child: valueText,
          ),
        ),
      ),
    );
  }
}

/// 刷新按钮（只读分组里唯一的"动作"，不写后端）。
class _RefreshButton extends StatelessWidget {
  const _RefreshButton({required this.loading, required this.onTap});

  final bool loading;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    if (loading) {
      return const SizedBox(
        width: 16,
        height: 16,
        child: CircularProgressIndicator(strokeWidth: 2),
      );
    }
    return IconButton(
      tooltip: '重新读取后端配置',
      visualDensity: VisualDensity.compact,
      iconSize: 16,
      onPressed: onTap,
      icon: Icon(
        Icons.refresh,
        color: scheme.onSurface.withValues(alpha: 0.7),
      ),
    );
  }
}
