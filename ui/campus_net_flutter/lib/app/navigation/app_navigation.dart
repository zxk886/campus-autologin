import 'package:flutter/material.dart';

/// 页面路由标识。
enum AppPage { dashboard, connection, logs, devices, settings, history }

/// 导航项配置。
class NavItem {
  final AppPage page;
  final String label;
  final IconData icon;
  final IconData selectedIcon;
  const NavItem(this.page, this.label, this.icon, this.selectedIcon);
}

/// 侧边栏菜单（统一线性图标）。
///
/// 不使用 filled 图标：选中态仅靠主色与背景高亮区分，保持线性观感。
const List<NavItem> navItems = [
  NavItem(AppPage.dashboard, '网络状态', Icons.wifi_outlined, Icons.wifi_outlined),
  NavItem(AppPage.connection, '连接管理', Icons.sync_outlined, Icons.sync_outlined),
  NavItem(AppPage.logs, '日志', Icons.list_alt_outlined, Icons.list_alt_outlined),
  NavItem(AppPage.history, '连接历史', Icons.history_outlined, Icons.history_outlined),
  NavItem(AppPage.devices, '网络信息', Icons.lan_outlined, Icons.lan_outlined),
  NavItem(AppPage.settings, '设置', Icons.settings_outlined, Icons.settings_outlined),
];

/// 页面标题。
const Map<AppPage, String> pageTitles = {
  AppPage.dashboard: '网络状态',
  AppPage.connection: '连接管理',
  AppPage.logs: '日志',
  AppPage.devices: '网络信息',
  AppPage.settings: '设置',
  AppPage.history: '连接历史',
};
