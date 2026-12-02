import 'connection_config.dart';

/// 背景设置的**可持久化投影**。
///
/// 只保存「图片路径 + 必要元数据」，**绝不保存图片二进制**；
/// 对应展示层 `BackgroundConfig`（presentation 层不允许被 core 依赖）。
class BackgroundSettings {
  final String? imagePath;

  /// true = 打包资源，false = 本地文件路径
  final bool isAsset;

  /// 焦点（-1..1）
  final double alignmentX;
  final double alignmentY;

  /// 缩放（1.0–1.6）
  final double scale;

  /// 额外遮罩（0–0.15）
  final double overlayOpacity;

  final bool enabled;

  /// 智能焦点
  final bool autoFocus;

  const BackgroundSettings({
    required this.imagePath,
    required this.isAsset,
    required this.alignmentX,
    required this.alignmentY,
    required this.scale,
    required this.overlayOpacity,
    required this.enabled,
    required this.autoFocus,
  });

  /// 默认：内置背景图（与 `BackgroundConfig.defaults()` 一致）。
  static const BackgroundSettings defaults = BackgroundSettings(
    imagePath: 'assets/images/background/background.jpg',
    isAsset: true,
    alignmentX: 0,
    alignmentY: 0,
    scale: 1.0,
    overlayOpacity: 0.10,
    enabled: true,
    autoFocus: true,
  );

  Map<String, dynamic> toJson() => {
        'imagePath': imagePath,
        'isAsset': isAsset,
        'alignmentX': alignmentX,
        'alignmentY': alignmentY,
        'scale': scale,
        'overlayOpacity': overlayOpacity,
        'enabled': enabled,
        'autoFocus': autoFocus,
      };

  /// 容错解析：字段缺失 / 类型错误 → 用默认值；未知字段忽略。
  factory BackgroundSettings.fromJson(Map<String, dynamic> json) {
    const d = BackgroundSettings.defaults;
    final rawPath = json['imagePath'];
    return BackgroundSettings(
      imagePath: rawPath is String ? rawPath : d.imagePath,
      isAsset: _bool(json['isAsset'], d.isAsset),
      alignmentX: _range(json['alignmentX'], d.alignmentX, -1, 1),
      alignmentY: _range(json['alignmentY'], d.alignmentY, -1, 1),
      scale: _range(json['scale'], d.scale, 1.0, 1.6),
      overlayOpacity: _range(json['overlayOpacity'], d.overlayOpacity, 0.0, 0.15),
      enabled: _bool(json['enabled'], d.enabled),
      autoFocus: _bool(json['autoFocus'], d.autoFocus),
    );
  }
}

/// 应用设置（**只包含真正的用户配置**）。
///
/// 明确排除：
/// - 运行时状态（连接状态 / IP / 延迟 / 最近连接 / 事件历史 / 侧栏开合 / 检测上下文）；
/// - **密码等机密**（走 `CredentialStore`，绝不进入 settings.json）；
/// - 日志内容（`saveLogs` 只是开关）。
///
/// 版本机制：[settingsVersion] 用于未来升级；解析时**忽略未知字段**，
/// 因此新版本写入的字段在旧版本里会被安全丢弃，反之缺失字段回落默认值。
class AppSettings {
  /// 当前 schema 版本
  static const int currentVersion = 1;

  final int settingsVersion;

  /// 关闭窗口行为：true = 最小化到托盘（默认），false = 直接退出
  final bool closeToTray;

  /// 昵称（仅「设置 → 外观」展示）
  final String nickname;

  /// Text Enhancement（0–1）
  final double textContrast;

  /// 登录账号（**非机密**）/ 学校 / 自动登录开关
  final String account;
  final String school;
  final bool autoLogin;

  /// 连接相关设置
  final ConnectionConfig connection;

  /// 背景（路径 + 元数据）
  final BackgroundSettings background;

  const AppSettings({
    this.settingsVersion = currentVersion,
    required this.closeToTray,
    required this.nickname,
    required this.textContrast,
    required this.account,
    required this.school,
    required this.autoLogin,
    required this.connection,
    required this.background,
  });

  /// 默认值（= 当前应用「首次运行」的表现）。
  ///
  /// 注：`textContrast` 与 `AppTypography.enhancementDefault`（0.22）保持一致；
  /// core 不依赖 design/，故此处为常量并在此说明。
  factory AppSettings.defaults() => const AppSettings(
        closeToTray: true,
        nickname: '',
        textContrast: 0.22,
        account: '',
        school: '',
        autoLogin: false,
        connection: ConnectionConfig(),
        background: BackgroundSettings.defaults,
      );

  AppSettings copyWith({
    bool? closeToTray,
    String? nickname,
    double? textContrast,
    String? account,
    String? school,
    bool? autoLogin,
    ConnectionConfig? connection,
    BackgroundSettings? background,
  }) =>
      AppSettings(
        settingsVersion: settingsVersion,
        closeToTray: closeToTray ?? this.closeToTray,
        nickname: nickname ?? this.nickname,
        textContrast: textContrast ?? this.textContrast,
        account: account ?? this.account,
        school: school ?? this.school,
        autoLogin: autoLogin ?? this.autoLogin,
        connection: connection ?? this.connection,
        background: background ?? this.background,
      );

  Map<String, dynamic> toJson() => {
        'settingsVersion': currentVersion,
        'closeToTray': closeToTray,
        'nickname': nickname,
        'textContrast': textContrast,
        'account': account,
        'school': school,
        'autoLogin': autoLogin,
        'connection': connection.toJson(),
        'background': background.toJson(),
      };

  /// 容错解析。
  ///
  /// - 整体解析失败（非 Map / 结构异常）→ [defaults]
  /// - 单字段缺失或类型错误 → 该字段默认值
  /// - 未知字段 → 忽略
  /// - 版本号 ≥ 1（未来版本）仍读取已知字段，保证前向兼容
  factory AppSettings.fromJson(Map<String, dynamic> json) {
    try {
      final d = AppSettings.defaults();
      final rawConnection = json['connection'];
      final rawBackground = json['background'];
      return AppSettings(
        settingsVersion: _int(json['settingsVersion'], d.settingsVersion),
        closeToTray: _bool(json['closeToTray'], d.closeToTray),
        nickname: _string(json['nickname'], d.nickname),
        textContrast: _range(json['textContrast'], d.textContrast, 0.0, 1.0),
        account: _string(json['account'], d.account),
        school: _string(json['school'], d.school),
        autoLogin: _bool(json['autoLogin'], d.autoLogin),
        connection: rawConnection is Map<String, dynamic>
            ? ConnectionConfig.fromJson(rawConnection)
            : d.connection,
        background: rawBackground is Map<String, dynamic>
            ? BackgroundSettings.fromJson(rawBackground)
            : d.background,
      );
    } catch (_) {
      return AppSettings.defaults();
    }
  }
}

/* ---------------- 容错读取辅助（字段级降级） ---------------- */

bool _bool(Object? v, bool fallback) => v is bool ? v : fallback;

int _int(Object? v, int fallback) => v is num ? v.toInt() : fallback;

String _string(Object? v, String fallback) => v is String ? v : fallback;

/// 数值读取 + 范围收敛（防止损坏文件把非法值带进 UI）。
double _range(Object? v, double fallback, double min, double max) =>
    v is num ? v.toDouble().clamp(min, max) : fallback;
