/// 连接模式。
enum ConnectionMode { auto, manual }

/// 应用设置（持久化预留）。
class ConnectionConfig {
  final bool autoStart;
  final bool autoConnect;
  final bool retryOnFail;
  final int checkIntervalSec;
  final bool saveLogs;
  final ConnectionMode mode;

  const ConnectionConfig({
    this.autoStart = false,
    this.autoConnect = false,
    this.retryOnFail = true,
    this.checkIntervalSec = 10,
    this.saveLogs = true,
    this.mode = ConnectionMode.auto,
  });

  ConnectionConfig copyWith({
    bool? autoStart,
    bool? autoConnect,
    bool? retryOnFail,
    int? checkIntervalSec,
    bool? saveLogs,
    ConnectionMode? mode,
  }) =>
      ConnectionConfig(
        autoStart: autoStart ?? this.autoStart,
        autoConnect: autoConnect ?? this.autoConnect,
        retryOnFail: retryOnFail ?? this.retryOnFail,
        checkIntervalSec: checkIntervalSec ?? this.checkIntervalSec,
        saveLogs: saveLogs ?? this.saveLogs,
        mode: mode ?? this.mode,
      );

  /* ---------------- 持久化（v2.6.3 起） ---------------- */

  Map<String, dynamic> toJson() => {
        'autoStart': autoStart,
        'autoConnect': autoConnect,
        'retryOnFail': retryOnFail,
        'checkIntervalSec': checkIntervalSec,
        'saveLogs': saveLogs,
        'mode': mode.name,
      };

  /// 容错解析：缺失 / 类型错误 → 默认值；未知字段忽略。
  factory ConnectionConfig.fromJson(Map<String, dynamic> json) {
    const d = ConnectionConfig();
    final modeName = json['mode'];
    return ConnectionConfig(
      autoStart: _bool(json['autoStart'], d.autoStart),
      autoConnect: _bool(json['autoConnect'], d.autoConnect),
      retryOnFail: _bool(json['retryOnFail'], d.retryOnFail),
      checkIntervalSec: _int(json['checkIntervalSec'], d.checkIntervalSec),
      saveLogs: _bool(json['saveLogs'], d.saveLogs),
      mode: modeName is String
          ? ConnectionMode.values.firstWhere(
              (m) => m.name == modeName,
              orElse: () => d.mode,
            )
          : d.mode,
    );
  }

  static bool _bool(Object? v, bool fallback) => v is bool ? v : fallback;

  static int _int(Object? v, int fallback) => v is num ? v.toInt() : fallback;
}
