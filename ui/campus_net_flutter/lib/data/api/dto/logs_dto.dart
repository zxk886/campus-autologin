/// `GET /api/logs` 的 DTO —— 对齐真实样本
/// （`evidence/api-contract-2026-10-05/logs.json`）。
///
/// 顶层 8 键 + 每条 entry 5 键（全部必填，值可为空串但键一定在）。
/// ⚠ `omitted` 是**被省略的行数**，不是日志行 —— 别渲染进列表。
library;

import '../json_reader.dart';

/// 一条结构化日志（后端 `application/log_manager.py::parse_log_line` 的镜像）。
class LogEntryDto {
  const LogEntryDto({
    required this.ts,
    required this.level,
    required this.tag,
    required this.text,
    required this.raw,
  });

  /// `YYYY-MM-DD HH:MM:SS`；解析不出为 `''`。
  final String ts;

  /// 封闭词表：`debug` / `info` / `warn` / `error`
  /// （后端查不到级别时一律给 `info`）。
  final String level;

  /// `守望` / `状态` / `UI手动` / `''`。
  final String tag;

  /// **已剥掉时间戳与标签**，可直接显示。
  final String text;

  /// 原始整行（解析器将来升级时的兜底）。
  final String raw;

  factory LogEntryDto.fromJson(Map<String, dynamic> json) {
    const p = 'logs.entries[]';
    return LogEntryDto(
      ts: readString(json, 'ts', p, allowNull: true),
      level: readString(json, 'level', p),
      tag: readString(json, 'tag', p, allowNull: true),
      text: readString(json, 'text', p, allowNull: true),
      raw: readString(json, 'raw', p, allowNull: true),
    );
  }
}

/// `GET /api/logs` 的完整响应。
class LogsDto {
  const LogsDto({
    required this.ok,
    required this.which,
    required this.lines,
    required this.omitted,
    required this.truncated,
    required this.text,
    required this.entries,
    required this.error,
  });

  /// `false` 时看 [error]（后端读日志失败，例如文件不存在）。
  final bool ok;
  final String which;

  /// 实际返回条数。
  final int lines;

  /// 被省略的行数（不是日志行）。
  final int omitted;
  final bool truncated;

  /// 整段原文（首行是「…（已省略前 N 行…）」提示）。
  final String text;
  final List<LogEntryDto> entries;

  /// 正常为 `''`。
  final String error;

  factory LogsDto.fromJson(Map<String, dynamic> json) => LogsDto(
        ok: readBool(json, 'ok', r'$'),
        which: readString(json, 'which', r'$'),
        lines: readInt(json, 'lines', r'$'),
        omitted: readInt(json, 'omitted', r'$'),
        truncated: readBool(json, 'truncated', r'$'),
        text: readString(json, 'text', r'$', allowNull: true),
        entries: readList(json['entries'], 'entries')
            .map((e) => LogEntryDto.fromJson(readMap(e, 'logs.entries[]')))
            .toList(growable: false),
        error: readString(json, 'error', r'$', allowNull: true),
      );
}
