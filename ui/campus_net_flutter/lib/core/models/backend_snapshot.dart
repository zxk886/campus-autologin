/// 后端状态快照（**UI 视角的一层适配**）。
///
/// 为什么不在 `presentation` 里直接吃 DTO：
/// 页面只应该知道"网络 / 门户 / 守望 / 服务"这些**业务概念**，
/// 而 `GET /api/status` 的字段名与嵌套层级是后端的实现细节。
/// 映射（DTO → 本快照）发生在 `data/services/real_*` 里，
/// `core` 与 `presentation` 只依赖这里的稳定形状。
///
/// ⚠ 本文件属于 **Phase 1 新增**：既有接口（`NetworkService` 等）一字未改。
library;

/// 后端状态快照。
class BackendSnapshot {
  const BackendSnapshot({
    required this.deep,
    required this.ssid,
    required this.ip,
    required this.wifiText,
    required this.online,
    required this.verdict,
    required this.detail,
    required this.gateway,
    required this.dns,
    required this.https,
    required this.portal,
    required this.portalText,
    required this.lastResult,
    required this.lastResultText,
    required this.lastLoginAt,
    required this.loginCount,
    required this.lastError,
    required this.watchRunning,
    required this.watchPhase,
    required this.watchStale,
    required this.dbOk,
    required this.dbText,
    required this.autostartOk,
    required this.autostartText,
    required this.autostartMode,
    required this.ocrOk,
    required this.ocrText,
    required this.healthy,
    required this.badItems,
    required this.generatedAt,
    required this.latency,
    required this.latencyMeasured,
  });

  /// 深探测还是浅探测（浅探测下 ssid/dns/https 是占位串、[online] 为 null）。
  final bool deep;

  final String ssid;
  final String ip;
  final String wifiText;

  /// 三态：`true` 公网可达 / `false` 不通 / `null` **未测**（浅探测）。
  ///
  /// ⚠ 它表示"公网可达性"，**不等于**"已完成校园网认证"；
  /// "是否认证"要看 [lastResult] / [portal]。
  final bool? online;

  final String verdict;
  final String detail;
  final String gateway;
  final String dns;
  final String https;

  /// `unknown` / `online` / …
  final String portal;
  final String portalText;

  /// 六个结果词之一：`online` / `login-ok` / `unconfirmed` /
  /// `takeover-need` / `failed` / `skipped`（未知值原样透传，不造词）。
  final String lastResult;
  final String lastResultText;

  /// 后端记录的上次登录时间（来自 state.json；解析不出为 null）。
  final DateTime? lastLoginAt;
  final int loginCount;
  final String lastError;

  final bool watchRunning;
  final String watchPhase;
  final bool watchStale;

  final bool dbOk;
  final String dbText;
  final bool autostartOk;
  final String autostartText;

  /// 后端自启方式：`service` / `task` / `both` / `none`
  /// （**后端管理**，UI 不控制它，只显示）。
  final String autostartMode;
  final bool ocrOk;
  final String ocrText;

  final bool healthy;
  final List<String> badItems;

  /// 这份快照的生成时间（`meta.generated_at`）。
  final DateTime? generatedAt;

  /// **客户端实测**的往返耗时（HTTP round-trip），不是后端上报值。
  final Duration? latency;

  /// 是否为真测量值（false = 没测到，界面应显示占位而不是 0）。
  final bool latencyMeasured;

  /// 这份快照是否表明"校园网会话可用"（公网可达）。
  bool get reachable => online == true;

  /// 可达性是否已知（浅探测下 unknown）。
  bool get onlineKnown => online != null;

  /// 结果词是否表示"脚本救回来的一次认证"。
  bool get hasLoginOk => lastResult == 'login-ok';
}
