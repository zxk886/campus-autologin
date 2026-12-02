import 'package:flutter/material.dart';

/// 设计系统 · 阴影令牌。
///
/// 本设计以「零投影 + 描边 + 色彩分层」为主，阴影仅用于
/// 极少数需要浮起的元素（弹层、菜单），默认不使用。
class AppShadows {
  const AppShadows._();

  /// 无阴影（默认）
  static const List<BoxShadow> none = <BoxShadow>[];

  /// 极轻浮起（菜单 / 弹层）
  static const List<BoxShadow> subtle = <BoxShadow>[
    BoxShadow(
      color: Color(0x33000000),
      blurRadius: 12,
      offset: Offset(0, 4),
    ),
  ];

  /// 明显浮起（对话框）
  static const List<BoxShadow> raised = <BoxShadow>[
    BoxShadow(
      color: Color(0x47000000),
      blurRadius: 24,
      offset: Offset(0, 8),
    ),
  ];
}
