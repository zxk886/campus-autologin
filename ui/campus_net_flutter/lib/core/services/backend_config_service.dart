/// 后端生效配置来源（**Phase 2 新增**的窄接口，与 `AppSettings` 完全分开）。
///
/// 只有**读**：后端 `/api/config` 刻意不设写入口（`POST /api/config` 不在路由表里，
/// 且 `api_unit` 有断言禁止它出现）。所以这里也**不存在**任何 write 方法 ——
/// UI 无法、也不应该假装能改后端配置。
library;

import '../models/backend_config_snapshot.dart';

abstract class BackendConfigService {
  /// 取一次后端生效配置（`GET /api/config`，10 秒超时）。
  ///
  /// 失败时抛 `BackendFailure`（沿用 `core/services/backend_failure.dart` 的分类），
  /// **绝不返回默认值/假配置** —— 界面宁可显示 `Backend unavailable`。
  Future<BackendConfigSnapshot> fetchConfig();
}
