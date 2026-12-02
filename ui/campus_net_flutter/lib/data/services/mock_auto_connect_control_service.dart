/// `AutoConnectControlService` 的 Mock 实现 —— **仅供测试 / 预览**。
///
/// ⚠ 生产装配（`lib/main.dart`）注入的是 `RealAutoConnectControlService`。
/// 这个 Mock **不得**出现在生产对象图里：它只会改内存里的一个 bool，
/// 与"真的启动守望"没有任何关系 —— 一旦被误注入，GAP-01 的假成功会原样回来。
///
/// 存在理由：控制器的单元测试 / 场景测试需要一个可控的启停替身
/// （能按需要成功或失败），而不必真的拉起一个 Python 进程。
library;

import '../../core/services/auto_connect_control_service.dart';

class MockAutoConnectControlService implements AutoConnectControlService {
  MockAutoConnectControlService({
    bool running = false,
    this.enableError,
    this.disableError,
    this.enableDelay = Duration.zero,
    this.disableDelay = Duration.zero,
  }) : _running = running;

  bool _running;

  /// 非空 = `enable()` 一律返回这个原因（模拟"命令起了但守望没出现"）。
  final String? enableError;

  /// 非空 = `disable()` 一律返回这个原因（模拟"停不掉"）。
  final String? disableError;

  final Duration enableDelay;
  final Duration disableDelay;

  /// 当前"仿真"的守望状态（真实实现由后端 `watch_running` 决定）。
  bool get running => _running;

  int enableCalls = 0;
  int disableCalls = 0;

  @override
  Future<String?> enable() async {
    enableCalls++;
    if (enableDelay > Duration.zero) await Future<void>.delayed(enableDelay);
    final error = enableError;
    if (error != null) return error; // 失败：**不改**状态
    _running = true;
    return null;
  }

  @override
  Future<String?> disable() async {
    disableCalls++;
    if (disableDelay > Duration.zero) await Future<void>.delayed(disableDelay);
    final error = disableError;
    if (error != null) return error; // 失败：**不改**状态
    _running = false;
    return null;
  }
}