import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../app/navigation/app_navigation.dart';
import '../../../core/models/history_record.dart';
import '../../../core/services/backend_failure.dart';
import '../../../core/models/login_outcome.dart';
import '../../../design/colors.dart';
import '../../../design/spacing.dart';
import '../../../design/typography.dart';
import '../../controllers/app_controller.dart';
import '../../controllers/connection_history.dart';
import '../../widgets/composition_shift.dart';
import '../../widgets/empty_state.dart';
import '../../widgets/info_group.dart';

/// 连接历史页。
///
/// ## 三类内容，来源各自明确（V4：完整历史已接通）
///
/// 1. 「后端记录」：`/api/status` 的**汇总真值**（最近结果 / 时间 / 累计次数）；
/// 2. 「后端台账」：`GET /api/history` 的**真实事件台账**（V4 新增只读端点）——
///    时间 / 结果 / 原因 / SSID / IP / 网络状态逐条来自 SQLite `events` 表，
///    最新在前，滚到底用游标翻页；界面**不重排、不合并、不补造行**；
/// 3. 「本次会话」：UI 自己记录的事件（连接/失败/断开/重新检测），**明确标注是
///    UI 记录**、不持久化、不代表后端历史。
///
/// 契约与安全边界见后端仓库 `docs/BACKEND-CONTRACT-history-2026-10-05.md`；
/// 本页**不读** `campus.db`、**不把日志当历史**、**不生成任何示例记录**。
class HistoryPage extends StatefulWidget {
  const HistoryPage({super.key});

  @override
  State<HistoryPage> createState() => _HistoryPageState();
}

