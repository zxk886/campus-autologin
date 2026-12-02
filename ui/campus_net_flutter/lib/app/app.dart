import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../app/theme/app_theme.dart';
import '../presentation/controllers/app_controller.dart';
import '../presentation/shell/app_shell.dart';

/// 应用根：把**已经装配好**的控制器提供给 UI 树。
///
/// 【生命周期归属】控制器在 `main.dart` 中创建并由其持有：
/// 退出时需要**同步**落盘挂起的防抖设置（`AppController.flushSettingsSync`），
/// 因此所有权放在装配层，而不是在这里惰性创建。
class AppRoot extends StatelessWidget {
  final AppController controller;

  const AppRoot({super.key, required this.controller});

  @override
  Widget build(BuildContext context) {
    return ChangeNotifierProvider<AppController>.value(
      value: controller,
      child: const _ThemedMaterialApp(),
    );
  }
}

/// 依据控制器中的主题状态构建 MaterialApp。
class _ThemedMaterialApp extends StatelessWidget {
  const _ThemedMaterialApp();

  @override
  Widget build(BuildContext context) {
    // 应用固定深色：不做主题切换，避免图片背景上的观感跳变
    return MaterialApp(
      debugShowCheckedModeBanner: false,
      title: 'Campus Link',
      themeMode: ThemeMode.dark,
      theme: buildTheme(dark: true),
      darkTheme: buildTheme(dark: true),
      home: const AppShell(),
    );
  }
}
