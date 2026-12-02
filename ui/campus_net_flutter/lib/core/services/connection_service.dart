import '../../core/models/credential.dart';

/// 连接结果。
class ConnectionResult {
  final bool success;
  final String? message;
  final String? ip;
  final String? publicIp;
  final String? account;

  const ConnectionResult({
    required this.success,
    this.message,
    this.ip,
    this.publicIp,
    this.account,
  });
}

/// 连接服务抽象接口（后期接入真实认证逻辑）。
abstract class ConnectionService {
  Future<ConnectionResult> connect(Credential credential);
  Future<void> disconnect();
}
