import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

import '../../../app/navigation/app_navigation.dart';
import '../../../core/models/log_entry.dart';
import '../../../design/colors.dart';
import '../../../design/radius.dart';
import '../../../design/spacing.dart';
import '../../../design/typography.dart';
import '../../controllers/app_controller.dart';
import '../../widgets/empty_state.dart';
import 'widgets/log_filter_chips.dart';
import 'widgets/log_list_item.dart';
import 'widgets/log_search_bar.dart';
import 'widgets/log_toolbar.dart';

/// 日志等级过滤。
enum LogFilter { all, info, warning, error }

/// 聚焦搜索意图（Ctrl + K）。
class RequestSearchIntent extends Intent {
  const RequestSearchIntent();
}

/// 运行日志页（Raycast Console 风格）。
///
/// 结构：Search Command Bar（Ctrl+K）→ Filter Chips → 日志（时间轴）。
class LogsPage extends StatefulWidget {
  const LogsPage({super.key});

  @override
  State<LogsPage> createState() => _LogsPageState();
}

class _LogsPageState extends State<LogsPage> {
  final TextEditingController _searchCtrl = TextEditingController();
  final FocusNode _searchFocus = FocusNode();
  String _query = '';
  LogFilter _filter = LogFilter.all;

  @override
  void dispose() {
    _searchCtrl.dispose();
    _searchFocus.dispose();
    super.dispose();
  }

  /// 搜索 + 等级双重过滤。
  List<LogEntry> _filterLogs(List<LogEntry> all) {
    final q = _query.trim().toLowerCase();
    return all.where((l) {
      // SUCCESS 归入 INFO 一起展示
      final levelMatch = switch (_filter) {
        LogFilter.all => true,
        LogFilter.info =>
          l.level == LogLevel.info || l.level == LogLevel.success,
        LogFilter.warning => l.level == LogLevel.warning,
        LogFilter.error => l.level == LogLevel.error,
      };
      if (!levelMatch) return false;
      if (q.isEmpty) return true;
      return l.message.toLowerCase().contains(q) ||
          l.level.name.toLowerCase().contains(q);
    }).toList();
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<AppController>();
    final scheme = Theme.of(context).colorScheme;
    final logs = _filterLogs(controller.logs);

    return Shortcuts(
      shortcuts: const <ShortcutActivator, Intent>{
        SingleActivator(LogicalKeyboardKey.keyK, control: true):
            RequestSearchIntent(),
      },
      child: Actions(
        actions: <Type, Action<Intent>>{
          RequestSearchIntent: CallbackAction<RequestSearchIntent>(
            onInvoke: (_) {
              _searchFocus.requestFocus();
              return null;
            },
          ),
        },
        child: Focus(
          autofocus: true,
          child: Scaffold(
            backgroundColor: Colors.transparent,
            body: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                /* ---------- 标题行 ---------- */
                Padding(
                  padding: const EdgeInsets.fromLTRB(
                    AppSpacing.xl,
                    AppSpacing.lg,
                    AppSpacing.xl,
                    0,
                  ),
                  child: Row(
                    children: [
                      // 【统一】页面标题取自 app/navigation 的 pageTitles
                      // （此前此处写死英文 'Logs'，与侧栏「日志」不一致）
                      Text(
                        pageTitles[AppPage.logs]!,
                        style: TextStyle(
                          fontSize: AppTypography.pageTitle,
                          fontWeight: FontWeight.w600,
                          color: scheme.onSurface,
                        ),
                      ),
                      const Spacer(),
                      const LogToolbar(),
                    ],
                  ),
                ),
                const SizedBox(height: AppSpacing.md),

                /* ---------- Command Bar ---------- */
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: AppSpacing.xl),
                  child: LogSearchBar(
                    controller: _searchCtrl,
                    focusNode: _searchFocus,
                    hasQuery: _query.isNotEmpty,
                    onChanged: (v) => setState(() => _query = v),
                    onClear: () {
                      _searchCtrl.clear();
                      setState(() => _query = '');
                    },
                  ),
                ),
                const SizedBox(height: AppSpacing.md),

                /* ---------- Filter Chips ---------- */
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: AppSpacing.xl),
                  child: LogFilterChips(
                    value: _filter,
                    onChanged: (v) => setState(() => _filter = v),
                  ),
                ),
                const SizedBox(height: AppSpacing.md),

                /* ---------- 终端面板 ---------- */
                Expanded(
                  child: Container(
                    margin: const EdgeInsets.fromLTRB(
                      AppSpacing.xl,
                      0,
                      AppSpacing.xl,
                      AppSpacing.xl,
                    ),
                    decoration: BoxDecoration(
                      // 适度透明：终端不再是一块纯黑，让背景隐约可见
                      color: AppColors.terminalBackground
                          .withValues(alpha: 0.90),
                      borderRadius: BorderRadius.circular(AppRadius.lg),
                      border: Border.all(color: scheme.outline),
                    ),
                    child: ClipRRect(
                      borderRadius: BorderRadius.circular(AppRadius.lg),
                      child: logs.isEmpty
                          ? EmptyState(
                              icon: const Icon(Icons.article_outlined),
                              // 【统一语言】空状态与页面/侧栏文案一致使用中文
                              // （此前标题英文 + 描述中文混排）
                              title: _query.isEmpty ? '暂无运行日志' : '没有匹配的日志',
                              description: _query.isEmpty
                                  ? '在首页连接校园网、或点击「重新检测网络」后，'
                                      '这里会记录每一步运行日志'
                                  : '试试更换关键词，或切换上方的等级筛选',
                            )
                          : Scrollbar(
                              thumbVisibility: true,
                              child: ListView.builder(
                                padding: const EdgeInsets.all(AppSpacing.lg),
                                itemCount: logs.length,
                                itemBuilder: (_, i) => LogListItem(logs[i]),
                              ),
                            ),
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
