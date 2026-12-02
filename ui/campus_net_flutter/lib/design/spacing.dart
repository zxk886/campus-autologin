/// 设计系统 · 间距与尺寸令牌。
///
/// 统一 4 的倍数体系，所有页面间距必须取自此处，禁止硬编码魔法数字。
class AppSpacing {
  const AppSpacing._();

  /// 基础间距阶梯
  static const double xxs = 2;
  static const double xs = 4;
  static const double sm = 8;
  static const double md = 12;
  static const double lg = 16;
  static const double xl = 24;
  static const double xxl = 32;

  /* ---------------- 布局常量 ---------------- */

  /// 侧边栏展开宽度（v2.4：180 → 196，桌面工具阅读更舒适）
  static const double sidebarWidth = 196;

  /// 侧边栏收缩宽度
  static const double sidebarWidthCollapsed = 56;

  /// 导航项高度
  static const double navItemHeight = 38;

  /// 设置项行高（macOS 设置风格）
  static const double tileHeight = 56;

  /// 命令栏 / 搜索栏高度
  static const double commandBarHeight = 40;

  /* ---------------- v2.6.2 结构尺寸 ---------------- */

  /// 首页状态球直径（144px：仅负责网络状态识别，不抢背景主体）
  static const double statusOrbSize = 144;

  /// 状态球状态环直径占比
  static const double orbRingRatio = 0.62;

  /// 状态球内玻璃直径占比
  static const double orbGlassRatio = 0.56;

  /// 首页主操作按钮尺寸
  static const double primaryButtonWidth = 240;
  static const double primaryButtonHeight = 44;

  /// 主体避让最大偏移（±24px，v2.6.2 §27）
  static const double compositionShift = 24;

  /// 焦点落在中间「安全区」的水平阈值（|x| < 0.35 视为居中）
  static const double compositionCenterBand = 0.35;

  /// 背景编辑预览高度
  static const double backgroundPreviewHeight = 132;

  /// 固定窗口尺寸（用于 Safe Zone / 构图换算）
  static const double windowWidth = 800;
  static const double windowHeight = 600;

  /// Safe Zone 虚线：线段 / 间隔
  static const double safeZoneDash = 4;
  static const double safeZoneGap = 4;


  /// 内容区水平外边距
  static const double pagePadding = 28;

  /// 内容区顶部/底部外边距
  static const double pagePaddingVertical = 24;

  /// 区块之间的垂直间隔
  static const double sectionGap = 28;

  /// 区块内标题与内容的间隔
  static const double headerGap = 12;

  /// 列表项垂直内边距（macOS 设置风格）
  static const double listItemPadding = 14;

  /// 自绘标题栏高度
  static const double titleBarHeight = 40;

  /// 按钮最小高度
  static const double buttonHeight = 40;
}
