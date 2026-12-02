import 'dart:convert';
import 'dart:io';

import 'package:campus_net/core/models/app_settings.dart';
import 'package:campus_net/data/services/file_settings_repository.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  late Directory base;

  setUp(() async {
    base = await Directory.systemTemp.createTemp('campus_settings_test');
  });

  tearDown(() async {
    if (await base.exists()) {
      await base.delete(recursive: true);
    }
  });

  File fileIn(Directory dir) =>
      File('${dir.path}${Platform.pathSeparator}settings.json');

  test('首次读取：目录与文件都不存在 → 默认值，且不产生任何文件', () async {
    final repo = FileSettingsRepository(baseDirectory: base);
    final settings = await repo.load();

    expect(settings.nickname, isEmpty);
    expect(settings.closeToTray, isTrue);
    expect(await fileIn(base).exists(), isFalse); // 只读不落盘
  });

  test('保存 → 自动创建目录 → 读取恢复一致', () async {
    final nested = Directory('${base.path}/nested/deeper');
    final repo = FileSettingsRepository(baseDirectory: nested);
    expect(await nested.exists(), isFalse);

    await repo.save(
      AppSettings.defaults().copyWith(nickname: 'Persisted', textContrast: 0.5),
    );

    expect(await fileIn(nested).exists(), isTrue);
    final restored = await repo.load();
    expect(restored.nickname, 'Persisted');
    expect(restored.textContrast, 0.5);
  });

  test('原子写入：保存后不残留 .tmp 文件', () async {
    final repo = FileSettingsRepository(baseDirectory: base);
    await repo.save(AppSettings.defaults().copyWith(nickname: 'A'));
    await repo.save(AppSettings.defaults().copyWith(nickname: 'B'));

    final leftovers = base
        .listSync()
        .where((e) => e.path.endsWith('.tmp'))
        .toList();
    expect(leftovers, isEmpty);
    expect((await repo.load()).nickname, 'B');
  });

  test('JSON 损坏 → 回落默认值且不抛出', () async {
    final repo = FileSettingsRepository(baseDirectory: base);
    await base.create(recursive: true);
    await fileIn(base).writeAsString('{ this is not json ');

    final settings = await repo.load();
    expect(settings.nickname, isEmpty);
    expect(settings.closeToTray, isTrue);
  });

  test('顶层不是对象（数组 / 字符串）→ 回落默认值', () async {
    final repo = FileSettingsRepository(baseDirectory: base);
    await base.create(recursive: true);
    for (final raw in ['[1,2,3]', '"hello"', 'null']) {
      await fileIn(base).writeAsString(raw);
      final settings = await repo.load();
      expect(settings.textContrast, AppSettings.defaults().textContrast);
    }
  });

  test('空文件 → 默认值', () async {
    final repo = FileSettingsRepository(baseDirectory: base);
    await base.create(recursive: true);
    await fileIn(base).writeAsString('   ');
    expect((await repo.load()).nickname, isEmpty);
  });

  test('字段非法 → 字段级降级，合法字段仍恢复', () async {
    final repo = FileSettingsRepository(baseDirectory: base);
    await base.create(recursive: true);
    await fileIn(base).writeAsString(jsonEncode({
      'settingsVersion': 1,
      'nickname': 'OK',
      'closeToTray': 'oops',
      'textContrast': 3,
    }));

    final settings = await repo.load();
    expect(settings.nickname, 'OK');
    expect(settings.closeToTray, AppSettings.defaults().closeToTray);
    expect(settings.textContrast, 1.0); // 越界收敛
  });

  test('写入失败（路径不可用）→ 不抛出，程序可继续', () async {
    // 用一个「文件」当目录：创建目录必然失败
    final blocker = File('${base.path}/blocker');
    await blocker.writeAsString('x');
    final repo = FileSettingsRepository(
      baseDirectory: Directory('${blocker.path}/sub'),
    );

    await expectLater(
      repo.save(AppSettings.defaults().copyWith(nickname: 'N')),
      completes,
    );
    // 文件系统层面确认没有写成功，但调用方无异常
    expect(await blocker.exists(), isTrue);
  });
}
