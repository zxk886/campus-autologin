import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

import '../../../controllers/app_controller.dart';
import '../../../../core/models/log_entry.dart';
import '../../../../core/services/backend_log_source.dart';
import '../../../../design/colors.dart';
import '../../../../design/typography.dart';

/// 日志工具：条数统计 + 复制 / 清空 / 导出（PopupMenuButton）。
class LogToolbar extends StatelessWidget {
  const LogToolbar({super.key});

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<AppController>();

    void snack(String message) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(message),
          behavior: SnackBarBehavior.floating,
          duration: const Duration(seconds: 2),
        ),
      );
    }

    String dump(List<LogEntry> logs) => logs
        .map((l) => '[${l.formattedTime}] ${l.level.name.toUpperCase()} ${l.message}')
        .join('\n');

    Future<void> copyAll() async {
      final text = dump(controller.logs);
      // 【Fix #7】空日志要有反馈，避免「点了没反应」像坏了
      if (text.isEmpty) {
        snack('暂无日志可复制');
        return;
      }
      await Clipboard.setData(ClipboardData(text: text));
      if (context.mounted) snack('日志已复制到剪贴板');
    }

    Future<void> export() async {
      final text = dump(controller.logs);
      if (text.isEmpty) {
        snack('暂无日志可导出');
        return;
      }
      try {
        final base = Platform.environment['USERPROFILE'] ?? Directory.current.path;
        final file = File('$base\\Documents\\campus_link_logs.txt');
        await file.writeAsString(text);
        if (context.mounted) snack('已导出：${file.path}');
      } catch (e) {
        if (context.mounted) snack('导出失败：$e');
      }
    }

    Future<void> clear() async {
      // 后端**没有**清空端点：这里只能清"界面视图"，文件不受影响。
      // 弹窗与结果提示都必须这么说 —— 旧文案"此操作不可撤销"对后端文件是
      // 不准确的（文件不会被删，下次刷新还会读回来）。
      final source = controller.logService;
      // ⚠ `LogService` → `BackendLogSource` **不会自动类型提升**（前者是既有接口，
      // 后者是窄接口）→ 显式 cast（与 app_controller 里同一写法）。
      final backendOnly = source is BackendLogSource &&
          (source as BackendLogSource).backendClearUnsupported;
      final ok = await showDialog<bool>(
        context: context,
        builder: (_) => AlertDialog(
          // 标题就说清"只清视图"：后端**没有**清空接口，
          // data/autologin.log 不会被删（正文还会再确认一次）。
          title: const Text('清空日志视图'),
          content: Text(backendOnly
              ? '只清空界面里显示的日志视图：后端没有提供清空接口，'
                  'data/autologin.log 不会被修改，下次刷新会重新读回后端日志。'
              : '确定要清空当前显示的运行日志吗？'),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: const Text('取消'),
            ),
            FilledButton(
              style: FilledButton.styleFrom(backgroundColor: AppColors.error),
              onPressed: () => Navigator.pop(context, true),
              child: const Text('清空'),
            ),
          ],
        ),
      );
      if (ok != true) return;
      controller.clearLogs();
      if (!context.mounted) return;
      snack(backendOnly
          ? '已清空界面视图：后端文件未被修改（后端未提供清空接口）'
          : '已清空');
    }

    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(
          '${controller.logs.length} 条',
          style: AppTypography.mono(
            size: AppTypography.caption,
            color: AppColors.textTertiaryDark,
          ),
        ),
        const SizedBox(width: 4),
        PopupMenuButton<String>(
          icon: const Icon(Icons.more_vert, size: 18),
          tooltip: '日志操作',
          itemBuilder: (_) => const [
            PopupMenuItem(value: 'copy', child: Text('复制全部')),
            PopupMenuItem(value: 'export', child: Text('导出到文件')),
            // 菜单项也带"视图"：否则用户会以为删掉了后端文件
            PopupMenuItem(value: 'clear', child: Text('清空日志视图')),
          ],
          onSelected: (v) {
            if (v == 'copy') copyAll();
            if (v == 'export') export();
            if (v == 'clear') clear();
          },
        ),
      ],
    );
  }
}
