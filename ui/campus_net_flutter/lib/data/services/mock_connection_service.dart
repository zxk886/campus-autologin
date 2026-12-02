import 'dart:async';
import 'dart:math';

import '../../core/models/credential.dart';
import '../../core/services/connection_service.dart';
import 'mock_scenario.dart';

/// 连接服务的内存模拟实现（UI 阶段占位，后期替换为真实认证）。
///
/// **场景触发**：密码框口令 → [MockScenario]（见 `mock_scenario.dart` 的对照表）。
/// 口令只影响本 Mock 的返回值，不触碰 `core` 接口与 UI 结构。
class MockConnectionService implements ConnectionService {
  final Random _rnd = Random();

  /// 常规握手延迟（第一次）
  static const Duration _handshake = Duration(milliseconds: 900);

  /// 成功前的第二次握手
  static const Duration _finalize = Duration(milliseconds: 700);

  /// captcha / 卡住场景：明显更长的等待，用于观察 Connecting 状态
  static const Duration _stuck = Duration(milliseconds: 3600);

  /// 长文案压力测试用的错误信息（≈150 字）
  static const String longMessage =
      '认证失败：校园网认证服务器返回异常状态码 403，可能的原因包括——当前账号已在其他设备登录、'
      '所连接的无线信号属于访客网络而非教学区校园网、账号本月流量额度已用尽、'
      '或认证服务器正在进行维护。请依次确认后重试，若仍失败请联系网络中心并附带本次日志。';

  String _randomIp(String prefix) =>
      '$prefix.${_rnd.nextInt(250) + 2}.${_rnd.nextInt(250) + 2}.${_rnd.nextInt(250) + 2}';

  @override
  Future<ConnectionResult> connect(Credential credential) async {
    final scenario = MockScenario.fromPassword(credential.password);
    MockScenario.current = scenario;

    // 模拟握手延迟（captcha 场景刻意更长 → Connecting 状态可见且「卡住」）
    await Future.delayed(
      scenario == MockScenario.captcha ? _stuck : _handshake,
    );

    final failure = _failureFor(scenario);
    if (failure != null) return failure;

    await Future.delayed(_finalize);
    return ConnectionResult(
      success: true,
      message: '认证成功',
      ip: _randomIp('10'),
      publicIp: _randomIp('${_rnd.nextInt(223) + 1}'),
      account: credential.account,
    );
  }

  /// 场景 → 失败结果（`null` 表示成功路径）。
  ConnectionResult? _failureFor(MockScenario scenario) => switch (scenario) {
        MockScenario.normal => null,
        MockScenario.authFail => const ConnectionResult(
            success: false,
            message: '认证失败：账号或密码错误',
          ),
        MockScenario.offline => const ConnectionResult(
            success: false,
            message: '网络不可用：未检测到可用的校园网络，请确认已连接校园 Wi-Fi',
          ),
        MockScenario.occupied => const ConnectionResult(
            success: false,
            message: '该账号已在其他设备在线，请先退出其他设备后重试',
          ),
        MockScenario.captcha => const ConnectionResult(
            success: false,
            message: '认证需要验证码：请在浏览器完成校园网认证页面的验证码后重试',
          ),
        MockScenario.longError => const ConnectionResult(
            success: false,
            message: longMessage,
          ),
      };

  @override
  Future<void> disconnect() async {
    await Future.delayed(const Duration(milliseconds: 200));
  }
}
