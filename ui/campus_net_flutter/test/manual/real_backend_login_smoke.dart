/// **人工 smoke（默认跳过）**：真实后端 + 真实 `POST /api/login`。
///
/// 为什么单列一个文件：任务书 §24 要求"自动化测试禁止依赖真实校园网 /
/// 真人 CAPTCHA / 实际账号"，真实认证只能在**人工 smoke** 时验证一次调用链。
/// 所以这里用环境变量开关：默认 `flutter test` 会**跳过**它（不计失败），
/// 只有显式设置时才真的跑：
///
/// ```powershell
/// $env:CAMPUS_AUTOLOGIN_ROOT = "D:\campus-autologin"
/// $env:CAMPUS_LINK_REAL_SMOKE = "1"
/// flutter test test/manual/real_backend_login_smoke.dart
/// ```
///
/// 它验证的是**UI 自己的调用链**：`AppController.connect()` →
/// `RealConnectionService.login()` → `ApiClient` → 真实后端 → 解析 →
/// 回读 `/api/status`。**不改后端任何行为**，也不断言"一定认证成功"
/// （当前网络状态不由我们决定）；断言的是"能拿到真实结果并正确解析"。
library;

import 'dart:io';

import 'package:campus_net/core/models/credential.dart';
import 'package:campus_net/data/api/api_client.dart';
import 'package:campus_net/data/services/mock_autostart_service.dart';
import 'package:campus_net/data/services/mock_network_service.dart';
import 'package:campus_net/data/services/real_backend_status_service.dart';
import 'package:campus_net/data/services/real_connection_service.dart';
import 'package:campus_net/data/services/real_log_service.dart';
import 'package:campus_net/presentation/controllers/app_controller.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  final enabled = Platform.environment['CAMPUS_LINK_REAL_SMOKE'] == '1';

  test('真实后端 smoke：Connect → POST /api/login → 回读 /api/status', () async {
    if (!enabled) {
      markTestSkipped('未设置 CAMPUS_LINK_REAL_SMOKE=1：真实认证 smoke 默认跳过');
      return;
    }

    // 默认 ApiClient 会读进程环境（CAMPUS_LINK_API_URL / CAMPUS_AUTOLOGIN_ROOT
    // → data/api.json），端口**动态发现**，不硬编码。
    final client = ApiClient();
    final backend = RealBackendStatusService(client);
    final connection = RealConnectionService(client);
    final controller = AppController(
      connectionService: connection,
      networkService: MockNetworkService(),
      logService: RealLogService(client),
      autostartService: MockAutostartService(),
      backendStatus: backend,
      loginApi: connection,
    );

    try {
      final endpoint = client.endpointOrNull ?? await client.endpoint();
      // ignore: avoid_print
      print('[smoke] 发现地址 = ${endpoint.baseUrl}（source=${endpoint.source}）');

      final before = await backend.fetchStatus(deep: true);
      // ignore: avoid_print
      print('[smoke] 认证前：online=${before.online} ssid=${before.ssid} '
          'ip=${before.ip} last_result=${before.lastResult} '
          'login_count=${before.loginCount}');

      // ← 走的就是界面 Connect 按钮的那条链路
      await controller.connect(const Credential(
        school: '手工 smoke',
        account: 'manual-smoke',
        password: 'not-used-by-backend', // UI 不向后端发送凭据
        autoLogin: false,
      ));

      // ignore: avoid_print
      print('[smoke] 认证结果：status=${controller.status.name} '
          'lastLoginResult=${controller.lastLoginResult} '
          'lastError=${controller.lastError}');

      // 回读真实状态（认证后控制器已自动刷过；这里再显式读一次做证据）
      final after = await backend.fetchStatus(deep: true);
      // ignore: avoid_print
      print('[smoke] 认证后：online=${after.online} ssid=${after.ssid} '
          'ip=${after.ip} last_result=${after.lastResult} '
          'login_count=${after.loginCount} '
          'last_login_at=${after.lastLoginAt}');

      // 断言"链路通 + 结果被正确解析"（不断言"一定认证成功"——网络状态不归 UI 管）：
      // ① 拿到了后端的结果词；
      expect(controller.lastLoginResult, isNotEmpty,
          reason: '真实后端应当返回 last_result');
      // ② 结果词必须是后端词表里的六个之一（UI 不造词）；
      expect(
        const [
          'online',
          'login-ok',
          'unconfirmed',
          'takeover-need',
          'failed',
          'skipped',
        ],
        contains(controller.lastLoginResult),
        reason: '结果词必须来自后端词表',
      );
      // ③ 流程必须走完（没卡在 Authenticating），认证后状态已按真实信号落定。
      expect(controller.loginInFlight, isFalse,
          reason: 'smoke 结束时不得卡在 Authenticating');
      expect(client.endpointOrNull, isNotNull, reason: '地址发现应保持有效');
    } finally {
      controller.dispose();
      client.close();
    }
  }, timeout: const Timeout(Duration(minutes: 3)));
}
