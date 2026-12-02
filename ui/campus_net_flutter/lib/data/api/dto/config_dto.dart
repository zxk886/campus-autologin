/// `GET /api/config` 的 DTO —— 对齐真实样本
/// （`evidence/api-contract-2026-10-05/config.json`）。
///
/// 关键点：
/// - `items` 恰好 5 项、顺序固定（portal.url → watch.interval → log.level →
///   database.path → service.enabled）；
/// - `item.value` 是**多态**（str / int / bool）→ 解析成 `Object?`，
///   **绝不**强转成 String；
/// - `credentials` 只有布尔与一句说明 —— 凭据值永远不会出现在这里
///   （后端的设计承诺，UI 也不该假设能拿到）。
library;

import '../json_reader.dart';

/// 五项配置里的一项。
class ConfigItemDto {
  const ConfigItemDto({
    required this.key,
    required this.value,
    required this.source,
    required this.sourceText,
    required this.flag,
    required this.env,
    required this.defaultFrom,
    required this.doc,
  });

  /// 如 `watch.interval`。
  final String key;

  /// 多态：`String` / `int` / `bool`（按 key 自行解释）。
  final Object? value;

  /// 封闭词表：`cli` / `env` / `config` / `default`。
  final String source;

  /// 中文来源文案（`命令行` / `环境变量` / `config.json` / `默认值`）。
  final String sourceText;

  /// 命令行覆盖方式（`--interval`）。
  final String flag;

  /// 环境变量名（`CAMPUS_WATCH_INTERVAL`）。
  final String env;

  /// 默认值出处（`constants.WATCH_INTERVAL`）。
  final String defaultFrom;

  /// 一句中文说明。
  final String doc;

  /// 供界面直接显示的字符串形态（多态值的安全展开，**不**改变字段类型语义）。
  String get displayValue {
    final v = value;
    if (v == null) return '';
    if (v is String) return v;
    return v.toString();
  }

  factory ConfigItemDto.fromJson(Map<String, dynamic> json) {
    const p = 'config.items[]';
    return ConfigItemDto(
      key: readString(json, 'key', p),
      value: readDynamic(json, 'value'),
      source: readString(json, 'source', p),
      sourceText: readString(json, 'source_text', p),
      flag: readString(json, 'flag', p, allowNull: true),
      env: readString(json, 'env', p, allowNull: true),
      defaultFrom: readString(json, 'default_from', p, allowNull: true),
      doc: readString(json, 'doc', p, allowNull: true),
    );
  }
}

/// 凭据状态（**只有"有没有"，没有"是什么"**）。
class CredentialsStatusDto {
  const CredentialsStatusDto({
    required this.configured,
    required this.hasUsername,
    required this.hasPassword,
    required this.dpapiOk,
    required this.sourceIp,
    required this.detail,
  });

  final bool configured;
  final bool hasUsername;
  final bool hasPassword;
  final bool dpapiOk;
  final String sourceIp;

  /// 可直接显示（`已配置` / `未配置（运行 --set-password 录入）`）。
  final String detail;

  factory CredentialsStatusDto.fromJson(Map<String, dynamic> json) {
    const p = 'config.credentials';
    return CredentialsStatusDto(
      configured: readBool(json, 'configured', p),
      hasUsername: readBool(json, 'has_username', p),
      hasPassword: readBool(json, 'has_password', p),
      dpapiOk: readBool(json, 'dpapi_ok', p),
      sourceIp: readString(json, 'source_ip', p, allowNull: true),
      detail: readString(json, 'detail', p, allowNull: true),
    );
  }
}

/// `GET /api/config` 的完整响应。
class ConfigDto {
  const ConfigDto({
    required this.ok,
    required this.items,
    required this.credentials,
    required this.note,
  });

  final bool ok;
  final List<ConfigItemDto> items;
  final CredentialsStatusDto credentials;
  final String note;

  factory ConfigDto.fromJson(Map<String, dynamic> json) => ConfigDto(
        ok: readBool(json, 'ok', r'$'),
        items: readList(json['items'], 'items')
            .map((e) => ConfigItemDto.fromJson(readMap(e, 'config.items[]')))
            .toList(growable: false),
        credentials: CredentialsStatusDto.fromJson(
          readMap(json['credentials'], 'credentials'),
        ),
        note: readString(json, 'note', r'$', allowNull: true),
      );
}
