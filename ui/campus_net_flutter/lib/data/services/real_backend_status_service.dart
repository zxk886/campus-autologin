/// `BackendStatusService` 的真实实现：`GET /api/status` → [BackendSnapshot]。
///
/// 映射规则（DTO → 业务概念）只在这一处发生：
/// - `network.online`（三态）→ [BackendSnapshot.online]；
/// - `service.last_login_at` / `meta.generated_at` 的 `"YYYY-MM-DD HH:MM:SS"`
///   在本层解析成 `DateTime`（解析不出给 null，**不猜**当前时间）；
/// - `watch` 段只暴露 `watch_running`（判据）+ phase/stale。
library;

import '../../core/models/backend_snapshot.dart';
import '../../core/services/backend_status_service.dart';
import '../api/api_client.dart';
import '../api/dto/status_dto.dart';

class RealBackendStatusService implements BackendStatusService {
  RealBackendStatusService(this._client);

  final ApiClient _client;

  @override
  Future<BackendSnapshot> fetchStatus({bool deep = false}) async {
    // 2026-10-06 discovery 加固：**先握手再取状态**。
    // `data/api.json` 存在 ≠ 后端可用（可能是上一个实例的残留 D5，或刚写完
    // 文件还没开始 accept 的 D7）。握手是"DISCOVERED → CONNECTED"的唯一凭据；
    // 每次（重新）发现只做一次，成功后同一 endpoint 不再重复握手。
    await _client.ensureConnected(
        timeout: deep ? ApiClient.longTimeout : ApiClient.defaultTimeout);
    // 契约：`deep` 只有取 0/false/no/off 时是浅探测，其它值都会跑真探测。
    final json = await _client.getJson(
      '/api/status',
      query: {'deep': deep ? '1' : 'false'},
      timeout: deep ? ApiClient.longTimeout : ApiClient.defaultTimeout,
    );
    return _toSnapshot(StatusDto.fromJson(json));
  }

  @override
  Future<Duration> measureLatency() =>
      _client.measureRoundTrip('/api/status', timeout: ApiClient.defaultTimeout);

  static BackendSnapshot _toSnapshot(StatusDto dto) => BackendSnapshot(
        deep: dto.meta.deep,
        ssid: dto.network.ssid,
        ip: dto.network.ip,
        wifiText: dto.network.wifiText,
        online: dto.network.online,
        verdict: dto.network.verdict,
        detail: dto.network.detail,
        gateway: dto.network.gateway,
        dns: dto.network.dns,
        https: dto.network.https,
        portal: dto.portal.portal,
        portalText: dto.portal.portalText,
        lastResult: dto.service.lastResult,
        lastResultText: dto.service.lastResultText,
        lastLoginAt: parseBackendTimestamp(dto.service.lastLoginAt),
        loginCount: dto.service.loginCount,
        lastError: dto.service.lastError,
        watchRunning: dto.watch.running,
        watchPhase: dto.watch.phase,
        watchStale: dto.watch.stale,
        dbOk: dto.service.dbOk,
        dbText: dto.service.dbText,
        autostartOk: dto.service.autostartOk,
        autostartText: dto.service.autostartText,
        autostartMode: dto.service.autostartMode,
        ocrOk: dto.service.ocrOk,
        ocrText: dto.service.ocrText,
        healthy: dto.health.ok,
        badItems: dto.health.badItems,
        generatedAt: parseBackendTimestamp(dto.meta.generatedAt),
        // 延迟由客户端另测（measureLatency），这里不带 —— 避免把"没测"显示成 0
        latency: null,
        latencyMeasured: false,
      );

  /// 后端时间戳是 `"YYYY-MM-DD HH:MM:SS"`（本地无时区），空串/null → null。
  static DateTime? parseBackendTimestamp(String raw) {
    final s = raw.trim();
    if (s.isEmpty) return null;
    return DateTime.tryParse(s.replaceFirst(' ', 'T'));
  }
}
