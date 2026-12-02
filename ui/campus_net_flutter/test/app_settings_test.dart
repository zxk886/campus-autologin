import 'dart:convert';

import 'package:campus_net/core/models/app_settings.dart';
import 'package:campus_net/core/models/connection_config.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('AppSettings 默认值', () {
    test('默认值与「首次运行」表现一致', () {
      final d = AppSettings.defaults();
      expect(d.settingsVersion, AppSettings.currentVersion);
      expect(d.closeToTray, isTrue); // 默认最小化到托盘
      expect(d.nickname, isEmpty);
      expect(d.textContrast, 0.22); // 与 AppTypography.enhancementDefault 一致
      expect(d.account, isEmpty);
      expect(d.school, isEmpty);
      expect(d.autoLogin, isFalse);
      expect(d.connection.autoConnect, isFalse);
      expect(d.background.imagePath, BackgroundSettings.defaults.imagePath);
      expect(d.background.isAsset, isTrue);
      expect(d.background.scale, 1.0);
      expect(d.background.enabled, isTrue);
      expect(d.background.autoFocus, isTrue);
    });

    test('默认值中不含任何密码字段', () {
      final json = jsonEncode(AppSettings.defaults().toJson());
      expect(json.toLowerCase().contains('password'), isFalse);
      expect(json.toLowerCase().contains('token'), isFalse);
    });
  });

  group('toJson / fromJson', () {
    test('往返一致（round-trip）', () {
      final source = AppSettings.defaults().copyWith(
        closeToTray: false,
        nickname: '小张',
        textContrast: 0.35,
        account: 'student01',
        school: '测试大学',
        autoLogin: true,
        connection: const ConnectionConfig(
          autoStart: true,
          autoConnect: true,
          retryOnFail: false,
          checkIntervalSec: 30,
          saveLogs: false,
          mode: ConnectionMode.manual,
        ),
        background: const BackgroundSettings(
          imagePath: r'C:\Users\me\pic.png',
          isAsset: false,
          alignmentX: -0.4,
          alignmentY: 0.25,
          scale: 1.2,
          overlayOpacity: 0.12,
          enabled: true,
          autoFocus: false,
        ),
      );

      final json = jsonDecode(jsonEncode(source.toJson())) as Map<String, dynamic>;
      final restored = AppSettings.fromJson(json);

      expect(restored.settingsVersion, AppSettings.currentVersion);
      expect(restored.closeToTray, isFalse);
      expect(restored.nickname, '小张');
      expect(restored.textContrast, 0.35);
      expect(restored.account, 'student01');
      expect(restored.school, '测试大学');
      expect(restored.autoLogin, isTrue);
      expect(restored.connection.autoStart, isTrue);
      expect(restored.connection.autoConnect, isTrue);
      expect(restored.connection.retryOnFail, isFalse);
      expect(restored.connection.checkIntervalSec, 30);
      expect(restored.connection.saveLogs, isFalse);
      expect(restored.connection.mode, ConnectionMode.manual);
      expect(restored.background.imagePath, r'C:\Users\me\pic.png');
      expect(restored.background.isAsset, isFalse);
      expect(restored.background.alignmentX, closeTo(-0.4, 1e-9));
      expect(restored.background.alignmentY, closeTo(0.25, 1e-9));
      expect(restored.background.scale, closeTo(1.2, 1e-9));
      expect(restored.background.overlayOpacity, closeTo(0.12, 1e-9));
      expect(restored.background.autoFocus, isFalse);
    });

    test('字段缺失 → 各自回落默认值（旧版本文件兼容）', () {
      final restored = AppSettings.fromJson({'settingsVersion': 1});
      final d = AppSettings.defaults();
      expect(restored.closeToTray, d.closeToTray);
      expect(restored.nickname, d.nickname);
      expect(restored.textContrast, d.textContrast);
      expect(restored.connection.autoConnect, d.connection.autoConnect);
      expect(restored.background.imagePath, d.background.imagePath);
    });

    test('未知字段被忽略（新版本文件在旧版本读取时不报错）', () {
      final restored = AppSettings.fromJson({
        'settingsVersion': 99,
        'futureField': {'nested': true},
        'nickname': 'Keep',
        'connection': {'autoConnect': true, 'futureMode': 'x'},
      });
      expect(restored.settingsVersion, 99); // 版本号原样保留
      expect(restored.nickname, 'Keep');
      expect(restored.connection.autoConnect, isTrue);
    });

    test('类型错误 → 该字段回落默认值，其余字段仍生效', () {
      final restored = AppSettings.fromJson({
        'closeToTray': 'yes', // 应为 bool
        'nickname': 123, // 应为 String
        'textContrast': 'high', // 应为 num
        'account': 'student02', // 正确
        'connection': 'not-a-map', // 应为 Map
        'background': 42,
      });
      final d = AppSettings.defaults();
      expect(restored.closeToTray, d.closeToTray);
      expect(restored.nickname, d.nickname);
      expect(restored.textContrast, d.textContrast);
      expect(restored.account, 'student02');
      expect(restored.connection.autoConnect, d.connection.autoConnect);
      expect(restored.background.imagePath, d.background.imagePath);
    });

    test('数值越界 → 收敛到合法区间（损坏文件不会把非法值带进 UI）', () {
      final restored = AppSettings.fromJson({
        'textContrast': 9.9,
        'background': {
          'scale': 99.0,
          'overlayOpacity': -5.0,
          'alignmentX': 12.0,
          'alignmentY': -12.0,
        },
      });
      expect(restored.textContrast, 1.0);
      expect(restored.background.scale, 1.6);
      expect(restored.background.overlayOpacity, 0.0);
      expect(restored.background.alignmentX, 1.0);
      expect(restored.background.alignmentY, -1.0);
    });
  });

  group('ConnectionConfig 序列化', () {
    test('mode 以名称读写，未知名称回落默认', () {
      expect(
        ConnectionConfig.fromJson({'mode': 'manual'}).mode,
        ConnectionMode.manual,
      );
      expect(
        ConnectionConfig.fromJson({'mode': '不存在'}).mode,
        const ConnectionConfig().mode,
      );
    });

    test('缺字段回落默认值', () {
      final c = ConnectionConfig.fromJson({});
      const d = ConnectionConfig();
      expect(c.autoStart, d.autoStart);
      expect(c.autoConnect, d.autoConnect);
      expect(c.retryOnFail, d.retryOnFail);
      expect(c.checkIntervalSec, d.checkIntervalSec);
      expect(c.saveLogs, d.saveLogs);
      expect(c.mode, d.mode);
    });
  });
}
