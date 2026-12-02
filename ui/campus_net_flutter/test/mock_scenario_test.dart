import 'package:campus_net/core/models/credential.dart';
import 'package:campus_net/data/services/mock_connection_service.dart';
import 'package:campus_net/data/services/mock_network_service.dart';
import 'package:campus_net/data/services/mock_scenario.dart';
import 'package:flutter_test/flutter_test.dart';

Credential _cred(String password) => Credential(
      school: '测试学校',
      account: 'student01',
      password: password,
    );

void main() {
  setUp(() => MockScenario.current = MockScenario.normal);
  tearDown(() => MockScenario.current = MockScenario.normal);

  group('口令 → 场景映射', () {
    test('约定口令（大小写 / 空格不敏感）', () {
      expect(MockScenario.fromPassword('error'), MockScenario.authFail);
      expect(MockScenario.fromPassword(' ERROR '), MockScenario.authFail);
      expect(MockScenario.fromPassword('offline'), MockScenario.offline);
      expect(MockScenario.fromPassword('Occupied'), MockScenario.occupied);
      expect(MockScenario.fromPassword('captcha'), MockScenario.captcha);
      expect(MockScenario.fromPassword('longerror'), MockScenario.longError);
    });

    test('其他密码 → normal（不影响正常使用）', () {
      expect(MockScenario.fromPassword('my-real-password'), MockScenario.normal);
      expect(MockScenario.fromPassword(''), MockScenario.normal);
    });

    test('isFailure / isOffline 语义', () {
      expect(MockScenario.normal.isFailure, isFalse);
      expect(MockScenario.offline.isFailure, isTrue);
      expect(MockScenario.offline.isOffline, isTrue);
      expect(MockScenario.authFail.isOffline, isFalse);
    });
  });

  group('MockConnectionService 场景结果', () {
    test('normal：认证成功并分配 IP', () async {
      final result = await MockConnectionService().connect(_cred('any'));
      expect(result.success, isTrue);
      expect(result.ip, isNotNull);
      expect(result.publicIp, isNotNull);
      expect(MockScenario.current, MockScenario.normal);
    });

    test('authFail / offline / occupied / captcha：失败且原因为中文可读文案', () async {
      const expected = {
        'error': '认证失败：账号或密码错误',
        'offline': '网络不可用：未检测到可用的校园网络，请确认已连接校园 Wi-Fi',
        'occupied': '该账号已在其他设备在线，请先退出其他设备后重试',
        'captcha': '认证需要验证码：请在浏览器完成校园网认证页面的验证码后重试',
      };

      for (final entry in expected.entries) {
        final result = await MockConnectionService().connect(_cred(entry.key));
        expect(result.success, isFalse, reason: entry.key);
        expect(result.message, entry.value, reason: entry.key);
      }
    });

    test('longError：超长失败原因（长文案压力测试用）', () async {
      final result = await MockConnectionService().connect(_cred('longerror'));
      expect(result.success, isFalse);
      expect(result.message, MockConnectionService.longMessage);
      expect(result.message!.length, greaterThan(100));
    });

    test('每次连接都会刷新 MockScenario.current', () async {
      await MockConnectionService().connect(_cred('offline'));
      expect(MockScenario.current, MockScenario.offline);
      await MockConnectionService().connect(_cred('whatever'));
      expect(MockScenario.current, MockScenario.normal);
    });
  });

  group('MockNetworkService 与 offline 场景联动', () {
    test('offline：检测不到任何数据（空串 / 0）', () async {
      MockScenario.current = MockScenario.offline;
      final service = MockNetworkService();
      expect(await service.getPublicIp(), '');
      expect(await service.getLocalIp(), '');
      expect(await service.pingLatency(), 0);
    });

    test('normal：返回可用数据', () async {
      MockScenario.current = MockScenario.normal;
      final service = MockNetworkService();
      expect((await service.getPublicIp()).isNotEmpty, isTrue);
      expect(await service.pingLatency(), greaterThan(0));
    });
  });
}
