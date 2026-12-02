import 'dart:async';
import 'dart:io';

/// 单实例保护。
///
/// 原理：主实例在本地回环端口上监听；后续实例连接该端口并发送 `PING`，
/// 收到 `CAMPUS_LINK` 握手应答后即视为「已有实例在运行」→ 通知主实例
/// 显示窗口，然后自身退出。纯 Dart 实现，不引入新依赖。
///
/// 背景：应用「关闭 = 隐藏到托盘」常驻后台，若无单实例保护，
/// 每次启动都会新增一个常驻进程。
class SingleInstance {
  const SingleInstance._();

  /// 监听端口（固定值，仅本机回环）
  static const int _port = 47625;

  /// 握手应答
  static const String _handshake = 'CAMPUS_LINK';

  static ServerSocket? _server;

  /// 尝试成为主实例。
  ///
  /// 返回 `true` 表示当前进程是唯一实例（继续启动）；
  /// 返回 `false` 表示已有实例在运行（调用方应直接退出）。
  ///
  /// [onSecondInstance] 在收到新实例的请求时触发（通常用于唤起已有窗口）。
  static Future<bool> acquire({
    required Future<void> Function() onSecondInstance,
  }) async {
    // 1) 先探测是否已有实例
    if (await _notifyExisting()) {
      return false;
    }

    // 2) 成为主实例并监听后续启动请求
    try {
      _server = await ServerSocket.bind(InternetAddress.loopbackIPv4, _port);
    } on SocketException {
      // 端口被占用（极少数情况）：退化为「无保护」，不阻塞启动
      return true;
    }

    _server!.listen((Socket socket) async {
      socket.listen(
        (data) async {
          if (String.fromCharCodes(data).contains('PING')) {
            socket.write(_handshake);
            await onSecondInstance();
          }
        },
        onError: (_) {},
        cancelOnError: true,
      );
      // 握手完成后关闭连接
      Future<void>.delayed(const Duration(milliseconds: 300), () {
        try {
          socket.destroy();
        } catch (_) {}
      });
    });

    return true;
  }

  /// 通知已有实例显示窗口；成功握手返回 true。
  static Future<bool> _notifyExisting() async {
    try {
      final socket = await Socket.connect(
        InternetAddress.loopbackIPv4,
        _port,
        timeout: const Duration(milliseconds: 600),
      );

      final completer = Completer<bool>();
      late final StreamSubscription<List<int>> sub;

      sub = socket.listen(
        (data) {
          if (String.fromCharCodes(data).contains(_handshake) &&
              !completer.isCompleted) {
            completer.complete(true);
          }
        },
        onError: (Object _) {
          if (!completer.isCompleted) completer.complete(false);
        },
        onDone: () {
          if (!completer.isCompleted) completer.complete(false);
        },
        cancelOnError: true,
      );

      socket.write('PING');
      await socket.flush();

      final ok = await completer.future
          .timeout(const Duration(milliseconds: 700), onTimeout: () => false);
      await sub.cancel();
      socket.destroy();
      return ok;
    } catch (_) {
      return false;
    }
  }
}
