/// `ConnectionService` + `LoginApi` 的真实实现。
///
/// ## 认证由后端完成，UI 只发起与呈现
///
/// [login] 发一次 `POST /api/login`（请求体 `{"force": true}`，与后端
/// `LoginRequest` 契约一致），然后把响应按**真实嵌套结构**解析成
/// [LoginOutcome]。UI **不传密码**（后端自己从配置/凭据库取），
/// 也不实现任何 retry / watchdog —— 那些全部归后端。
///
/// ## HTTP 200 ≠ 认证成功（本轮最重要的语义）
///
/// 后端 `/api/login` 永远返回 200，成败写在 `rc` / `rc_text` / `last_result` 里。
/// 所以这里**不把 HTTP 成功当认证成功**：HTTP 层错误由 `ApiClient` 抛
/// `ApiHttpError`，业务结果一律走 [LoginOutcome.kind]。
///
/// ## [disconnect]
///
/// 后端没有断开端点 → [disconnectSupported] 为 false，[disconnect] 刻意什么都不做。
/// 控制器据此把按钮显示为不可用（**不伪造断开、不碰网卡**）。
library;

import '../../core/models/credential.dart';
import '../../core/models/login_outcome.dart';
import '../../core/services/connection_service.dart';
import '../../core/services/login_api.dart';
import '../api/api_client.dart';
import '../api/dto/login_result_dto.dart';

class RealConnectionService implements ConnectionService, LoginApi {
  RealConnectionService(this._client, {Duration? loginTimeout})
      : _loginTimeout = loginTimeout ?? ApiClient.longTimeout;

  /// 与状态/日志服务**共用同一个** `ApiClient`
  /// （地址发现缓存与连接复用共享，后端换端口时行为一致）。
  final ApiClient _client;

  /// 认证请求超时。默认与后端契约一致（`API_LONG_TIMEOUT_SEC = 120`，
  /// 覆盖后端最坏 90s 的等待窗口）；测试可注入更短的值。
  final Duration _loginTimeout;

  /// 后端没有 `POST /api/disconnect` 之类的端点（本轮保持冻结）。
  @override
  bool get disconnectSupported => false;

  /// 触发一次认证。
  @override
  Future<LoginOutcome> login({bool force = true}) async {
    // 契约：请求体可选，只有一个字段 `force`（不自己造参数）。
    // 超时用 long timeout：后端认证最坏等 90s 网络就绪（WAIT_NET_MAX），
    // 客户端 API_LONG_TIMEOUT_SEC = 120s，覆盖合法执行窗口。
    final json = await _client.postJson(
      '/api/login',
      {'force': force},
      timeout: _loginTimeout,
    );
    final dto = LoginResultDto.fromJson(json);
    return LoginOutcome(
      ok: dto.ok,
      rc: dto.rc,
      rcText: dto.rcText,
      force: dto.force,
      lastResult: dto.lastResult,
      kind: LoginOutcome.classify(rc: dto.rc, lastResult: dto.lastResult),
      watchRunning: dto.watchRunning,
      watchText: dto.watchText,
      watchPhase: dto.watchPhase,
      lastLogin: dto.lastLogin,
      credentialsConfigured: dto.credentials.configured,
      credentialsDetail: dto.credentials.detail,
    );
  }

  /// 旧接口的 `connect()`：语义 = "用户按了 Connect" → 走一次真实认证。
  ///
  /// 接了 `loginApi` 的控制器会直接调 [login]（拿到完整结果：rc / 结果词 /
  /// 守望状态）；这里保留实现只为满足既有接口契约。
  @override
  Future<ConnectionResult> connect(Credential credential) async {
    final outcome = await login();
    return ConnectionResult(
      success: outcome.isSuccess,
      message: outcome.userMessage,
      account: credential.account,
    );
  }

  @override
  Future<void> disconnect() async {
    // 后端无断开端点：不伪造（见类注释）。
  }
}
