/// `NetworkService` 的真实实现（**实现既有接口，接口与页面都不动**）。
///
/// - `getLocalIp()` → `status.network.ip`（浅探测也真取）；
/// - `pingLatency()` → **客户端实测**一次 `GET /api/status?deep=false` 的往返
///   （后端没有 latency 字段；这是本机到本机的一次 HTTP 往返，**不是**后端上报值）；
/// - `getPublicIp()` → **空串**：后端不提供公网 IP，界面显示占位。
///   ⚠ 绝不伪造/随机生成（替换掉的旧 Mock 就是随机 IP）。
library;

import '../../core/services/backend_status_service.dart';
import '../../core/services/network_service.dart';

class RealNetworkService implements NetworkService {
  RealNetworkService(this._backend);

  final BackendStatusService _backend;

  @override
  Future<int> pingLatency() async {
    final elapsed = await _backend.measureLatency();
    return elapsed.inMilliseconds;
  }

  @override
  Future<String> getLocalIp() async {
    final snapshot = await _backend.fetchStatus();
    final ip = snapshot.ip.trim();
    // 后端在"没有 IP"时给的是 `无` 或空串 —— 两者都表示"没有数据"
    if (ip.isEmpty || ip == '无' || ip == '未检测') return '';
    return ip;
  }

  @override
  Future<String> getPublicIp() async => '';
}
