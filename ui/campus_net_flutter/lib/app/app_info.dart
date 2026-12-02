/// 应用标识与版本（**单一来源**）。
///
/// 【v2.6.3】此前 `about_group.dart` 中把产品名 / 版本号 / 版权写在了 3 处
/// （列表项、关于对话框、法务行），改版本时容易漏改。统一收敛到这里。
///
/// 注意：这里的是**产品版本**（`pubspec.yaml` 为 1.0.1+1）；
/// UI 设计基线版本见 `docs/UI设计报告.md`，两者含义不同。
class AppInfo {
  const AppInfo._();

  static const String name = 'Campus Link';
  static const String tagline = '校园网智能连接助手';
  static const String version = '1.0.1';
  static const String legalese = '© 2026 Campus Link';
  static const String platform = 'Windows 桌面版';
}
