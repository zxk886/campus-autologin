/// DTO 契约测试：**样本取自真实响应**
/// （`campus-autologin/evidence/api-contract-2026-10-05/*.json`，原样内联）。
///
/// 目的：让"字段漂移"在 UI 侧立刻变红，而不是悄悄少一格。
/// 特别覆盖三条已确认的漂移/要点：
/// - `network` 是 11 个字段（旧文档只写 8 个）；
/// - `network.online` 三态（浅探测 = null）；
/// - `POST /api/login` 响应是**嵌套** `status.watch.*`，不是拍平。
library;

import 'dart:convert';

import 'package:campus_net/data/api/api_errors.dart';
import 'package:campus_net/data/api/dto/config_dto.dart';
import 'package:campus_net/data/api/dto/login_result_dto.dart';
import 'package:campus_net/data/api/dto/logs_dto.dart';
import 'package:campus_net/data/api/dto/status_dto.dart';
import 'package:flutter_test/flutter_test.dart';

/// `GET /api/status?deep=false` 的真实响应（原样）。
const String kStatusShallow = r'''
{"ok": true, "network": {"wifi": "", "ssid": "未检测", "ip": "192.168.1.50", "dns": "未测", "https": "未测", "online": null, "verdict": "", "detail": "", "wifi_text": "未检测", "gateway": "192.168.1.1", "gateway_text": "192.168.1.1"}, "portal": {"portal": "unknown", "portal_text": "未检测（浅探测没发门户请求）", "portal_base": "", "portal_has_params": false}, "service": {"db_ok": true, "db_path": "D:\\campus-autologin\\data\\campus.db", "db_events": 39, "db_text": "正常（39 条事件记录，44 KB）；state.json 与 campus.db **一致**", "autostart_mode": "task", "autostart_ok": true, "autostart_text": "计划任务（登录后启动；服务未安装）—— 满足「登录后自动认证」，不需密码", "last_login": "2026-10-04 12:04:37（累计自动认证 16 次；上次：本轮跳过（未满足认证条件））", "last_login_at": "2026-10-04 12:04:37", "login_count": 16, "last_result": "skipped", "last_result_text": "本轮跳过（未满足认证条件）", "last_error": "", "ocr_ok": true, "ocr_detail": "当前解释器已装 ddddocr", "ocr_text": "可用 —— 当前解释器已装 ddddocr"}, "watch": {"watch_running": true, "watch_text": "未运行（PID 11984 存活但未核对命令行，无法确认是不是本项目的守望；运行 --watch-stop 可确认并清理）", "watch_pid": 11984, "watch_phase": "NOT_CAMPUS", "watch_last_tick": 1791177526, "watch_stale": false}, "health": {"ok": true, "bad_items": []}, "meta": {"deep": false, "generated_at": "2026-10-05 13:18:53", "source_ip": ""}}
''';

/// `GET /api/status`（深探测）的真实响应（原样）。
const String kStatusDeep = r'''
{"ok": true, "network": {"wifi": "connected", "ssid": "CMCC-HOME-5G", "ip": "192.168.1.50", "dns": "通", "https": "通", "online": true, "verdict": "online", "detail": "公网可达", "wifi_text": "已连接", "gateway": "192.168.1.1", "gateway_text": "192.168.1.1"}, "portal": {"portal": "online", "portal_text": "已在线（免认证）", "portal_base": "", "portal_has_params": false}, "service": {"db_ok": true, "db_path": "D:\\campus-autologin\\data\\campus.db", "db_events": 39, "db_text": "正常（39 条事件记录，44 KB）；state.json 与 campus.db **一致**", "autostart_mode": "task", "autostart_ok": true, "autostart_text": "计划任务（登录后启动；服务未安装）—— 满足「登录后自动认证」，不需密码", "last_login": "2026-10-04 12:04:37（累计自动认证 16 次；上次：本轮跳过（未满足认证条件））", "last_login_at": "2026-10-04 12:04:37", "login_count": 16, "last_result": "skipped", "last_result_text": "本轮跳过（未满足认证条件）", "last_error": "", "ocr_ok": true, "ocr_detail": "当前解释器已装 ddddocr", "ocr_text": "可用 —— 当前解释器已装 ddddocr"}, "watch": {"watch_running": true, "watch_text": "运行中（PID 11984，阶段 NOT_CAMPUS）", "watch_pid": 11984, "watch_phase": "NOT_CAMPUS", "watch_last_tick": 1791177526, "watch_stale": false}, "health": {"ok": true, "bad_items": []}, "meta": {"deep": true, "generated_at": "2026-10-05 13:18:53", "source_ip": ""}}
''';

