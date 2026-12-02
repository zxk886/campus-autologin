import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../app/navigation/app_navigation.dart';
import '../../../core/models/connection_status.dart';
import '../../../core/models/credential.dart';
import '../../../core/models/school.dart';
import '../../../design/colors.dart';
import '../../../design/spacing.dart';
import '../../../design/typography.dart';
import '../../controllers/app_controller.dart';
import '../../controllers/network_ui_state.dart';
import '../../widgets/composition_shift.dart';
import 'widgets/credential_form.dart';

/// 连接管理页（macOS 设置风格：单列表单 + 底部主按钮）。
class ConnectionPage extends StatefulWidget {
  const ConnectionPage({super.key});

  @override
  State<ConnectionPage> createState() => _ConnectionPageState();
}

class _ConnectionPageState extends State<ConnectionPage> {
  final _formKey = GlobalKey<FormState>();
  final _accountCtrl = TextEditingController();
  final _pwdCtrl = TextEditingController();
  String _school = School.defaults.first.name;
  bool _autoLogin = false;

  @override
  void initState() {
    super.initState();
    // v1.1 GAP-06：把**当前有效账号**预填进输入框 —— 用户一眼就能看到
    // "现在用的是哪个账号"，要改也是在真实值上改（不显示 settings.json 里
    // 那份可能过期的镜像）。口令**永不预填**（明文只在提交那一刻存在）。
    _accountCtrl.text = context.read<AppController>().currentAccount;
  }

  @override
  void dispose() {
    _accountCtrl.dispose();
    _pwdCtrl.dispose();
    super.dispose();
  }

  void _submit(AppController controller) {
    if (controller.status == ConnectionStatus.connected ||
        controller.status == ConnectionStatus.connecting) {
      return;
    }
    if (!_formKey.currentState!.validate()) return;
    // 提交即取值（`Credential` 是值对象），随后**立刻清空口令输入框**：
    // 明文不该继续留在表单里（§八：口令只活在"写凭据库 + 认证"这段窗口）。
    // 账号留着，失败后重试不用重敲。
    final credential = Credential(
      school: _school,
      account: _accountCtrl.text.trim(),
      password: _pwdCtrl.text,
      autoLogin: _autoLogin,
    );
    _pwdCtrl.clear();
    controller.connect(credential);
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<AppController>();
    final scheme = Theme.of(context).colorScheme;
    final status = controller.status;
    final connected = status == ConnectionStatus.connected;
    final connecting = status == ConnectionStatus.connecting;

    // Composition Shift（只算一次，避免重复 watch）
    final compositionShift = CompositionShift.offsetFor(
      controller.background.alignment.x,
    );

    return Scaffold(
      backgroundColor: Colors.transparent,
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 460),
          child: ListView(
            padding: EdgeInsets.only(
              // Composition Zones：内容视觉中心按焦点位置微偏（±24px）
              left: AppSpacing.xl + compositionShift,
              right: AppSpacing.xl - compositionShift,
              top: AppSpacing.xl,
              bottom: AppSpacing.xl,
            ),
            children: [
              Text(
                // 【统一】与侧栏导航一致（此前为『连接配置』）
                pageTitles[AppPage.connection]!,
                style: TextStyle(
                  fontSize: AppTypography.pageTitle,
                  fontWeight: FontWeight.w600,
                  color: scheme.onSurface,
                ),
              ),
              const SizedBox(height: AppSpacing.xl),

              /* ---------- 状态提示（轻量行，非卡片） ---------- */
              _StatusLine(status: status, errorMessage: controller.lastError),
              if (status == ConnectionStatus.error || connecting)
                const SizedBox(height: AppSpacing.lg),

              /* ---------- 表单 ---------- */
              CredentialForm(
                formKey: _formKey,
                accountCtrl: _accountCtrl,
                pwdCtrl: _pwdCtrl,
                school: _school,
                onSchoolChanged: (v) => setState(() => _school = v),
                autoLogin: _autoLogin,
                onAutoLoginChanged: (v) => setState(() => _autoLogin = v),
                enabled: !connected,
              ),

              const SizedBox(height: AppSpacing.xl),

              /* ---------- 主按钮 ---------- */
              SizedBox(
                width: double.infinity,
                child: connecting
                    ? const FilledButton(
                        onPressed: null,
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            SizedBox(
                              width: 16,
                              height: 16,
                              child: CircularProgressIndicator(strokeWidth: 2),
                            ),
                            SizedBox(width: AppSpacing.sm),
                            Text('连接中…'),
                          ],
                        ),
                      )
                    : connected
                        ? FilledButton.tonal(
                            // 后端**没有**断开端点 → 不假装能断开：置灰 + 统一文案
                            // （与首页主按钮同一句话，来自 kNotSupportedLabel）。
                            // 之前这里是无条件 `onPressed: controller.disconnect`，
                            // 点了只会写一行 warning、界面毫无变化 = 假能力。
                            onPressed: controller.disconnectSupported
                                ? controller.disconnect
                                : null,
                            child: Text(controller.disconnectSupported
                                ? '断开连接'
                                : kNotSupportedLabel),
                          )
                        : FilledButton(
                            onPressed: () => _submit(controller),
                            child: const Text('连接'),
                          ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// 轻量状态提示行（错误 / 连接中），非卡片、非 Banner。
class _StatusLine extends StatelessWidget {
  final ConnectionStatus status;

  /// 真实失败原因（`AppController.lastError`）
  final String? errorMessage;

  const _StatusLine({required this.status, this.errorMessage});

  @override
  Widget build(BuildContext context) {
    if (status == ConnectionStatus.error) {
      return Row(
        children: [
          Icon(Icons.error_outline, size: 15, color: AppColors.error),
          const SizedBox(width: AppSpacing.sm),
          Expanded(
            child: Text(
              // 【Fix】此前固定显示「连接失败：账号或密码错误」，
              // 与实际失败原因无关（例如网络不可用也会显示账号密码错误）；
              // 现统一取控制器记录的 lastError。
              errorMessage ?? '认证失败',
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(
                fontSize: AppTypography.label,
                color: AppColors.error,
              ),
            ),
          ),
        ],
      );
    }
    if (status == ConnectionStatus.connecting) {
      return Row(
        children: [
          SizedBox(
            width: 14,
            height: 14,
            child: CircularProgressIndicator(
              strokeWidth: 2,
              color: Theme.of(context).colorScheme.primary,
            ),
          ),
          const SizedBox(width: AppSpacing.sm),
          const Expanded(
            child:
                Text('正在与认证服务器通信…',
                    style: TextStyle(fontSize: AppTypography.label)),
          ),
        ],
      );
    }
    return const SizedBox.shrink();
  }
}
