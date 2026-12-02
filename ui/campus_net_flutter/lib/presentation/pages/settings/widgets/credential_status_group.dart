import 'package:flutter/material.dart';

import '../../../../core/models/backend_config_snapshot.dart';
import '../../../../design/typography.dart';
import '../../../widgets/info_group.dart';
import '../../../widgets/setting_tile.dart';

/// 凭据状态分组（Phase 2 · **只读**）。
///
/// 后端只提供"有没有"，**永不返回用户名/口令/密文**
/// （`/api/config` 的 `credentials` 只有 4 个布尔 + 一句说明，且 `api_unit`
/// 有"三重不泄凭据"断言）。所以这里：
///
/// - **当前账号**（v1.1 GAP-06）：显示的是**真正参与认证**的那个账号 ——
///   来源是**本机凭据库**（`AppController.currentAccount`，界面本来就要用它
///   登录，账号不是机密），**不是**后端返回值、也不是 `settings.json` 里那份
///   可能过期的镜像。空串 → 明确报"未配置"，不编造；
/// - 其余各行只显示 `configured / has_username / has_password / dpapi_ok / detail`；
/// - **不**显示 `source_ip`（那是诊断字段，不是凭据 UI 字段）；
/// - **没有任何输入框、没有任何写入口** —— 改凭据请到「连接管理」页
///   （那里有 GAP-04 的凭据完整性前置判定）。
class CredentialStatusGroup extends StatelessWidget {
  const CredentialStatusGroup({
    super.key,
    required this.credentials,
    required this.loaded,
    required this.error,
    this.account = '',
  });

  final BackendCredentialsStatus credentials;

  /// **当前有效账号**（本机凭据库那份凭据的账号；空 = 本机没有）。
  final String account;

  /// 是否成功取到过（false = 取不到，显示原因而不是"未配置"）。
  final bool loaded;
  final String? error;

  @override
  Widget build(BuildContext context) {
    if (!loaded) {
      return InfoGroup(
        title: '凭据状态（只读）',
        children: [
          SettingTile(
            title: '当前账号',
            subtitle: '本机凭据库',
            trailing: Text(
              account.isEmpty ? '未配置' : account,
              style: const TextStyle(fontSize: AppTypography.label),
            ),
          ),
          SettingTile(
            title: 'Backend unavailable',
            subtitle: error ?? '未取到后端配置，凭据状态未知',
          ),
        ],
      );
    }

    return InfoGroup(
      title: '凭据状态（只读）',
      children: [
        SettingTile(
          title: '当前账号',
          // 来源写清楚：这一行**不来自后端**（后端只回答"在不在"），
          // 它是本机凭据库那份凭据的账号，也就是真正拿去认证的那个。
          subtitle: '来自本机凭据库（实际参与认证的账号）',
          trailing: Text(
            account.isEmpty ? '未配置' : account,
            style: TextStyle(
              fontSize: AppTypography.label,
              fontWeight: account.isEmpty ? FontWeight.w400 : FontWeight.w600,
              color: Theme.of(context)
                  .colorScheme
                  .onSurface
                  .withValues(alpha: account.isEmpty ? 0.5 : 0.9),
            ),
          ),
        ),
        SettingTile(
          title: '已配置',
          subtitle: credentials.detail.isEmpty ? null : credentials.detail,
          trailing: _BoolMark(value: credentials.configured),
        ),
        SettingTile(
          title: '用户名存在',
          subtitle: '后端只回答"在不在"，不返回内容',
          trailing: _BoolMark(value: credentials.hasUsername),
        ),
        SettingTile(
          title: '口令存在',
          subtitle: '凭据存放在 Windows 凭据库（DPAPI）',
          trailing: _BoolMark(value: credentials.hasPassword),
        ),
        SettingTile(
          // 2026-10-05 凭据硬化后，后端 `dpapi_ok` 的含义已从"DPAPI 能解开"
          // 扩成"**凭据可用**（能取到口令）"—— 主来源可能是凭据管理器。
          // 标签跟着改，否则用户会以为口令一定存在 DPAPI 密文里。
          title: '凭据可用',
          subtitle: '当前用户能否解开已存凭据',
          trailing: _BoolMark(value: credentials.dpapiOk),
        ),
        const SettingTile(
          title: '修改凭据',
          subtitle: 'Credential changes require a separate security review.',
          trailing: _NotSupportedMark(),
        ),
      ],
    );
  }
}

/// 是 / 否 标记（沿用主题色，不引入新颜色）。
class _BoolMark extends StatelessWidget {
  const _BoolMark({required this.value});

  final bool value;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Text(
      value ? 'Yes' : 'No',
      style: TextStyle(
        fontSize: AppTypography.caption,
        fontWeight: FontWeight.w600,
        color: value
            ? scheme.onSurface
            : scheme.onSurface.withValues(alpha: 0.5),
      ),
    );
  }
}

/// "不支持/未开放"标记。
class _NotSupportedMark extends StatelessWidget {
  const _NotSupportedMark();

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Text(
      'Not supported',
      style: TextStyle(
        fontSize: AppTypography.caption,
        color: scheme.onSurface.withValues(alpha: 0.5),
      ),
    );
  }
}