/// `GET /api/config` 的真实响应（原样）。
const String kConfig = r'''
{"ok": true, "items": [{"key": "portal.url", "value": "http://218.26.145.168:8090", "source": "default", "source_text": "默认值", "flag": "--portal-url", "env": "CAMPUS_PORTAL_URL", "default_from": "constants.PORTAL_BASE", "doc": "门户基址（探测不到重定向时的兜底提交地址）"}, {"key": "watch.interval", "value": 5, "source": "default", "source_text": "默认值", "flag": "--interval", "env": "CAMPUS_WATCH_INTERVAL", "default_from": "constants.WATCH_INTERVAL", "doc": "守望轮询间隔（秒，最小 1）"}, {"key": "log.level", "value": "info", "source": "default", "source_text": "默认值", "flag": "--log-level", "env": "CAMPUS_LOG_LEVEL", "default_from": "constants.LOG_LEVEL", "doc": "日志级别：debug / info / warn / error"}, {"key": "database.path", "value": "", "source": "default", "source_text": "默认值", "flag": "--database-path", "env": "CAMPUS_DATABASE_PATH", "default_from": "constants.DB_NAME", "doc": "SQLite 库路径；相对路径按 data/ 解析，留空 = 用默认值"}, {"key": "service.enabled", "value": true, "source": "default", "source_text": "默认值", "flag": "--service", "env": "CAMPUS_SERVICE_ENABLED", "default_from": "constants.SERVICE_ENABLED", "doc": "是否允许把本程序注册成 Windows 服务（0 = 拒绝安装）"}], "credentials": {"configured": true, "has_username": true, "has_password": true, "dpapi_ok": true, "source_ip": "", "detail": "已配置"}, "note": "配置优先级：命令行 > 环境变量 > config.json > 默认值。本端点只读；改配置请用 --set-password / 编辑 config.json / 改环境变量。本接口不返回任何凭据。"}
''';

/// 日志样本：字段与类型取自真实 `logs.json`（只取 3 条，避免把 313 KB 内联进来）。
const String kLogs = r'''
{"ok": true, "which": "main", "lines": 3, "omitted": 302, "truncated": true, "text": "…（已省略前 302 行，完整日志见上面这个路径）\n[2026-10-03 11:59:45] [守望] 认证期间 IP 变了\n[2026-10-05 13:18:17]   · GET  /api/status —— 运行状态\n[2026-10-05 13:18:18] 警告：示例", "entries": [{"ts": "2026-10-03 11:59:45", "level": "info", "tag": "守望", "text": "认证期间 IP 变了（10.184.143.93 → 192.168.1.50），保留基准、下一轮重新判断", "raw": "[2026-10-03 11:59:45] [守望] 认证期间 IP 变了（10.184.143.93 → 192.168.1.50），保留基准、下一轮重新判断"}, {"ts": "2026-10-05 13:18:17", "level": "info", "tag": "", "text": "· GET  /api/status —— 运行状态", "raw": "[2026-10-05 13:18:17]   · GET  /api/status —— 运行状态"}, {"ts": "", "level": "warn", "tag": "", "text": "警告：示例", "raw": "警告：示例"}], "error": ""}
''';

/// `POST /api/login` 的响应**按实现形状**构造（本轮不调用真实登录）。
const String kLogin = r'''
{"ok": true, "rc": 0, "rc_text": "完成", "force": true, "credentials": {"configured": true, "has_username": true, "has_password": true, "dpapi_ok": true, "source_ip": "", "detail": "已配置"}, "status": {"watch": {"watch_running": true, "watch_text": "运行中（PID 11984，阶段 NOT_CAMPUS）", "watch_phase": "NOT_CAMPUS"}, "last_login": "2026-10-04 12:04:37", "last_result": "online"}}
''';

