import '../../core/services/autostart_service.dart';

/// `AutostartService` 的内存模拟实现 —— **仅供测试 / 预览**。
///
/// ⚠ 生产装配（`lib/main.dart`）注入的是 `RealAutostartService`（真的建/删
/// 计划任务）。这个 Mock 只改内存里的一个 bool，与 Windows 启动项毫无关系 ——
/// 一旦被误注入，"开关看着能点、开机其实什么都没发生"的假能力就回来了。
class MockAutostartService implements AutostartService {
  MockAutostartService({
    bool enabled = false,
    this.enableError,
    this.disableError,
  }) : _enabled = enabled;

  bool _enabled;

  /// 非空 = 对应方向一律返回这个原因（模拟 Windows 操作失败）。
  final String? enableError;
  final String? disableError;

  /// 当前"仿真"的开机自启状态。
  bool get enabled => _enabled;

  int enableCalls = 0;
  int disableCalls = 0;

  @override
  Future<String?> enable() async {
    enableCalls++;
    final error = enableError;
    if (error != null) return error; // 失败：**不改**状态
    _enabled = true;
    return null;
  }

  @override
  Future<String?> disable() async {
    disableCalls++;
    final error = disableError;
    if (error != null) return error;
    _enabled = false;
    return null;
  }
}