class _HistoryPageState extends State<HistoryPage> {
  @override
  void initState() {
    super.initState();
    // 进页面加载一次（**不轮询**）。放在首帧之后：在构建期发请求会撞上
    // "setState during build"。失败不算加载过 → 再进页面会自动重试。
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      context.read<AppController>().ensureHistoryLoaded();
    });
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<AppController>();
    final scheme = Theme.of(context).colorScheme;
    final events = controller.history;

    final ledger = controller.historyRecords;

    // 分组逻辑抽到 controllers/connection_history.dart（纯函数，便于单测）
    final groups = splitByToday(events);
    final today = groups.today;
    final earlier = groups.earlier;

    Text mono(String? text) => Text(
          (text == null || text.trim().isEmpty) ? '暂未获取' : text.trim(),
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: AppTypography.mono(
            size: AppTypography.label,
            color: scheme.onSurface.withValues(alpha: 0.85),
          ),
        );

    return Scaffold(
      backgroundColor: Colors.transparent,
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 520),
          // 滚到底部附近 → 取下一页（`has_more=false` 时实现层自己会拒绝，
          // 所以这里无需去重/限流；失败也不清空已显示的记录）。
          child: NotificationListener<ScrollNotification>(
            onNotification: (n) {
              if (n.metrics.pixels >= n.metrics.maxScrollExtent - 240) {
                controller.loadMoreHistory();
              }
              return false; // 不吞掉通知：背景与阴影还在监听
            },
            child: ListView(
              padding: EdgeInsets.only(
                // Composition Zones：内容视觉中心按焦点位置微偏（±24px）
                left: AppSpacing.xl +
                    CompositionShift.offsetFor(controller.background.alignment.x),
                right: AppSpacing.xl -
                    CompositionShift.offsetFor(controller.background.alignment.x),
                top: AppSpacing.xl,
                bottom: AppSpacing.xl,
              ),
              children: [
                Text(
                  pageTitles[AppPage.history]!,
                  style: TextStyle(
                    fontSize: AppTypography.pageTitle,
                    fontWeight: FontWeight.w600,
                    color: scheme.onSurface,
                  ),
                ),
                const SizedBox(height: AppSpacing.xl),

                /* ---------- 后端记录（/api/status 的汇总真值） ---------- */
                InfoGroup(
                  title: '后端记录',
                  children: [
                    ListTile(
                      title: const Text('最近认证结果'),
                      // 原始结果词（后端词汇表，不造词）
                      subtitle: controller.lastResult.isEmpty
                          ? null
                          : Text('last_result = ${controller.lastResult}'),
                      trailing: mono(controller.lastResult.isEmpty
                          ? null
                          : (controller.lastResultText.isEmpty
                              ? controller.lastResult
                              : controller.lastResultText)),
                    ),
                    ListTile(
                      title: const Text('最近认证时间'),
                      trailing: mono(_formatHistoryTime(controller.lastConnectedAt)),
                    ),
                    ListTile(
                      title: const Text('累计自动认证'),
                      subtitle: const Text('后端 login_count（后端自己记的，不是界面推算）'),
                      trailing: mono(controller.loginCount > 0
                          ? '${controller.loginCount} 次'
                          : null),
                    ),
                    if (controller.dbText.isNotEmpty)
                      Padding(
                        padding: const EdgeInsets.fromLTRB(16, 10, 16, 14),
                        child: Text(
                          '后端台账：${controller.dbText}',
                          style: TextStyle(
                            fontSize: AppTypography.caption,
                            height: 1.4,
                            color: scheme.onSurface.withValues(alpha: 0.6),
                          ),
                        ),
                      ),
                    ListTile(
                      title: const Text('完整连接历史'),
                      subtitle: Text(_ledgerSummary(controller)),
                      trailing: _ledgerAction(controller),
                    ),
                  ],
                ),
                const SizedBox(height: AppSpacing.lg),

                /* ---------- 后端台账（GET /api/history，真实记录） ---------- */
                if (ledger.isNotEmpty)
                  InfoGroup(
                    title: '后端台账 · 最新在前',
                    children: [
                      ...ledger.map((r) => _BackendHistoryTile(record: r)),
                      if (controller.historyLoadingMore)
                        const Padding(
                          padding: EdgeInsets.symmetric(vertical: AppSpacing.md),
                          child: Center(
                            child: SizedBox(
                              width: 16,
                              height: 16,
                              child: CircularProgressIndicator(strokeWidth: 2),
                            ),
                          ),
                        ),
                    ],
                  ),
                if (ledger.isNotEmpty) const SizedBox(height: AppSpacing.lg),

                // 台账为空/取不到时的**明确**状态（不显示任何假记录）
                if (controller.historyError != null)
                  Padding(
                    padding: const EdgeInsets.only(top: 4),
                    child: EmptyState(
                      icon: const Icon(Icons.cloud_off_outlined),
                      // 「后端没起」和「后端答错」是两回事，文案分开（都来自统一
                      // 错误模型的 kind，不靠猜）。
                      title: controller.historyErrorKind ==
                              BackendFailureKind.backendUnavailable
                          ? 'Backend unavailable'
                          : 'History unavailable',
                      description: controller.historyError!,
                      contrast: controller.textContrast,
                    ),
                  )
                else if (ledger.isEmpty)
                  Padding(
                    padding: const EdgeInsets.only(top: 4),
                    child: EmptyState(
                      icon: const Icon(Icons.history_toggle_off_outlined),
                      title: controller.historyLoading
                          ? 'Loading history…'
                          : 'No connection history yet',
                      description: controller.historySource == null
                          ? '未接入本地后端：这里只显示「本次会话」界面自己记录的事件'
                          : '后端台账里还没有事件记录（认证/连接发生时才会写入）',
                      contrast: controller.textContrast,
                    ),
                  ),

                if (ledger.isNotEmpty || controller.historyError != null)
                  const SizedBox(height: AppSpacing.lg),

                /* ---------- 本次会话（UI 自记，明确标注） ---------- */
                if (events.isEmpty)
                  Padding(
                    padding: const EdgeInsets.only(top: 24),
                    // 叠在背景图上：带入文字对比度（否则亮色照片上几乎不可读）
                    child: EmptyState(
                      icon: const Icon(Icons.history_outlined),
                      title: '本次会话暂无事件',
                      // ⚠ 不要在这里写 Markdown 星号（Flutter `Text` 会原样显示 `**`）
                      description:
                          '这里只记录本次运行期间界面自己观察到的事件（连接 / 失败 / 断开 / 重新检测），'
                          '不做持久化、也不冒充后端历史',
                      contrast: controller.textContrast,
                    ),
                  ),

                if (today.isNotEmpty)
                  InfoGroup(
                    title: '本次会话 · 今天',
                    children:
                        today.map((e) => _HistoryTile(entry: e)).toList(),
                  ),
                if (today.isNotEmpty && earlier.isNotEmpty)
                  const SizedBox(height: AppSpacing.lg),
                if (earlier.isNotEmpty)
                  InfoGroup(
                    title: '本次会话 · 更早',
                    children:
                        earlier.map((e) => _HistoryTile(entry: e)).toList(),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  /// 「完整连接历史」那一行的说明（**只说事实**：条数是后端给的）。
  String _ledgerSummary(AppController controller) {
    if (controller.historySource == null) {
      return 'Backend unavailable — 未接入本地后端';
    }
    if (controller.historyError != null) {
      return '取不到后端台账：${controller.historyError}（已显示的记录不会被清掉）';
    }
    if (controller.historyRecords.isEmpty) {
      // ⚠ 空台账的**正式文案**由下面的空状态给（`No connection history yet`），
      // 这里只说条数，避免同一句话在页面上出现两次。
      return controller.historyLoading ? '正在读取后端台账…' : '后端台账：0 条';
    }
    final loaded = controller.historyRecords.length;
    final total = controller.historyTotal;
    return controller.historyHasMore
        ? '共 $total 条，已加载 $loaded 条（滚到底继续加载）'
        : '共 $total 条，已全部加载（最新在前）';
  }

  /// 行尾动作：加载中转圈；否则给一个"手动刷新"（不轮询 —— 见 §27）。
  Widget _ledgerAction(AppController controller) {
    if (controller.historyLoading) {
      return const SizedBox(
        width: 16,
        height: 16,
        child: CircularProgressIndicator(strokeWidth: 2),
      );
    }
    return IconButton(
      icon: const Icon(Icons.refresh_outlined, size: 18),
      tooltip: '刷新后端台账',
      onPressed: controller.historySource == null
          ? null
          : () => controller.refreshHistory(),
    );
  }
}

/// 时间：今天 → HH:mm，否则 MM-DD HH:mm；无记录返回 null。
String? _formatHistoryTime(DateTime? time) {
  if (time == null) return null;
  String p(int n) => n.toString().padLeft(2, '0');
  final now = DateTime.now();
  final hm = '${p(time.hour)}:${p(time.minute)}';
  final sameDay = time.year == now.year &&
      time.month == now.month &&
      time.day == now.day;
  return sameDay ? hm : '${p(time.month)}-${p(time.day)} $hm';
}

/// 台账行图标：按后端 `result` 映射到现有 `LoginOutcomeKind`（只管配色/图标；
/// 文案一律用后端给的 `result_text`，界面不造词）。
/// 显式常量分支（与 [_eventIcon] 同约定，保证 MaterialIcons 可被裁剪）。
Widget _outcomeIcon(LoginOutcomeKind kind) {
  switch (kind) {
    case LoginOutcomeKind.success:
      return const Icon(Icons.check_circle_outline,
          size: 18, color: AppColors.success);
    case LoginOutcomeKind.unconfirmed:
      return const Icon(Icons.help_outline, size: 18, color: AppColors.warning);
    case LoginOutcomeKind.skipped:
      return const Icon(Icons.remove_circle_outline,
          size: 18, color: AppColors.textSecondaryDark);
    case LoginOutcomeKind.failed:
      return const Icon(Icons.error_outline, size: 18, color: AppColors.error);
    case LoginOutcomeKind.takeoverNeeded:
      return const Icon(Icons.sync_problem_outlined,
          size: 18, color: AppColors.warning);
    case LoginOutcomeKind.noCredential:
    case LoginOutcomeKind.unknown:
      // 认不出的词（含将来后端新增的）→ 中性图标 + 原词照显
      return const Icon(Icons.help_outline,
          size: 18, color: AppColors.textSecondaryDark);
  }
}

/// 一条**后端台账**记录：图标 + 结果文案 + 次要身份 + 时间。
///
/// 次要字段（SSID / IP / network_state / reason）折成一行 —— 卡片空间有限，
/// 但**都保留**：`network_state` 是自由值，原样显示、不做穷尽 switch。
class _BackendHistoryTile extends StatelessWidget {
  const _BackendHistoryTile({required this.record});

  final HistoryRecord record;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final when = _formatHistoryTime(record.time) ?? record.ts;
    final parts = <String>[
      record.result, // 原始结果词（后端词汇表）
      if (record.ssid.isNotEmpty) record.ssid,
      if (record.ip.isNotEmpty) record.ip,
      if (record.networkState.isNotEmpty) record.networkState,
      if (record.reason.isNotEmpty) record.reason,
    ];
    return ListTile(
      leading: _outcomeIcon(record.outcome),
      title: Text(
        record.resultText.isEmpty ? record.result : record.resultText,
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
        style: const TextStyle(fontSize: AppTypography.body),
      ),
      subtitle: Text(
        parts.join(' · '),
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
        style: TextStyle(
          fontSize: AppTypography.caption,
          color: scheme.onSurface.withValues(alpha: 0.7),
        ),
      ),
      trailing: Text(
        when,
        style: AppTypography.mono(
          size: AppTypography.label,
          color: scheme.onSurface.withValues(alpha: 0.7),
        ),
      ),
    );
  }
}

/// 事件图标：显式常量分支（保证 MaterialIcons 可被裁剪）。
Widget _eventIcon(ConnectionEventKind kind) {
  switch (kind) {
    case ConnectionEventKind.success:
      return const Icon(Icons.check_circle_outline,
          size: 18, color: AppColors.success);
    case ConnectionEventKind.failure:
      return const Icon(Icons.error_outline, size: 18, color: AppColors.error);
    case ConnectionEventKind.disconnect:
      return const Icon(Icons.link_off_outlined,
          size: 18, color: AppColors.textSecondaryDark);
    case ConnectionEventKind.recheck:
      return const Icon(Icons.refresh_outlined, size: 18, color: AppColors.warning);
  }
}

/// 单条记录：图标 + 事件 + 时间（等宽）。
class _HistoryTile extends StatelessWidget {
  final ConnectionEvent entry;

  const _HistoryTile({required this.entry});

  String get _time => _formatHistoryTime(entry.time) ?? '';

  @override
  Widget build(BuildContext context) {
    return ListTile(
      leading: _eventIcon(entry.kind),
      title: Text(
        entry.detail,
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
        style: const TextStyle(fontSize: AppTypography.body),
      ),
      trailing: Text(
        _time,
        style: AppTypography.mono(
          size: AppTypography.label,
          color: Theme.of(context).colorScheme.onSurface.withValues(alpha: 0.7),
        ),
      ),
    );
  }
}
