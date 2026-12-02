/// 可选学校 / 认证域。
class School {
  final String name;
  final String server;

  const School(this.name, this.server);

  static const List<School> defaults = [
    School('自动选择', 'auth.campus.edu'),
    School('校园无线网络', 'wlan.campus.edu'),
    School('有线网络 (802.1X)', 'lan.campus.edu'),
    School('翼讯客户端', 'yixun.campus.edu'),
    School('锐捷认证', 'ruijie.campus.edu'),
  ];
}
