import 'dart:convert';
import 'dart:ffi';
import 'dart:io';

import 'package:flutter/foundation.dart';

import '../../core/services/credential_store.dart';

/// Windows 凭据管理器实现（`advapi32!CredWriteW / CredReadW / CredDeleteW`）。
///
/// 方案选择（见报告 §5）：
/// - 使用 **Windows 原生 API**（Credential Manager）：凭据由系统加密保存、随用户
///   账户保护，用户可在「控制面板 → 凭据管理器」中查看与删除；
/// - 通过 **dart:ffi**（Flutter SDK 自带）直接调用，**不新增任何第三方依赖**
///   （不使用 `package:ffi`：结构体用 `Struct` 声明式布局，缓冲用 `asTypedList`）；
/// - 任何失败（非 Windows / 非 x64 / API 不可用 / 调用失败）→ 返回 `null` 或空操作，
///   应用退化为「不记住密码」，**绝不明文保存、绝不崩溃**。
///
/// 安全：本文件**不打印任何机密**（password / token / cookie / header），
/// 失败只输出 Win32 错误码与异常类型。
class WindowsCredentialStore implements CredentialStore {
  /* ---------------- Win32 常量 ---------------- */
  static const int _credTypeGeneric = 1;
  static const int _credPersistLocalMachine = 2;

  static _CredApi? _api;
  static bool _initTried = false;

  static _CredApi? _getApi() {
    if (!Platform.isWindows) return null;
    // CREDENTIALW 的布局随架构变化：非 x64（如 Windows ARM64）直接降级。
    if (Abi.current() != Abi.windowsX64) return null;
    if (_initTried) return _api;
    _initTried = true;
    try {
      final advapi32 = DynamicLibrary.open('advapi32.dll');
      DynamicLibrary crt;
      try {
        crt = DynamicLibrary.open('msvcrt.dll');
      } catch (_) {
        crt = DynamicLibrary.open('ucrtbase.dll');
      }
      final kernel32 = DynamicLibrary.open('kernel32.dll');
      _api = _CredApi(advapi32, crt, kernel32);
    } catch (_) {
      _api = null; // 初始化失败 → 全功能安全降级
    }
    return _api;
  }

  /// 仅供测试：重置静态缓存。
  @visibleForTesting
  static void resetForTest() {
    _api = null;
    _initTried = false;
  }

  @override
  Future<StoredCredential?> read(String target) async {
    final api = _getApi();
    if (api == null) return null;

    Pointer<Uint16>? namePtr;
    Pointer<Uint8>? outPtr;
    Pointer<Uint8> cred = nullptr;
    try {
      namePtr = api.allocWide(target);
      outPtr = api.malloc(8);
      outPtr.asTypedList(8).fillRange(0, 8, 0);

      // CredReadW(targetName, type, flags, &credential)
      final ok = api.credRead(
        namePtr,
        _credTypeGeneric,
        0,
        outPtr.cast<Pointer<Uint8>>(),
      );
      if (ok == 0) return null;

      cred = outPtr.cast<Pointer<Uint8>>().value;
      if (cred == nullptr) return null;

      final struct = cred.cast<_CredentialW>().ref;
      final accountAddr = struct.userName.address;
      final blobAddr = struct.credentialBlob.address;
      final blobSize = struct.credentialBlobSize;

      final account =
          accountAddr == 0 ? '' : _readWide(Pointer<Uint16>.fromAddress(accountAddr));
      final password = (blobAddr == 0 || blobSize <= 0)
          ? ''
          : _readUtf8(Pointer<Uint8>.fromAddress(blobAddr), blobSize);

      if (account.isEmpty && password.isEmpty) return null;
      return StoredCredential(account: account, password: password);
    } catch (e) {
      // 只输出异常类型，绝不输出内容
      debugPrint('CredentialStore.read failed: ${e.runtimeType}');
      return null;
    } finally {
      if (namePtr != null) api.free(namePtr.cast());
      if (outPtr != null) api.free(outPtr);
      // CredReadW 返回的内存必须用 CredFree 释放
      if (cred != nullptr) api.credFree(cred);
    }
  }

  @override
  Future<bool> save(
    String target, {
    required String account,
    required String password,
  }) async {
    final api = _getApi();
    if (api == null) return false;

    var written = false;
    Pointer<Uint16>? namePtr;
    Pointer<Uint16>? userPtr;
    Pointer<Uint8>? blobPtr;
    Pointer<Uint8>? structPtr;
    try {
      namePtr = api.allocWide(target);
      userPtr = api.allocWide(account);
      blobPtr = api.allocBytes(Uint8List.fromList(utf8.encode(password)));
      final blobSize = utf8.encode(password).length;

      // 结构体由编译器按 x64 ABI 计算偏移；先整体清零再逐字段赋值。
      structPtr = api.malloc(sizeOf<_CredentialW>());
      structPtr
          .asTypedList(sizeOf<_CredentialW>())
          .fillRange(0, sizeOf<_CredentialW>(), 0);

      final cred = structPtr.cast<_CredentialW>().ref;
      cred.flags = 0;
      cred.type = _credTypeGeneric;
      cred.targetName = namePtr;
      cred.credentialBlobSize = blobSize;
      cred.credentialBlob = blobPtr;
      cred.persist = _credPersistLocalMachine;
      cred.attributeCount = 0;
      cred.userName = userPtr;

      // CredWriteW(&credential, flags)
      final ok = api.credWrite(structPtr, 0);
      written = ok != 0;
      if (!written) {
        debugPrint(
          'CredentialStore.save failed: CredWriteW err=${api.lastError()}',
        );
      }
    } catch (e) {
      debugPrint('CredentialStore.save failed: ${e.runtimeType}');
    } finally {
      if (namePtr != null) api.free(namePtr.cast());
      if (userPtr != null) api.free(userPtr.cast());
      if (blobPtr != null) api.free(blobPtr);
      if (structPtr != null) api.free(structPtr);
    }
    return written;
  }

