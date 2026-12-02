import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../design/spacing.dart';
import '../../../design/typography.dart';
import '../../controllers/app_controller.dart';
import 'widgets/about_group.dart';
import 'widgets/advanced_settings_group.dart';
import 'widgets/appearance_settings_group.dart';
import 'widgets/backend_config_group.dart';
import 'widgets/connection_settings_group.dart';
import 'widgets/credential_clear_group.dart';
import 'widgets/credential_status_group.dart';
import 'widgets/log_settings_group.dart';
import 'widgets/network_settings_group.dart';

/// 设置页（Windows / macOS 设置风格：分组容器 + 行式控件）。
class SettingsPage extends StatefulWidget {
  const SettingsPage({super.key});

  @override
  State<SettingsPage> createState() => _SettingsPageState();
}

class _SettingsPageState extends State<SettingsPage> {
  /// 昵称输入控制器（页面级持有，避免每次重建丢失输入）
  late final TextEditingController _nicknameCtrl;

  @override
  void initState() {
    super.initState();
    final controller = context.read<AppController>();
    _nicknameCtrl = TextEditingController(text: controller.nickname);

    // Phase 2：**进入设置页时**取一次后端生效配置（`GET /api/config`，只读）。
    // 刻意放在 post-frame：refresh 会 notifyListeners，build 期间直接调会撞
    // "setState during build"。也不放进轮询（避免每次 rebuild 都打后端）。
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) controller.refreshBackendConfig();
    });
  }

  @override
  void dispose() {
    _nicknameCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<AppController>();
    final config = controller.config;
    final scheme = Theme.of(context).colorScheme;

    return Scaffold(
      backgroundColor: Colors.transparent,
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 560),
          child: ListView(
            padding: const EdgeInsets.all(AppSpacing.xl),
            children: [
              Text(
                '设置',
                style: TextStyle(
                  fontSize: AppTypography.pageTitle,
                  fontWeight: FontWeight.w600,
                  color: scheme.onSurface,
                ),
              ),
              const SizedBox(height: AppSpacing.xl),

              ConnectionSettingsGroup(
                config: config,
                // 自启状态由后端提供（**真实**状态；`/api/status` → autostart_*）。
                // v1.1 GAP-05：开关可改 —— 真的建/删 ONLOGON 计划任务，
                // 改完由真实状态确认；没有实现或后端不可用时置灰（不假装能改）。
                autostartOk: controller.autostartEnabled,
                autostartText: controller.autostartText,
                autostartMode: controller.autostartMode,
                autostartError: controller.autostartError,
                onAutostartChanged: controller.autostartControllable
                    ? controller.setAutostart
                    : null,
                // 断线自愈 = 守望；显示它的**真实运行状态**（不是硬编码 true）
                watchRunning: controller.watchRunning,
                backendAvailable: controller.backendAvailable,
              ),
              const SizedBox(height: AppSpacing.lg),

              NetworkSettingsGroup(
                config: config,
                onChanged: controller.updateConfig,
              ),
              const SizedBox(height: AppSpacing.lg),

              LogSettingsGroup(
                config: config,
                onChanged: controller.updateConfig,
              ),
              const SizedBox(height: AppSpacing.lg),

              AppearanceSettingsGroup(
                background: controller.background,
                onChanged: controller.updateBackground,
                onReset: controller.resetBackground,
                nicknameCtrl: _nicknameCtrl,
                onNicknameChanged: controller.updateNickname,
                displayName: controller.displayName,
                textContrast: controller.textContrast,
                onTextContrastChanged: controller.updateTextContrast,
                onAdoptBackground: controller.adoptBackground,
              ),
              const SizedBox(height: AppSpacing.lg),

              const AdvancedSettingsGroup(),
              const SizedBox(height: AppSpacing.lg),

              // Phase 2：后端生效配置（**只读**，无写控件）+ 凭据状态（只读）
              BackendConfigGroup(
                items: controller.backendConfigItems,
                note: controller.backendConfigNote,
                loaded: controller.backendConfigLoaded,
                loading: controller.backendConfigLoading,
                error: controller.backendConfigError,
                onRefresh: () => controller.refreshBackendConfig(),
              ),
              const SizedBox(height: AppSpacing.lg),

              CredentialStatusGroup(
                credentials: controller.backendCredentials,
                // v1.1 GAP-06：显示**实际参与认证**的账号（本机凭据库那份），
                // 不是 settings.json 里可能过期的镜像。
                account: controller.currentAccount,
                loaded: controller.backendConfigLoaded,
                error: controller.backendConfigError,
              ),
              const SizedBox(height: AppSpacing.lg),

              // 清除凭据（危险操作）：确认后调后端 CLI 的同一份 purge，
              // 再以 `GET /api/config` 的真值判定成败 —— 界面不自己删。
              CredentialClearGroup(
                supported: controller.purgeSupported,
                running: controller.purgeRunning,
                outcome: controller.purgeOutcome,
                onClear: () => controller.clearCredentials(),
              ),
              const SizedBox(height: AppSpacing.lg),

              const AboutGroup(),
            ],
          ),
        ),
      ),
    );
  }
}
