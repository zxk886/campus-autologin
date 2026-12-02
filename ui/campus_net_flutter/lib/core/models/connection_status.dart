/// 连接状态枚举，对应底部状态机。
enum ConnectionStatus {
  disconnected,
  connecting,
  connected,
  error;

  bool get isConnected => this == ConnectionStatus.connected;
  bool get isBusy => this == ConnectionStatus.connecting;
}
