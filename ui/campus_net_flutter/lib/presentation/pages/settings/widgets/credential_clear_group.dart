import 'package:flutter/material.dart';

import '../../../../core/services/credential_purge_service.dart';
import '../../../../design/colors.dart';
import '../../../../design/spacing.dart';
import '../../../../design/typography.dart';
import '../../../widgets/info_group.dart';
import '../../../widgets/setting_tile.dart';

/// 凭据清除（Clear credentials）· **唯一的破坏性操作**。
///
/// 它不自己删任何东西：确认后调用后端 CLI 的同一份 `--purge-credentials`，
/// 再以 `GET /api/config` 的真值判定成败（见 `AppController.clearCredentials`）。
/// 界面**永远**只在后端确认"没有可用凭据"时才说成功 —— 部分删除、退出码非 0、
/// 后端不可达，一律如实失败。
class CredentialClearGroup extends StatelessWidget {
  const CredentialClearGroup({
    super.key,
    required this.supported,
    required this.running,
    required this.outcome,
    required this.onClear,
  });

  /// 是否接入了后端清除能力（未接入 → 不显示按钮，不伪造）。
  final bool supported;

  /// 正在执行（按钮禁用 + 进度提示，防重复执行）。
  final bool running;

  /// 上一次的结论。
  final PurgeOutcome? outcome;

  /// 用户完成二次确认后回调（由页面弹出确认框）。
  final Future<void> Function() onClear;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return InfoGroup(
      title: '清除凭据（危险操作）',
      children: [
        SettingTile(
          title: 'Clear credentials',
          subtitle: '删除 Windows 凭据库条目与后端保存的账号口令（含密文与镜像）；'
              '连接历史不受影响，删除后不会自动登录',
          trailing: _ClearButton(
            supported: supported,
            running: running,
            onPressed: () => _confirmThenClear(context),
          ),
        ),
        if (running)
          const SettingTile(
            title: 'Purge in progress…',
            subtitle: '正在清理凭据库 / 配置 / SQLite 镜像，请勿关闭窗口',
          ),
        if (outcome != null) _OutcomeBanner(outcome: outcome!),
        if (!supported)
          SettingTile(
            title: 'Not available',
            subtitle: '未接入后端，界面不会自己删除凭据（避免"假清除"）',
            trailing: Text(
              'Not supported',
              style: TextStyle(
                fontSize: AppTypography.caption,
                color: scheme.onSurface.withValues(alpha: 0.5),
              ),
            ),
          ),
      ],
    );
  }

  Future<void> _confirmThenClear(BuildContext context) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (_) => const _PurgeConfirmDialog(),
    );
    if (confirmed != true) return; // 取消：什么都不做
    await onClear();
  }
}

/// 红色危险按钮（沿用主题的 `AppColors.error`，不引入新颜色）。
class _ClearButton extends StatelessWidget {
  const _ClearButton({
    required this.supported,
    required this.running,
    required this.onPressed,
  });

  final bool supported;
  final bool running;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final enabled = supported && !running;
    return FilledButton(
      style: FilledButton.styleFrom(
        backgroundColor: enabled ? AppColors.error : scheme.surfaceContainerHighest,
        foregroundColor: enabled ? Colors.white : scheme.onSurface.withValues(alpha: 0.4),
      ),
      onPressed: enabled ? onPressed : null,
      child: const Text('Clear credentials'),
    );
  }
}

/// 结果横幅：成功只说成功后端确认过的事；失败/部分失败如实说"没清干净"。
class _OutcomeBanner extends StatelessWidget {
  const _OutcomeBanner({required this.outcome});

  final PurgeOutcome outcome;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final danger = !outcome.isSuccess;
    return Padding(
      padding: const EdgeInsets.symmetric(
        horizontal: AppSpacing.lg,
        vertical: AppSpacing.sm,
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(
            outcome.isSuccess ? Icons.check_circle_outline : Icons.error_outline,
            size: AppTypography.body,
            color: danger ? AppColors.error : scheme.onSurface,
          ),
          const SizedBox(width: AppSpacing.sm),
          Expanded(
            child: Text(
              outcome.message,
              style: TextStyle(
                fontSize: AppTypography.caption,
                color: danger ? AppColors.error : scheme.onSurface,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// 二次确认：列明**将要删除什么**，并要求输入字面量 `PURGE`
/// （与后端 CLI 的确认语义一致 —— 一个字母的差别，多一道防误触）。
///
/// ⚠ 界面上**不出现**任何凭据内容：不说口令，不说 DPAPI 密文，只列"哪几类东西"。
class _PurgeConfirmDialog extends StatefulWidget {
  const _PurgeConfirmDialog();

  @override
  State<_PurgeConfirmDialog> createState() => _PurgeConfirmDialogState();
}

class _PurgeConfirmDialogState extends State<_PurgeConfirmDialog> {
  /// 与后端 CLI 逐字相同的确认字面量（大小写敏感）。
  static const String literal = 'PURGE';

  final TextEditingController _ctrl = TextEditingController();
  bool get _ready => _ctrl.text.trim() == literal;

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return AlertDialog(
      title: const Text('Clear credentials'),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text('This will remove:'),
          const SizedBox(height: AppSpacing.sm),
          const Text('• Windows credential'),
          const Text('• Saved username'),
          const Text('• Saved passwords / encrypted credential data'),
          const Text('• Backend credential configuration'),
          const SizedBox(height: AppSpacing.md),
          Text(
            '连接历史（连接台账）不受影响；删除后不会自动登录，'
            '需要认证请重新输入凭据。此操作不可撤销。',
            style: TextStyle(
              fontSize: AppTypography.caption,
              color: scheme.onSurface.withValues(alpha: 0.7),
            ),
          ),
          const SizedBox(height: AppSpacing.md),
          TextField(
            controller: _ctrl,
            autofocus: true,
            onChanged: (_) => setState(() {}),
            decoration: const InputDecoration(
              labelText: '输入 PURGE 以确认',
              hintText: literal,
            ),
          ),
        ],
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context, false),
          child: const Text('取消'),
        ),
        FilledButton(
          style: FilledButton.styleFrom(
            backgroundColor: _ready
                ? AppColors.error
                : scheme.surfaceContainerHighest,
            foregroundColor: _ready
                ? Colors.white
                : scheme.onSurface.withValues(alpha: 0.4),
          ),
          onPressed: _ready ? () => Navigator.pop(context, true) : null,
          child: const Text('Clear'),
        ),
      ],
    );
  }
}
