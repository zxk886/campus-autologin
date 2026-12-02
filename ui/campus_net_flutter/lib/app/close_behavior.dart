import 'package:flutter/foundation.dart';

/// 关闭窗口行为（v2.6.1 规格第十六节）。
///
/// - [toTray] `true`：点击关闭 → 最小化到托盘（默认，保持后台运行）
/// - [toTray] `false`：点击关闭 → 直接退出程序
/// - 首次关闭时展示一次性说明，由 UI 层负责弹出（[tipRequested]）
///
/// 该状态属于窗口层行为，独立于业务状态，因此以单例监听列表暴露给 UI。
class CloseBehavior extends ChangeNotifier {
  CloseBehavior._();

  static final CloseBehavior instance = CloseBehavior._();

  bool _toTray = true;
  bool get toTray => _toTray;

  set toTray(bool value) {
    if (value == _toTray) return;
    _toTray = value;
    notifyListeners();
  }

  bool _tipShown = false;

  /// 一次性说明是否已展示过
  bool get tipShown => _tipShown;

  bool _tipRequested = false;

  /// 是否请求 UI 展示一次性说明（窗口未被隐藏，等待用户确认）
  bool get tipRequested => _tipRequested;

  /// 窗口层请求展示提示（首次关闭时）
  void requestTip() {
    if (_tipRequested) return;
    _tipRequested = true;
    notifyListeners();
  }

  /// 用户已确认提示
  void dismissTip() {
    _tipRequested = false;
    _tipShown = true;
    notifyListeners();
  }
}
