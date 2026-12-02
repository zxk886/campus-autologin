import 'package:campus_net/core/models/connection_status.dart';
import 'package:campus_net/data/services/mock_connection_service.dart';
import 'package:campus_net/design/colors.dart';
import 'package:campus_net/presentation/controllers/network_ui_state.dart';
import 'package:flutter_test/flutter_test.dart';

/// 状态解析器矩阵：业务 4 态 + UI 上下文 → 唯一 UI 表达。
void main() {
  group('NetworkUiStateResolver 状态矩阵', () {
    test('Disconnected（无检测上下文）', () {
      final copy = NetworkUiStateResolver.resolve(ConnectionStatus.disconnected);
      expect(copy.state, NetworkUiState.disconnected);
      expect(copy.subtitle, 'No campus network');
      expect(copy.actionLabel, 'Connect');
      expect(copy.busy, isFalse);
      expect(copy.color, AppColors.textSecondaryDark);
      expect(copy.trayLabel, '未连接');
    });

    test('Detecting：由 isDetecting 推导，业务枚举仍是 disconnected', () {
      final copy = NetworkUiStateResolver.resolve(
        ConnectionStatus.disconnected,
        isDetecting: true,
      );
      expect(copy.state, NetworkUiState.detecting);
      expect(copy.subtitle, 'Detecting campus network…');
      expect(copy.actionLabel, 'Checking…');
      expect(copy.busy, isTrue);
      expect(copy.trayLabel, '正在检测网络…');
    });

    test('Connecting', () {
      final copy = NetworkUiStateResolver.resolve(ConnectionStatus.connecting);
      expect(copy.state, NetworkUiState.connecting);
      expect(copy.subtitle, 'Authenticating…');
      expect(copy.actionLabel, 'Connecting…');
      expect(copy.busy, isTrue);
      expect(copy.trayLabel, '连接中…');
    });

    test('Connected：默认网络名与自定义网络名', () {
      final fallback = NetworkUiStateResolver.resolve(ConnectionStatus.connected);
      expect(fallback.subtitle, 'Campus WiFi');
      expect(fallback.actionLabel, 'Disconnect');
      expect(fallback.trayLabel, '已连接');

      final named = NetworkUiStateResolver.resolve(
        ConnectionStatus.connected,
        networkName: 'SXAU-WiFi',
      );
      expect(named.subtitle, 'SXAU-WiFi');
    });

    test('Error：使用真实失败原因，而不是写死的「账号或密码错误」', () {
      final copy = NetworkUiStateResolver.resolve(
        ConnectionStatus.error,
        errorMessage: '该账号已在其他设备在线，请先退出其他设备后重试',
      );
      expect(copy.state, NetworkUiState.error);
      expect(copy.subtitle, '该账号已在其他设备在线，请先退出其他设备后重试');
      expect(copy.actionLabel, 'Retry');
      expect(copy.color, AppColors.error);
      expect(copy.trayLabel, '连接失败');
    });

    test('Error：超长失败原因原样透传（由 UI 负责省略，不截断数据）', () {
      final copy = NetworkUiStateResolver.resolve(
        ConnectionStatus.error,
        errorMessage: MockConnectionService.longMessage,
      );
      expect(copy.subtitle, MockConnectionService.longMessage);
      expect(MockConnectionService.longMessage.length, greaterThan(100));
    });

    test('Error：未提供原因时回退到可读默认文案', () {
      final copy = NetworkUiStateResolver.resolve(ConnectionStatus.error);
      expect(copy.subtitle, 'Authentication failed');
    });
  });
}
