/// 触发一次认证的能力（**Phase 1B 新增**的窄接口）。
///
/// 为什么不直接改 `ConnectionService`：`connect(Credential)` 的语义是
/// "用 UI 的凭据去连"，而真实后端**不接受 UI 传凭据**（凭据在后端自己的
/// 配置/凭据库里，见 `--set-password`）。两者语义不同，硬塞进同一个方法
/// 会把"UI 有密码"这件事带进数据链路 —— 那正是本案要避免的（§14 禁止第二套凭据存储）。
///
/// 所以：`ConnectionService` 保持原样（Mock 与测试仍用它），
/// 真实实现额外实现本接口，由装配层显式注入给控制器。
library;

import '../models/login_outcome.dart';

abstract class LoginApi {
  /// 触发一次认证（`POST /api/login`）。
  ///
  /// [force] true = 忽略在线状态强制提交一次（等价 CLI `--force`，默认）；
  /// false = 仅当不在线时才认证（后端 `ensure_login` 语义）。
  /// **同步阻塞**：后端最坏要等 90 秒网络就绪，客户端超时用
  /// `ApiClient.longTimeout`（120s）。
  Future<LoginOutcome> login({bool force = true});

  /// 本后端是否支持"断开"。当前 `POST /api/login` 之外没有断开端点 → false，
  /// 界面据此把 Disconnect 显示为不可用（**不伪造断开**）。
  bool get disconnectSupported;
}
