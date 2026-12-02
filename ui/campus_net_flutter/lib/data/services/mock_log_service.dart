import '../../core/models/log_entry.dart';
import '../../core/services/log_service.dart';

/// 日志服务的内存实现（后期可替换为文件/数据库）。
class MockLogService implements LogService {
  final List<LogEntry> _entries = [];

  @override
  void add(LogEntry entry) => _entries.add(entry);

  @override
  List<LogEntry> get entries => List.unmodifiable(_entries);

  @override
  void clear() => _entries.clear();

  @override
  void remove(LogEntry entry) => _entries.remove(entry);
}
