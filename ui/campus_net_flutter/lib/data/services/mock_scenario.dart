/// 开发期 Mock 场景（**仅服务于「UI 状态覆盖」，不是业务逻辑**）。
///
/// 目的：在真实后端接入之前，用最小侵入的方式让 UI 能稳定复现
/// 「网络不可用 / 已在其他设备登录 / 验证码卡住 / 超长错误」等业务状态。
///
/// **触发方式（约定口令）**：在「连接管理」页的**密码框**输入下述口令后提交，
/// `MockConnectionService` 会把口令翻译成场景并返回对应结果：
///
/// | 口令 | 场景 | 结果 |
/// |---|---|---|
/// | （任意普通密码） | [MockScenario.normal] | 认证成功 |
/// | `error` | [MockScenario.authFail] | 认证失败：账号或密码错误 |
/// | `offline` | [MockScenario.offline] | 网络不可用（同时让网络检测拿不到数据） |
/// | `occupied` | [MockScenario.occupied] | 该账号已在其他设备在线 |
/// | `captcha` | [MockScenario.captcha] | 认证卡住更久 → 需要验证码 |
/// | `longerror` | [MockScenario.longError] | 超长错误信息（长文案压力测试） |
///
/// 设计约束：
/// - **不改 `core` 接口**：场景只影响 Mock 的返回值，`ConnectionStatus` 仍为 4 态；
/// - **不在正式 UI 放测试按钮**：口令走已有的密码输入框，无需任何新控件；
/// - 真实实现替换 Mock 后，本文件与其消费者可整体删除。
enum MockScenario {
  /// 正常：认证成功
  normal,

  /// 认证失败（账号或密码错误）
  authFail,

  /// 网络不可用：没有可用校园网（连接失败；网络检测也取不到数据）
  offline,

  /// 该账号已在其他设备在线
  occupied,

  /// 需要验证码 / 认证长时间卡住
  captcha,

  /// 超长错误信息（长文案压力测试）
  longError;

  /// 当前生效的场景（由最近一次连接尝试决定；仅供 Mock 层使用）。
  static MockScenario current = MockScenario.normal;

  /// 密码框口令 → 场景（大小写与首尾空格不敏感）。
  static MockScenario fromPassword(String password) {
    final key = password.trim().toLowerCase();
    return switch (key) {
      'error' => MockScenario.authFail,
      'offline' => MockScenario.offline,
      'occupied' => MockScenario.occupied,
      'captcha' => MockScenario.captcha,
      'longerror' => MockScenario.longError,
      _ => MockScenario.normal,
    };
  }

  /// 是否处于「无可用网络」（供网络检测 Mock 复用）。
  bool get isOffline => this == MockScenario.offline;

  /// 是否属于失败场景（供测试断言使用）。
  bool get isFailure => this != MockScenario.normal;

  /// 供调试与测试输出的场景说明。
  String get label => switch (this) {
        MockScenario.normal => '正常（认证成功）',
        MockScenario.authFail => '认证失败：账号或密码错误',
        MockScenario.offline => '网络不可用',
        MockScenario.occupied => '该账号已在其他设备在线',
        MockScenario.captcha => '需要验证码 / 认证卡住',
        MockScenario.longError => '超长错误信息',
      };
}
