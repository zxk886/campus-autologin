/// 日志等级。
enum LogLevel { info, success, warning, error }

/// 一条运行日志。
class LogEntry {
  final DateTime time;
  final LogLevel level;
  final String message;

  LogEntry(this.time, this.level, this.message);

  String get formattedTime {
    String p(int n) => n.toString().padLeft(2, '0');
    return '${p(time.hour)}:${p(time.minute)}:${p(time.second)}';
  }
}
