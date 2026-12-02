import 'package:flutter/material.dart';

import '../../../../core/models/school.dart';

/// 学校 / 认证域下拉选择（Material 3 DropdownMenu）。
///
/// 标签由外部 [_FieldLabel] 提供，此处只负责选择器本体。
class SchoolDropdown extends StatelessWidget {
  final String value;
  final ValueChanged<String> onChanged;

  const SchoolDropdown({
    super.key,
    required this.value,
    required this.onChanged,
  });

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      width: double.infinity,
      child: DropdownMenu<String>(
        initialSelection: value,
        hintText: '选择学校',
        requestFocusOnTap: true,
        menuHeight: 280,
        dropdownMenuEntries: School.defaults
            .map((s) => DropdownMenuEntry<String>(value: s.name, label: s.name))
            .toList(),
        onSelected: (v) {
          if (v != null) onChanged(v);
        },
      ),
    );
  }
}