void main() {
  group('StatusDto（真实样本）', () {
    test('浅探测：online 为 null，ssid/dns/https 是占位串，network 共 11 个字段', () {
      final dto = StatusDto.fromJson(
        jsonDecode(kStatusShallow) as Map<String, dynamic>,
      );

      expect(dto.ok, isTrue);
      expect(dto.meta.deep, isFalse);
      expect(dto.network.online, isNull, reason: '浅探测下 online 必须是 null（未测）');
      expect(dto.network.ssid, '未检测');
      expect(dto.network.dns, '未测');
      expect(dto.network.https, '未测');
      expect(dto.network.ip, '192.168.1.50', reason: '浅探测也真取 IP');
      expect(dto.network.gateway, '192.168.1.1', reason: '浅探测也真取网关');

      // 契约漂移证据：这 3 个字段旧文档没声明，但真实响应里有
      expect(dto.network.wifi, isNotNull);
      expect(dto.network.detail, isNotNull);
      expect(dto.network.gatewayText, isNotNull);

      expect(dto.service.lastResult, 'skipped');
      expect(dto.service.loginCount, 16);
      expect(dto.watch.running, isTrue, reason: '判守望在跑只看这个布尔');
      expect(dto.watch.text, contains('未运行'),
          reason: '浅探测的 watch_text 会自相矛盾（drift #9），所以只作提示');
      expect(dto.health.ok, isTrue);
      expect(dto.health.badItems, isEmpty);
    });

    test('深探测：online=true、ssid/verdict/detail 是真实值', () {
      final dto = StatusDto.fromJson(
        jsonDecode(kStatusDeep) as Map<String, dynamic>,
      );
      expect(dto.meta.deep, isTrue);
      expect(dto.network.online, isTrue);
      expect(dto.network.ssid, 'CMCC-HOME-5G');
      expect(dto.network.verdict, 'online');
      expect(dto.network.detail, '公网可达');
      expect(dto.portal.portal, 'online');
    });

    test('缺字段 → ApiContractError（不兜底、不假绿）', () {
      final json = jsonDecode(kStatusDeep) as Map<String, dynamic>;
      (json['network'] as Map).remove('verdict');
      expect(
        () => StatusDto.fromJson(json),
        throwsA(isA<ApiContractError>()
            .having((e) => e.path, 'path', 'network.verdict')),
      );
    });

    test('online 类型不符 → ApiContractError', () {
      final json = jsonDecode(kStatusDeep) as Map<String, dynamic>;
      (json['network'] as Map)['online'] = 'yes';
      expect(() => StatusDto.fromJson(json), throwsA(isA<ApiContractError>()));
    });
  });

  group('LogsDto（真实形状）', () {
    test('8 个顶层键 + entries 5 键，omitted 是行数', () {
      final dto = LogsDto.fromJson(jsonDecode(kLogs) as Map<String, dynamic>);
      expect(dto.ok, isTrue);
      expect(dto.which, 'main');
      expect(dto.lines, 3);
      expect(dto.omitted, 302);
      expect(dto.truncated, isTrue);
      expect(dto.error, isEmpty);
      expect(dto.entries, hasLength(3));
      expect(dto.entries.first.ts, '2026-10-03 11:59:45');
      expect(dto.entries.first.level, 'info');
      expect(dto.entries.first.tag, '守望');
      expect(dto.entries.first.text, startsWith('认证期间 IP 变了'));
      expect(dto.entries.first.raw, contains('[守望]'));
      expect(dto.entries.last.ts, isEmpty, reason: 'ts 解析不出时是空串');
    });
  });

  group('ConfigDto（真实样本）', () {
    test('5 项、顺序固定、value 多态、凭据只有布尔', () {
      final dto = ConfigDto.fromJson(jsonDecode(kConfig) as Map<String, dynamic>);
      expect(dto.ok, isTrue);
      expect(dto.items, hasLength(5));
      expect(dto.items.map((e) => e.key).toList(), [
        'portal.url',
        'watch.interval',
        'log.level',
        'database.path',
        'service.enabled',
      ]);

      // value 是**多态**：不能强转 String
      expect(dto.items[0].value, isA<String>());
      expect(dto.items[1].value, isA<int>());
      expect(dto.items[1].value, 5);
      expect(dto.items[4].value, isA<bool>());
      expect(dto.items[4].value, true);
      expect(dto.items[1].displayValue, '5');

      expect(dto.credentials.configured, isTrue);
      expect(dto.credentials.hasPassword, isTrue, reason: '只有布尔，没有值');
      expect(kConfig.contains('password_dpapi'), isFalse,
          reason: '真实样本里永远不该出现凭据字段');
    });
  });

  group('LoginResultDto（按实现形状，嵌套）', () {
    test('解析 status.watch.* 与 status.last_*', () {
      final dto = LoginResultDto.fromJson(jsonDecode(kLogin) as Map<String, dynamic>);
      expect(dto.ok, isTrue);
      expect(dto.rc, 0);
      expect(dto.rcText, '完成');
      expect(dto.force, isTrue);
      expect(dto.watchRunning, isTrue);
      expect(dto.watchPhase, 'NOT_CAMPUS');
      expect(dto.lastResult, 'online');
      expect(dto.credentials.configured, isTrue);
    });

    test('旧的"拍平"形状会被判为契约不符（而不是静默取不到值）', () {
      final flattened = {
        'ok': true,
        'rc': 0,
        'rc_text': '完成',
        'force': true,
        'credentials': {'configured': true, 'has_username': true, 'has_password': true, 'dpapi_ok': true, 'source_ip': '', 'detail': '已配置'},
        'watch_running': true, // 旧文档说在顶层
        'watch_text': 'x',
        'last_login': 'y',
        'last_result': 'online',
      };
      expect(
        () => LoginResultDto.fromJson(flattened),
        throwsA(isA<ApiContractError>()),
      );
    });
  });
}
