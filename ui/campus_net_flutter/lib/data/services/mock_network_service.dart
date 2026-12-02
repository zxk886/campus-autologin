import 'dart:async';
import 'dart:math';

import '../../core/services/network_service.dart';
import 'mock_scenario.dart';

/// 网络检测服务的内存模拟实现。
///
/// **与场景联动**：当 [MockScenario.current] 为 `offline`（口令 `offline`
/// 触发的「无可用网络」）时，检测结果为空：
/// - `getPublicIp()` / `getLocalIp()` 返回**空串**
/// - `pingLatency()` 返回 **0**
///
/// UI 侧无需任何改动即可正确表达「没有数据」：
/// 首页延迟 0 → `Not available`；网络信息页空值 → `暂未获取`。
class MockNetworkService implements NetworkService {
  final Random _rnd = Random();

  @override
  Future<int> pingLatency() async {
    await Future.delayed(const Duration(milliseconds: 150));
    if (MockScenario.current.isOffline) return 0;
    return 8 + _rnd.nextInt(40);
  }

  @override
  Future<String> getPublicIp() async {
    await Future.delayed(const Duration(milliseconds: 150));
    if (MockScenario.current.isOffline) return '';
    return '${_rnd.nextInt(223) + 1}.${_rnd.nextInt(256)}.${_rnd.nextInt(256)}.${_rnd.nextInt(254) + 1}';
  }

  @override
  Future<String> getLocalIp() async {
    await Future.delayed(const Duration(milliseconds: 100));
    if (MockScenario.current.isOffline) return '';
    return '10.${_rnd.nextInt(191) + 10}.${_rnd.nextInt(250) + 2}.${_rnd.nextInt(250) + 2}';
  }
}