  @override
  Future<void> delete(String target) async {
    final api = _getApi();
    if (api == null) return;

    Pointer<Uint16>? namePtr;
    try {
      namePtr = api.allocWide(target);
      // CredDeleteW(targetName, type, flags)；凭据不存在时返回失败，属正常
      final ok = api.credDelete(namePtr, _credTypeGeneric, 0);
      if (ok == 0) {
        debugPrint(
          'CredentialStore.delete no-op: CredDeleteW err=${api.lastError()}',
        );
      }
    } catch (e) {
      debugPrint('CredentialStore.delete failed: ${e.runtimeType}');
    } finally {
      if (namePtr != null) api.free(namePtr.cast());
    }
  }

  /// 读取 NUL 结尾的 UTF-16 串（逐单元越界安全，最多 [maxUnits]）。
  static String _readWide(Pointer<Uint16> p, {int maxUnits = 512}) {
    final codes = <int>[];
    for (var i = 0; i < maxUnits; i++) {
      final unit = (p + i).asTypedList(1)[0];
      if (unit == 0) break;
      codes.add(unit);
    }
    return String.fromCharCodes(codes);
  }

  static String _readUtf8(Pointer<Uint8> p, int size) =>
      utf8.decode(p.asTypedList(size), allowMalformed: true);
}

/* ---------------- CREDENTIALW（x64，偏移由 FFI 编译器计算） ---------------- */

final class _CredentialW extends Struct {
  @Uint32()
  external int flags;

  @Uint32()
  external int type;

  external Pointer<Uint16> targetName;

  external Pointer<Uint16> comment;

  /// FILETIME（两个 DWORD，8 字节）
  @Uint64()
  external int lastWritten;

  @Uint32()
  external int credentialBlobSize;

  external Pointer<Uint8> credentialBlob;

  @Uint32()
  external int persist;

  @Uint32()
  external int attributeCount;

  external Pointer<Uint8> attributes;

  external Pointer<Uint16> targetAlias;

  external Pointer<Uint16> userName;
}

/* ---------------- FFI 绑定 ---------------- */

typedef _CredWriteWNative = Int32 Function(Pointer<Uint8>, Uint32);
typedef _CredWriteWDart = int Function(Pointer<Uint8>, int);
typedef _CredReadWNative = Int32 Function(
  Pointer<Uint16>,
  Uint32,
  Uint32,
  Pointer<Pointer<Uint8>>,
);
typedef _CredReadWDart = int Function(
  Pointer<Uint16>,
  int,
  int,
  Pointer<Pointer<Uint8>>,
);
typedef _CredDeleteWNative = Int32 Function(Pointer<Uint16>, Uint32, Uint32);
typedef _CredDeleteWDart = int Function(Pointer<Uint16>, int, int);
typedef _CredFreeNative = Void Function(Pointer<Uint8>);
typedef _CredFreeDart = void Function(Pointer<Uint8>);
typedef _MallocNative = Pointer<Uint8> Function(IntPtr);
typedef _MallocDart = Pointer<Uint8> Function(int);
typedef _FreeNative = Void Function(Pointer<Uint8>);
typedef _FreeDart = void Function(Pointer<Uint8>);
typedef _GetLastErrorNative = Uint32 Function();
typedef _GetLastErrorDart = int Function();

class _CredApi {
  final _CredWriteWDart credWrite;
  final _CredReadWDart credRead;
  final _CredDeleteWDart credDelete;
  final _CredFreeDart credFree;
  final _MallocDart malloc;
  final _FreeDart free;
  final _GetLastErrorDart lastError;

  _CredApi(DynamicLibrary advapi32, DynamicLibrary crt, DynamicLibrary kernel32)
      : credWrite = advapi32
            .lookupFunction<_CredWriteWNative, _CredWriteWDart>('CredWriteW'),
        credRead =
            advapi32.lookupFunction<_CredReadWNative, _CredReadWDart>('CredReadW'),
        credDelete = advapi32
            .lookupFunction<_CredDeleteWNative, _CredDeleteWDart>('CredDeleteW'),
        credFree =
            advapi32.lookupFunction<_CredFreeNative, _CredFreeDart>('CredFree'),
        malloc = crt.lookupFunction<_MallocNative, _MallocDart>('malloc'),
        free = crt.lookupFunction<_FreeNative, _FreeDart>('free'),
        lastError = kernel32
            .lookupFunction<_GetLastErrorNative, _GetLastErrorDart>(
          'GetLastError',
        );

  /// 分配 NUL 结尾的 UTF-16 缓冲。
  Pointer<Uint16> allocWide(String value) {
    final units = value.codeUnits;
    final bytes = malloc((units.length + 1) * 2);
    final wide = bytes.cast<Uint16>().asTypedList(units.length + 1);
    wide.setRange(0, units.length, units);
    wide[units.length] = 0;
    return bytes.cast<Uint16>();
  }

  /// 分配字节缓冲（空数据也分配 1 字节，避免 0 长度指针）。
  Pointer<Uint8> allocBytes(Uint8List data) {
    final bytes = malloc(data.isEmpty ? 1 : data.length);
    if (data.isNotEmpty) {
      bytes.asTypedList(data.length).setRange(0, data.length, data);
    }
    return bytes;
  }
}
