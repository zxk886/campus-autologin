import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

/// 快速连接意图（Ctrl + Space）。
class QuickConnectIntent extends Intent {
  const QuickConnectIntent();
}

/// ESC 意图：退出当前焦点 / 关闭浮层。
class EscapeIntent extends Intent {
  const EscapeIntent();
}

/// 全局键盘快捷键容器。
///
/// - Ctrl + Space：快速连接
/// - ESC：退出当前焦点（关闭弹层、清除输入焦点）
///
/// 使用 Shortcuts + Actions（非 RawKeyboardListener），符合桌面端规范。
class QuickConnectShortcuts extends StatelessWidget {
  final VoidCallback onQuickConnect;
  final VoidCallback? onEscape;
  final Widget child;

  const QuickConnectShortcuts({
    super.key,
    required this.onQuickConnect,
    required this.child,
    this.onEscape,
  });

  @override
  Widget build(BuildContext context) {
    return Shortcuts(
      shortcuts: const <ShortcutActivator, Intent>{
        SingleActivator(LogicalKeyboardKey.space, control: true):
            QuickConnectIntent(),
        SingleActivator(LogicalKeyboardKey.escape): EscapeIntent(),
      },
      child: Actions(
        actions: <Type, Action<Intent>>{
          QuickConnectIntent: CallbackAction<QuickConnectIntent>(
            onInvoke: (_) {
              onQuickConnect();
              return null;
            },
          ),
          EscapeIntent: CallbackAction<EscapeIntent>(
            onInvoke: (_) {
              // 默认行为：取消当前焦点（关闭浮层 / 退出输入）
              FocusManager.instance.primaryFocus?.unfocus();
              onEscape?.call();
              return null;
            },
          ),
        },
        child: Focus(
          autofocus: true,
          child: child,
        ),
      ),
    );
  }
}
