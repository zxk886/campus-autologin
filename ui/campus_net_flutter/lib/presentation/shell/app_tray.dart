import 'dart:io';

import 'package:flutter/material.dart';
import 'package:tray_manager/tray_manager.dart';
import 'package:window_manager/window_manager.dart';

/// 托盘的「连接 / 断开」那一项：**后端不支持断开时置灰并改文案**。
///
/// 抽成纯函数是为了可测 + 单点决定，避免菜单标签与实际能力分叉
/// （曾经这里是可点的「断开连接」但点了什么都没发生 = 假能力）。
({String label, bool disabled}) trayConnectItem({
  required bool connected,
  required bool disconnectSupported,
}) {
  if (!connected) return (label: '立即连接', disabled: false);
  return disconnectSupported
      ? (label: '断开连接', disabled: false)
      : (label: '断开连接（后端未支持）', disabled: true);
}

/// 系统托盘。
///
/// 菜单结构：
/// ```
/// Campus Link
/// ● 已连接
/// ────────
/// 立即连接            （已连接时：断开连接 / 断开连接（后端未支持，置灰））
/// 暂停自动连接
/// 打开窗口
/// 设置
/// 退出
/// ```
class AppTray with TrayListener {
  /// 快速连接（由 AppShell 注入）
  VoidCallback? onQuickConnect;

  /// 断开连接
  VoidCallback? onDisconnect;

  /// 打开设置页
  VoidCallback? onOpenSettings;

  /// 切换自动连接。
  ///
  /// ⚠ 是 **async** 而不是 `VoidCallback`：真启停要先启动/停止守望并回读真实
  /// 状态（秒级），菜单标签必须等它结束后再刷新 —— 否则托盘会一直显示
  /// 点击**之前**的状态（点了"启用"却还写着"启用自动连接"）。
  Future<void> Function()? onToggleAutoConnect;

  /// 查询自动连接开关状态（**真实守望状态**，由 AppController 统一提供）
  bool Function()? isAutoConnectOn;

  /// 查询后端是否支持断开（false = 菜单项置灰，不假装能断开）
  bool Function()? isDisconnectSupported;

  String _statusLabel = '未连接';
  bool _connected = false;

  Future<void> init(String iconPath) async {
    await trayManager.setIcon(iconPath);
    await trayManager.setToolTip('Campus Link');
    await refreshMenu();
    trayManager.addListener(this);
  }

  /// 刷新菜单（连接状态变化时调用，低频）。
  Future<void> refreshMenu({String? statusLabel, bool? connected}) async {
    if (statusLabel != null) _statusLabel = statusLabel;
    if (connected != null) _connected = connected;

    final autoOn = isAutoConnectOn?.call() ?? false;
    final item = trayConnectItem(
      connected: _connected,
      disconnectSupported: isDisconnectSupported?.call() ?? true,
    );

    await trayManager.setContextMenu(
      Menu(items: [
        MenuItem(key: 'title', label: 'Campus Link', disabled: true),
        MenuItem(
          key: 'status',
          label: '${_connected ? '●' : '○'} $_statusLabel',
          disabled: true,
        ),
        MenuItem.separator(),
        MenuItem(key: 'connect', label: item.label, disabled: item.disabled),
        MenuItem(
          key: 'autoConnect',
          label: autoOn ? '暂停自动连接' : '启用自动连接',
        ),
        MenuItem(key: 'show', label: '打开窗口'),
        MenuItem(key: 'settings', label: '设置'),
        MenuItem(key: 'quit', label: '退出'),
      ]),
    );
  }

  /// 左键点击托盘：显示并聚焦窗口
  @override
  void onTrayIconMouseDown() async {
    await windowManager.show();
    await windowManager.focus();
  }

  /// 右键点击托盘：弹出菜单
  @override
  void onTrayIconRightMouseDown() async {
    await trayManager.popUpContextMenu();
  }

  @override
  void onTrayMenuItemClick(MenuItem menuItem) async {
    switch (menuItem.key) {
      case 'connect':
        if (_connected) {
          // 后端不支持断开时菜单项已置灰；这里再兜一层，避免任何路径下
          // 触发一次"点了没反应"的假操作。
          if (isDisconnectSupported?.call() == false) break;
          onDisconnect?.call();
        } else {
          onQuickConnect?.call();
        }
        break;
      case 'autoConnect':
        // 等真实启停完成后再刷菜单：标签反映的是**结果**，不是点击动作。
        await onToggleAutoConnect?.call();
        await refreshMenu();
        break;
      case 'show':
        await windowManager.show();
        await windowManager.focus();
        break;
      case 'settings':
        await windowManager.show();
        await windowManager.focus();
        onOpenSettings?.call();
        break;
      case 'quit':
        await _quit();
        break;
    }
  }

  Future<void> _quit() async {
    // 【Fix #7】先移除托盘图标再退出，避免图标残留在通知区（脏退出）
    await windowManager.setPreventClose(false);
    try {
      await trayManager.destroy();
    } catch (_) {
      // 托盘销毁失败不应阻止退出
    }
    await windowManager.close();
    exit(0);
  }
}

/// 全局托盘实例（桌面端单例）。
final appTray = AppTray();
