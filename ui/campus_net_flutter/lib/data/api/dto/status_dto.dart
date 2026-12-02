/// `GET /api/status` 的 DTO —— **逐字段对齐真实样本**
/// （`evidence/api-contract-2026-10-05/status-shallow.json` / `status-deep.json`）。
///
/// 与曾经那份"契约文档"的关键差异（已由真实 JSON 证实，见 `drift-audit.md`）：
/// - `network` 是 **11 个字段**（文档旧版只声明 8 个）：多了 `wifi` / `detail` /
///   `gateway`；
/// - `network.online` 是**三态** `true / false / null`（浅探测 = null）；
/// - `service` 16 个字段、`watch` 6 个、`portal` 4 个、`health` 2 个、`meta` 3 个。
library;

import '../json_reader.dart';

/// `network` 段。
class NetworkDto {
  const NetworkDto({
    required this.wifi,
    required this.wifiText,
    required this.ssid,
    required this.ip,
    required this.dns,
    required this.https,
    required this.online,
    required this.verdict,
    required this.detail,
    required this.gateway,
    required this.gatewayText,
  });

  /// 内部码（`connected` / `""`）。
  final String wifi;

  /// 可显示文案（`已连接` / `未检测`）。
  final String wifiText;

  /// SSID；浅探测下后端给的是占位串 `未检测`。
  final String ssid;

  /// 本机 IP（浅/深探测都真取）。
  final String ip;

  /// 三态文案：`通` / `不通` / `未测`。
  final String dns;

  /// 同上。
  final String https;

  /// ⚠ 三态：`true` 在线 / `false` 不通 / `null` **未测**（浅探测）。
  final bool? online;

  /// `online` / `auth-maybe-lost` / `wifi-down` / `no-ip` / `""`（浅探测）。
  final String verdict;

  /// 一句说明，如 `公网可达`。
  final String detail;

  /// 网关（浅/深都真取）。
  final String gateway;
  final String gatewayText;

  factory NetworkDto.fromJson(Map<String, dynamic> json) {
    const p = 'network';
    return NetworkDto(
      wifi: readString(json, 'wifi', p),
      wifiText: readString(json, 'wifi_text', p),
      ssid: readString(json, 'ssid', p),
      ip: readString(json, 'ip', p),
      dns: readString(json, 'dns', p),
      https: readString(json, 'https', p),
      online: readBoolOrNull(json, 'online', p),
      verdict: readString(json, 'verdict', p),
      detail: readString(json, 'detail', p),
      gateway: readString(json, 'gateway', p),
      gatewayText: readString(json, 'gateway_text', p),
    );
  }
}

/// `portal` 段（4 字段）。
class PortalDto {
  const PortalDto({
    required this.portal,
    required this.portalText,
    required this.portalBase,
    required this.portalHasParams,
  });

  /// `unknown` / `online` / …
  final String portal;

  /// 可显示文案（浅探测为 `未检测（浅探测没发门户请求）`）。
  final String portalText;
  final String portalBase;
  final bool portalHasParams;

  factory PortalDto.fromJson(Map<String, dynamic> json) {
    const p = 'portal';
    return PortalDto(
      portal: readString(json, 'portal', p),
      portalText: readString(json, 'portal_text', p),
      portalBase: readString(json, 'portal_base', p),
      portalHasParams: readBool(json, 'portal_has_params', p),
    );
  }
}

/// `service` 段（16 字段）。
class ServiceDto {
  const ServiceDto({
    required this.dbOk,
    required this.dbText,
    required this.dbPath,
    required this.dbEvents,
    required this.autostartMode,
    required this.autostartOk,
    required this.autostartText,
    required this.lastLogin,
    required this.lastLoginAt,
    required this.loginCount,
    required this.lastResult,
    required this.lastResultText,
    required this.lastError,
    required this.ocrOk,
    required this.ocrText,
    required this.ocrDetail,
  });

  final bool dbOk;
  final String dbText;

  /// 本机路径（运行时值，禁止当成契约或硬编码）。
  final String dbPath;
  final int dbEvents;

  /// `service` / `task` / `both` / `none`。
  final String autostartMode;
  final bool autostartOk;
  final String autostartText;
  final String lastLogin;

  /// `YYYY-MM-DD HH:MM:SS`，可能为空串。
  final String lastLoginAt;
  final int loginCount;

  /// 六个结果词之一：`online` / `login-ok` / `unconfirmed` /
  /// `takeover-need` / `failed` / `skipped`（未知值原样透传，不造词）。
  final String lastResult;
  final String lastResultText;
  final String lastError;
  final bool ocrOk;
  final String ocrText;
  final String ocrDetail;

