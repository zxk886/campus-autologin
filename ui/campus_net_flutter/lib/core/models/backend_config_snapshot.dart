/// 后端**生效配置**快照（**只读**）。
///
/// 与 `AppSettings`（UI 本地偏好）是**两套东西**，刻意分开建模：
///
/// | | 谁决定 | UI 能不能改 |
/// |---|---|---|
/// | 这里的 `BackendConfigSnapshot` | 后端：命令行 > 环境变量 > config.json > 默认值 | ❌ **只能读**（改它要走后端自己的写路径：`--set-password` / 编辑 config.json / 环境变量） |
/// | `AppSettings`（外观 / 关闭行为…） | UI 自己 | ✅ UI 自己落盘自己生效 |
///
/// 把两者混进一个模型，就会出现"设置页改了值、后端根本没变"的假象 ——
/// 那正是本轮要消灭的东西。所以：**后端配置在这里只有只读形状，没有任何写入口**。
library;

/// 一项后端生效配置（`GET /api/config` → `items[]`）。
class BackendConfigItem {
  const BackendConfigItem({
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

  /// ⚠ **多态**：`String` / `int` / `bool` —— 保持原类型，
  /// 直到显示时才做 presentation formatting（见 [displayValue]）。
  final Object? value;

  /// 封闭词表：`cli` / `env` / `config` / `default`。
  final String source;

  /// 中文来源文案（`命令行` / `环境变量` / `config.json` / `默认值`）。
  final String sourceText;

  /// 命令行覆盖方式（如 `--interval`）。
  final String flag;

  final String env;

  /// 默认值出处（如 `constants.WATCH_INTERVAL`）。
  final String defaultFrom;

  /// 后端给的一句说明。
  final String doc;

  /// **仅用于显示**：把多态值格式化成一个字符串，不改变类型语义。
  ///
  /// `true → true`｜`5 → 5`｜`"info" → info`｜`""（空串，表示未设置）→ —`
  String get displayValue {
    final v = value;
    if (v == null) return '—';
    if (v is String) return v.isEmpty ? '—' : v;
    if (v is bool) return v ? 'true' : 'false';
    return '$v';
  }

  /// 该值是否"未设置"（空串），用于显示占位而不是空白。
  bool get isEmptyValue => value is String && (value! as String).isEmpty;
}

/// 凭据状态：**只有"有没有"，没有"是什么"**。
///
/// ⚠ 刻意**不含** `source_ip`：它不是凭据 UI 字段（后端返回它只用于诊断），
/// 本轮不把它摆到凭据分组里。
class BackendCredentialsStatus {
  const BackendCredentialsStatus({
    required this.configured,
    required this.hasUsername,
    required this.hasPassword,
    required this.dpapiOk,
    required this.detail,
  });

  final bool configured;
  final bool hasUsername;
  final bool hasPassword;
  final bool dpapiOk;

  /// 后端原话（如 `已配置` / `未配置（运行 --set-password 录入）`）。
  final String detail;

  static const BackendCredentialsStatus unknown = BackendCredentialsStatus(
    configured: false,
    hasUsername: false,
    hasPassword: false,
    dpapiOk: false,
    detail: '',
  );
}

/// `GET /api/config` 的只读快照。
class BackendConfigSnapshot {
  const BackendConfigSnapshot({
    required this.items,
    required this.credentials,
    required this.note,
  });

  /// 五项生效配置（顺序由后端固定：portal.url → watch.interval → log.level
  /// → database.path → service.enabled）。
  final List<BackendConfigItem> items;

  final BackendCredentialsStatus credentials;

  /// 后端自带的一句总说明（**原文显示**，UI 不重新解释）。
  final String note;

  BackendConfigItem? itemByKey(String key) {
    for (final item in items) {
      if (item.key == key) return item;
    }
    return null;
  }
}
