/// 后端状态来源（**Phase 1 新增**的接口）。
///
/// 为什么另开一个接口而不是改 `NetworkService`：
/// `NetworkService` 只有 pingLatency / getPublicIp / getLocalIp 三个方法，
/// 表达不了"SSID / 是否可达 / 认证结果 / 守望状态"这些后端概念；
/// 而改动**既有接口**会波及全部实现与测试。所以这里新增一个窄接口，
/// 由 `RealNetworkService` / `RealConnectionService` 共用一个实现。
///
/// 既有接口（`NetworkService` / `ConnectionService` / `LogService` /
/// `AutostartService` / `SettingsRepository`）**一字未改**。
library;

import '../models/backend_snapshot.dart';

/// 取后端状态快照。
abstract class BackendStatusService {
  /// 取一次状态。
  ///
  /// [deep] = false 走浅探测（零网络请求，首屏用）；
  /// true 会真的做 DNS/HTTPS/门户探测（后端文档：调用方必须放后台，
  /// 因此本方法永远是 async 且绝不在 build 里同步调用）。
  Future<BackendSnapshot> fetchStatus({bool deep = false});

  /// **客户端实测**的往返耗时（Dashboard 的 Latency 用它，并标注为客户端测量）。
  Future<Duration> measureLatency();
}
