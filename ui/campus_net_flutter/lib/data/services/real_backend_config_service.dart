/// `BackendConfigService` 的真实实现：`GET /api/config` → [BackendConfigSnapshot]。
///
/// 映射只在这一处发生（DTO → 只读业务形状）。**不做任何兜底**：
/// 字段缺失/类型不符由 `ConfigDto.fromJson` 抛 `ApiContractError`
/// （宁可让契约漂移被看见，也不要静默显示假值）。
library;

import '../../core/models/backend_config_snapshot.dart';
import '../../core/services/backend_config_service.dart';
import '../api/api_client.dart';
import '../api/api_errors.dart';
import '../api/dto/config_dto.dart';

class RealBackendConfigService implements BackendConfigService {
  RealBackendConfigService(this._client, {Duration? timeout})
      : _timeout = timeout ?? ApiClient.defaultTimeout;

  final ApiClient _client;

  /// 请求超时。默认 10 秒（与后端契约一致：`/api/config` 是纯本地读文件）；
  /// 测试可注入更短的值，让"后端不可用"用例不必等满 10 秒。
  final Duration _timeout;

  @override
  Future<BackendConfigSnapshot> fetchConfig() async {
    final json = await _client.getJson('/api/config', timeout: _timeout);
    final dto = ConfigDto.fromJson(json);
    if (!dto.ok) {
      // 后端理论上永远 ok=true；真出现 false 就是契约异常，如实报而不是当空列表
      throw const ApiContractError('配置端点返回 ok=false（期望恒为 true）');
    }

    return BackendConfigSnapshot(
      items: dto.items
          .map((e) => BackendConfigItem(
                key: e.key,
                value: e.value, // ⚠ 多态原样透传：String / int / bool
                source: e.source,
                sourceText: e.sourceText,
                flag: e.flag,
                env: e.env,
                defaultFrom: e.defaultFrom,
                doc: e.doc,
              ))
          .toList(growable: false),
      credentials: BackendCredentialsStatus(
        configured: dto.credentials.configured,
        hasUsername: dto.credentials.hasUsername,
        hasPassword: dto.credentials.hasPassword,
        dpapiOk: dto.credentials.dpapiOk,
        detail: dto.credentials.detail,
      ),
      note: dto.note,
    );
  }
}
