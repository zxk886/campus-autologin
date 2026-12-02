/// 网络检测服务抽象接口（后期接入真实网络探测）。
abstract class NetworkService {
  /// 网络延迟（毫秒）。
  Future<int> pingLatency();

  /// 公网 IP。
  Future<String> getPublicIp();

  /// 当前内网 IP。
  Future<String> getLocalIp();
}
