import 'dart:io';

/// 背景图片生命周期管理（v2.6.1 规格第六节）。
///
/// 用户选定背景后，把图片**复制**到应用自己的目录：
/// ```
/// %AppData%\CampusLink\backgrounds\
/// ```
/// 程序内部只使用副本，从而避免：
/// - 用户删除原图 / 移动原图
/// - U 盘拔出导致背景失效
///
/// 复制失败时静默返回 null，调用方回退默认背景（不打断用户）。
class BackgroundStore {
  const BackgroundStore._();

  /// 应用背景目录名
  static const String folderName = 'CampusLink';

  static Future<Directory?> _ensureDir() async {
    try {
      final appData = Platform.environment['APPDATA'];
      if (appData == null || appData.isEmpty) return null;

      final dir = Directory('$appData\\$folderName\\backgrounds');
      if (!await dir.exists()) {
        await dir.create(recursive: true);
      }
      return dir;
    } catch (_) {
      return null;
    }
  }

  /// 收纳一张背景图，返回**副本路径**；失败返回 null（静默回退默认背景）。
  static Future<String?> adopt(String sourcePath) async {
    try {
      final source = File(sourcePath);
      if (!await source.exists()) return null;

      final dir = await _ensureDir();
      if (dir == null) return null;

      final ext = _extension(sourcePath);
      final stamp = DateTime.now().millisecondsSinceEpoch;
      final dest = File('${dir.path}\\background_$stamp$ext');

      await source.copy(dest.path);
      return dest.path;
    } catch (_) {
      return null;
    }
  }

  /// 组件内展示用的简短目录路径。
  static String get displayFolder =>
      '${Platform.environment['APPDATA'] ?? ''}\\$folderName\\backgrounds';

  static String _extension(String path) {
    final dot = path.lastIndexOf('.');
    if (dot < 0 || dot == path.length - 1) return '.png';
    final ext = path.substring(dot).toLowerCase();
    // 仅接受常见图片后缀，避免写入异常内容
    const allowed = {'.png', '.jpg', '.jpeg', '.webp', '.bmp'};
    return allowed.contains(ext) ? ext : '.png';
  }
}
