/// 严格的 JSON 字段读取器。
///
/// 为什么不用 `json['x'] as String? ?? ''` 这类写法：
/// **契约漂移会被静默吞掉** —— 字段没了、改名了、类型变了，界面只是"少一格"或
/// "显示空"，没有任何地方报错。本工程的做法是：**结构问题一律抛
/// [ApiContractError]**，由上层决定是提示用户还是降级。
///
/// 同时它完全以 `evidence/api-contract-2026-10-05/` 的真实样本为准：
/// - 后端承诺**键一定在**，取不到时值为 `null`（唯一设计上的 null 是
///   `network.online` 在浅探测下的 `null`）；
/// - 因此除显式声明可空的字段外，一律按必填解析。
library;

import 'api_errors.dart';

/// 读取一个 JSON 对象；不是 Map 就抛契约错误。
Map<String, dynamic> readMap(Object? value, String path) {
  if (value is Map<String, dynamic>) return value;
  if (value is Map) return value.cast<String, dynamic>();
  throw ApiContractError('期望是 JSON 对象，实际是 ${_typeName(value)}', path: path);
}

/// 读取一个 JSON 数组。
List<dynamic> readList(Object? value, String path) {
  if (value is List) return value;
  throw ApiContractError('期望是 JSON 数组，实际是 ${_typeName(value)}', path: path);
}

/// 读取字符串。
///
/// [allowNull] 为 true 时，`null`/缺键 → 返回 `''`（后端用 `""` 表示"没有"，
/// 例如 `meta.source_ip`）；否则 `null` 视为契约错误。
String readString(Map<String, dynamic> json, String key, String path,
    {bool allowNull = false}) {
  final value = json[key];
  if (value == null) {
    if (allowNull) return '';
    throw ApiContractError('缺少字段 `$key`（值为 null）', path: '$path.$key');
  }
  if (value is String) return value;
  throw ApiContractError(
    '`$key` 期望是字符串，实际是 ${_typeName(value)}',
    path: '$path.$key',
  );
}

/// 读取布尔。
bool readBool(Map<String, dynamic> json, String key, String path,
    {bool allowNull = false}) {
  final value = json[key];
  if (value == null) {
    if (allowNull) return false;
    throw ApiContractError('缺少字段 `$key`（值为 null）', path: '$path.$key');
  }
  if (value is bool) return value;
  throw ApiContractError(
    '`$key` 期望是布尔，实际是 ${_typeName(value)}',
    path: '$path.$key',
  );
}

/// 读取三态布尔（`true` / `false` / `null`）。
///
/// 专供 `network.online`：浅探测下它就是 `null`，代表"没测"，
/// **不能**当成 `false`（那是"确实不通"）。
bool? readBoolOrNull(Map<String, dynamic> json, String key, String path) {
  final value = json[key];
  if (value == null) return null;
  if (value is bool) return value;
  throw ApiContractError(
    '`$key` 期望是布尔或 null，实际是 ${_typeName(value)}',
    path: '$path.$key',
  );
}

/// 读取整数（JSON 里可能是 int；Dart 在 web 上会给 double，这里一并容忍）。
int readInt(Map<String, dynamic> json, String key, String path) {
  final value = json[key];
  if (value is int) return value;
  if (value is num) return value.toInt();
  throw ApiContractError(
    '`$key` 期望是整数，实际是 ${_typeName(value)}',
    path: '$path.$key',
  );
}

/// 读取字符串数组（如 `health.bad_items`）。
List<String> readStringList(Map<String, dynamic> json, String key, String path) {
  final raw = readList(json[key], '$path.$key');
  return raw.map((e) {
    if (e is String) return e;
    throw ApiContractError(
      '`$key` 的元素期望是字符串，实际是 ${_typeName(e)}',
      path: '$path.$key',
    );
  }).toList(growable: false);
}

/// 读取"任意类型"的值（`config.items[].value` 是多态的：str / int / bool）。
Object? readDynamic(Map<String, dynamic> json, String key) => json[key];

String _typeName(Object? value) {
  if (value == null) return 'null';
  if (value is String) return 'String';
  if (value is bool) return 'bool';
  if (value is int) return 'int';
  if (value is double) return 'double';
  if (value is List) return 'List';
  if (value is Map) return 'Map';
  return value.runtimeType.toString();
}