  factory ServiceDto.fromJson(Map<String, dynamic> json) {
    const p = 'service';
    return ServiceDto(
      dbOk: readBool(json, 'db_ok', p),
      dbText: readString(json, 'db_text', p),
      dbPath: readString(json, 'db_path', p),
      dbEvents: readInt(json, 'db_events', p),
      autostartMode: readString(json, 'autostart_mode', p),
      autostartOk: readBool(json, 'autostart_ok', p),
      autostartText: readString(json, 'autostart_text', p),
      lastLogin: readString(json, 'last_login', p),
      lastLoginAt: readString(json, 'last_login_at', p, allowNull: true),
      loginCount: readInt(json, 'login_count', p),
      lastResult: readString(json, 'last_result', p),
      lastResultText: readString(json, 'last_result_text', p),
      lastError: readString(json, 'last_error', p, allowNull: true),
      ocrOk: readBool(json, 'ocr_ok', p),
      ocrText: readString(json, 'ocr_text', p),
      ocrDetail: readString(json, 'ocr_detail', p),
    );
  }
}

/// `watch` 段（6 字段）。
class WatchDto {
  const WatchDto({
    required this.running,
    required this.text,
    required this.pid,
    required this.phase,
    required this.lastTick,
    required this.stale,
  });

  /// ⚠ **判"守望是否在跑"只看这个布尔**：浅探测下 `text` 可能自相矛盾
  /// （`running=true` 却写"未运行（PID 存活但未核对命令行）"）。
  final bool running;

  /// 展示提示（不可作判据）。
  final String text;

  /// 0 = 没有有效的 pid 文件。
  final int pid;
  final String phase;

  /// Unix 秒（运行时值）。
  final int lastTick;
  final bool stale;

  factory WatchDto.fromJson(Map<String, dynamic> json) {
    const p = 'watch';
    return WatchDto(
      running: readBool(json, 'watch_running', p),
      text: readString(json, 'watch_text', p),
      pid: readInt(json, 'watch_pid', p),
      phase: readString(json, 'watch_phase', p, allowNull: true),
      lastTick: readInt(json, 'watch_last_tick', p),
      stale: readBool(json, 'watch_stale', p),
    );
  }
}

/// `health` 段。
class HealthDto {
  const HealthDto({required this.ok, required this.badItems});

  final bool ok;

  /// 空数组 = 健康；非空可直接逐条显示。
  final List<String> badItems;

  factory HealthDto.fromJson(Map<String, dynamic> json) => HealthDto(
        ok: readBool(json, 'ok', 'health'),
        badItems: readStringList(json, 'bad_items', 'health'),
      );
}

/// `meta` 段。
class MetaDto {
  const MetaDto({
    required this.deep,
    required this.generatedAt,
    required this.sourceIp,
  });

  /// 这份快照是深探测还是浅探测（UI 用它标注数据来源）。
  final bool deep;

  /// `YYYY-MM-DD HH:MM:SS`（运行时值）。
  final String generatedAt;

  /// 源地址绑定值，可能为空串。
  final String sourceIp;

  factory MetaDto.fromJson(Map<String, dynamic> json) => MetaDto(
        deep: readBool(json, 'deep', 'meta'),
        generatedAt: readString(json, 'generated_at', 'meta'),
        sourceIp: readString(json, 'source_ip', 'meta', allowNull: true),
      );
}

/// `GET /api/status` 的完整响应。
class StatusDto {
  const StatusDto({
    required this.ok,
    required this.network,
    required this.portal,
    required this.service,
    required this.watch,
    required this.health,
    required this.meta,
  });

  final bool ok;
  final NetworkDto network;
  final PortalDto portal;
  final ServiceDto service;
  final WatchDto watch;
  final HealthDto health;
  final MetaDto meta;

  factory StatusDto.fromJson(Map<String, dynamic> json) => StatusDto(
        ok: readBool(json, 'ok', r'$'),
        network: NetworkDto.fromJson(readMap(json['network'], 'network')),
        portal: PortalDto.fromJson(readMap(json['portal'], 'portal')),
        service: ServiceDto.fromJson(readMap(json['service'], 'service')),
        watch: WatchDto.fromJson(readMap(json['watch'], 'watch')),
        health: HealthDto.fromJson(readMap(json['health'], 'health')),
        meta: MetaDto.fromJson(readMap(json['meta'], 'meta')),
      );
}
