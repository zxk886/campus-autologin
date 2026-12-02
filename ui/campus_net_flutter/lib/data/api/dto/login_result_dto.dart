/// `POST /api/login` 的响应 DTO。
///
/// ⚠ **形状按实现，不按旧文档**（见 `drift-audit.md` 第 5 条）：
/// 真实响应是**嵌套**的 `status.watch.*` + `status.last_login` / `status.last_result`，
/// 而不是契约里那张"拍平"的字段表。`status.watch` **只有 3 个键**
/// （`watch_running` / `watch_text` / `watch_phase`，没有 pid/last_tick/stale）。
///
/// 自 Phase 1B 起 `POST /api/login` **已真实接通**（`RealConnectionService` 用本 DTO
/// 解析响应）；注释里保留"形状按实现不按旧文档"的结论，避免有人按旧表改回去。
library;

import '../json_reader.dart';
import 'config_dto.dart';

/// `POST /api/login` 的响应。
class LoginResultDto {
  const LoginResultDto({
    required this.ok,
    required this.rc,
    required this.rcText,
    required this.force,
    required this.credentials,
    required this.watchRunning,
    required this.watchText,
    required this.watchPhase,
    required this.lastLogin,
    required this.lastResult,
  });

  /// 等价于 `rc == 0`。
  final bool ok;

  /// 退出码 0..4（`-1` = 后端无法把它转成整数时的异常路径）。
  final int rc;

  /// 与 CLI **同一张 `RC_TEXT` 表** —— 直接显示，UI 不另建成功/失败文案。
  final String rcText;

  /// 回显请求用的 force。
  final bool force;

  /// 凭据状态（只读布尔）。
  final CredentialsStatusDto credentials;

  // ---- 以下是 status.watch.* 的扁平映射（真实嵌套位置见 doc） ----
  final bool watchRunning;
  final String watchText;
  final String watchPhase;

  /// `status.last_login`。
  final String lastLogin;

  /// `status.last_result`（六个结果词之一）。
  final String lastResult;

  factory LoginResultDto.fromJson(Map<String, dynamic> json) {
    const p = r'$';
    final status = readMap(json['status'], 'status');
    final watch = readMap(status['watch'], 'status.watch');
    return LoginResultDto(
      ok: readBool(json, 'ok', p),
      rc: readInt(json, 'rc', p),
      rcText: readString(json, 'rc_text', p),
      force: readBool(json, 'force', p, allowNull: true),
      credentials: CredentialsStatusDto.fromJson(
        readMap(json['credentials'], 'credentials'),
      ),
      watchRunning: readBool(watch, 'watch_running', 'status.watch'),
      watchText: readString(watch, 'watch_text', 'status.watch', allowNull: true),
      watchPhase: readString(watch, 'watch_phase', 'status.watch', allowNull: true),
      lastLogin: readString(status, 'last_login', 'status', allowNull: true),
      lastResult: readString(status, 'last_result', 'status', allowNull: true),
    );
  }
}
