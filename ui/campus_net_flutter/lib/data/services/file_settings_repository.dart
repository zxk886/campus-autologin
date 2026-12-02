import 'dart:convert';
import 'dart:io';

import '../../core/models/app_settings.dart';
import '../../core/services/settings_repository.dart';

/// 用户设置的文件仓储实现。
///
/// 位置：`%APPDATA%\CampusLink\settings.json`
///
/// 行为契约（全部为「不崩溃」优先）：
/// - 目录缺失 → 自动创建；文件不存在 / 空文件 → 默认值；
/// - JSON 损坏 / 顶层类型错误 / 字段非法 → 默认值或字段级默认值；
/// - 未知字段忽略；缺失字段回落默认值；`settingsVersion` 支持未来升级；
/// - 写入使用「临时文件 + 改名」尽量原子，失败则回退直接写；
/// - 任何异常都被吞掉（`load`/`save` 都不抛出），保证 UI 不受影响。
///
/// **不保存**运行时状态，**不保存**密码（密码走 `CredentialStore`）。
class FileSettingsRepository implements SettingsRepository {
  static const String folderName = 'CampusLink';
  static const String fileName = 'settings.json';

  /// 可注入基础目录（单元测试用）；为空时使用 `%APPDATA%\CampusLink`。
  final Directory? baseDirectory;

  FileSettingsRepository({this.baseDirectory});

  /// 配置文件完整路径；`%APPDATA%` 不可用时返回 null。
  String? get settingsPath {
    final dir = baseDirectory ?? _appDataDirectory();
    if (dir == null) return null;
    return '${dir.path}${Platform.pathSeparator}$fileName';
  }

  Directory? _appDataDirectory() {
    final appData = Platform.environment['APPDATA'];
    if (appData == null || appData.isEmpty) return null;
    return Directory('$appData${Platform.pathSeparator}$folderName');
  }

  File? _file() {
    final path = settingsPath;
    return path == null ? null : File(path);
  }

  @override
  Future<AppSettings> load() async {
    try {
      final file = _file();
      if (file == null) return AppSettings.defaults();
      if (!await file.exists()) return AppSettings.defaults();

      final raw = await file.readAsString();
      if (raw.trim().isEmpty) return AppSettings.defaults();

      final decoded = jsonDecode(raw);
      if (decoded is! Map<String, dynamic>) return AppSettings.defaults();
      return AppSettings.fromJson(decoded);
    } catch (_) {
      // JSON 损坏 / 编码异常 / 权限问题：一律回落默认值
      return AppSettings.defaults();
    }
  }

  /// 异步写入 = 同步原子写（见 [saveSync]）。
  ///
  /// 【生命周期收尾】写入本身是**同步**的，因此本方法调用期间不存在
  /// 「写入中」窗口：退出时同步 flush 不可能与异步写产生竞态，
  /// 也不会出现「旧的异步写晚于新的 flush 落盘」。
  @override
  Future<void> save(AppSettings settings) async => saveSync(settings);

  /// 同步原子写（退出兜底）。**绝不抛出。**
  @override
  void saveSync(AppSettings settings) {
    try {
      final file = _file();
      if (file == null) return;

      final dir = file.parent;
      if (!dir.existsSync()) {
        dir.createSync(recursive: true);
      }

      final json = const JsonEncoder.withIndent('  ').convert(settings.toJson());
      final tmp = File('${file.path}.tmp');

      tmp.writeAsStringSync(json, flush: true);
      try {
        tmp.renameSync(file.path); // 同分区原子替换
      } catch (_) {
        // 平台差异（目标已存在等）：回退为直接覆盖写
        file.writeAsStringSync(json, flush: true);
        try {
          if (tmp.existsSync()) tmp.deleteSync();
        } catch (_) {
          // 清理临时文件失败可忽略
        }
      }
    } catch (_) {
      // 写入失败不能导致程序退出，也不能影响内存状态
    }
  }
}
