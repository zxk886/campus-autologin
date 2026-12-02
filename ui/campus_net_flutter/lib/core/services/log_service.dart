import '../models/log_entry.dart';

/// 日志服务抽象接口（后期接入文件/数据库持久化）。
abstract class LogService {
  void add(LogEntry entry);
  List<LogEntry> get entries;
  void clear();
  void remove(LogEntry entry);
}
