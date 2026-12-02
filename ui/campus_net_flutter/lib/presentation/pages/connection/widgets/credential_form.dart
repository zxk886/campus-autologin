import 'package:flutter/material.dart';

import '../../../../design/spacing.dart';
import '../../../../design/typography.dart';
import 'school_dropdown.dart';

/// 连接配置表单（macOS 设置风格：标签在字段上方，无 Card 包裹）。
class CredentialForm extends StatelessWidget {
  final GlobalKey<FormState> formKey;
  final TextEditingController accountCtrl;
  final TextEditingController pwdCtrl;
  final String school;
  final ValueChanged<String> onSchoolChanged;
  final bool autoLogin;
  final ValueChanged<bool> onAutoLoginChanged;
  final bool enabled;

  const CredentialForm({
    super.key,
    required this.formKey,
    required this.accountCtrl,
    required this.pwdCtrl,
    required this.school,
    required this.onSchoolChanged,
    required this.autoLogin,
    required this.onAutoLoginChanged,
    this.enabled = true,
  });

  @override
  Widget build(BuildContext context) {
    return Form(
      key: formKey,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          /* ---------- 学校 ---------- */
          const _FieldLabel('学校'),
          const SizedBox(height: AppSpacing.sm),
          SchoolDropdown(
            value: school,
            onChanged: enabled ? onSchoolChanged : (_) {},
          ),

          const SizedBox(height: AppSpacing.lg),

          /* ---------- 账号 ---------- */
          const _FieldLabel('账号'),
          const SizedBox(height: AppSpacing.sm),
          TextFormField(
            controller: accountCtrl,
            enabled: enabled,
            decoration: const InputDecoration(hintText: '请输入学号 / 账号'),
            validator: (v) => v == null || v.trim().isEmpty ? '请输入账号' : null,
          ),

          const SizedBox(height: AppSpacing.lg),

          /* ---------- 密码 ---------- */
          const _FieldLabel('密码'),
          const SizedBox(height: AppSpacing.sm),
          TextFormField(
            controller: pwdCtrl,
            enabled: enabled,
            obscureText: true,
            decoration: const InputDecoration(hintText: '请输入密码'),
            validator: (v) => v == null || v.isEmpty ? '请输入密码' : null,
          ),

          const SizedBox(height: AppSpacing.lg),

          /* ---------- 自动登录 ---------- */
          Row(
            children: [
              const Expanded(
                child: Text('自动登录',
                    style: TextStyle(fontSize: AppTypography.body)),
              ),
              Switch(
                value: autoLogin,
                onChanged: enabled ? onAutoLoginChanged : null,
                materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
              ),
            ],
          ),
        ],
      ),
    );
  }
}

/// 字段标签（辅助字号、弱化色）。
class _FieldLabel extends StatelessWidget {
  final String text;

  const _FieldLabel(this.text);

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Text(
      text,
      style: TextStyle(
        fontSize: AppTypography.label,
        fontWeight: FontWeight.w500,
        color: scheme.onSurface.withValues(alpha: 0.72),
      ),
    );
  }
}
