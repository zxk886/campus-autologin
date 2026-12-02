import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:window_manager/window_manager.dart';

import 'app/app.dart';
import 'app/close_behavior.dart';
import 'app/single_instance.dart';
import 'core/models/app_settings.dart';
import 'core/models/credential.dart';
import 'core/services/auto_connect_control_service.dart';
import 'core/services/autostart_service.dart';
import 'core/services/backend_config_service.dart';
import 'core/services/backend_history_source.dart';
import 'core/services/credential_authority_sync.dart';
import 'core/services/credential_purge_service.dart';
import 'core/services/backend_status_service.dart';
import 'core/services/connection_service.dart';
import 'core/services/credential_store.dart';
import 'core/services/log_service.dart';
import 'core/services/network_service.dart';
import 'core/services/settings_repository.dart';
import 'data/api/api_client.dart';
import 'data/api/api_endpoints.dart';
import 'data/services/file_settings_repository.dart';
import 'data/services/real_auto_connect_control_service.dart';
import 'data/services/real_autostart_service.dart';
import 'data/services/real_backend_config_service.dart';
import 'data/services/real_backend_status_service.dart';
import 'data/services/real_connection_service.dart';
import 'data/services/real_history_service.dart';
import 'data/services/real_credential_authority_sync.dart';
import 'data/services/real_credential_purge_service.dart';
import 'data/services/real_log_service.dart';
import 'data/services/real_network_service.dart';
import 'data/services/windows_credential_store.dart';
import 'presentation/controllers/app_controller.dart';
import 'presentation/shell/app_tray.dart';

void main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await windowManager.ensureInitialized();

  // 固定窗口：800×600，不可缩放
  const size = Size(800, 600);
  await windowManager.setMinimumSize(size);
  await windowManager.setMaximumSize(size);
  await windowManager.setSize(size);
  await windowManager.center();
  await windowManager.setTitle('Campus Link');
  await windowManager.setTitleBarStyle(
    TitleBarStyle.hidden,
    windowButtonVisibility: false,
  );
  await windowManager.setResizable(false);

  // 单实例保护：已有实例在运行时，唤起它的窗口并退出当前进程，
  // 避免「关闭 = 隐藏到托盘」导致进程堆积。
  final isPrimary = await SingleInstance.acquire(
    onSecondInstance: () async {
      await windowManager.show();
      await windowManager.focus();
    },
  );
  if (!isPrimary) {
    exit(0);
  }

  // ---- 设置持久化 ------------------------------------------------
  // 启动顺序：仓储 → load() → AppSettings → 注入 AppController → 恢复 UI。
  // 全部在窗口 show() **之前**完成：UI 首次显示拿到的就是最终设置，
  // 不会先显示默认值再跳变成保存值。
  final SettingsRepository settingsRepository = FileSettingsRepository();
  final AppSettings initialSettings = await settingsRepository.load();

  // 凭据：账号 / 学校来自 settings.json（非机密），**密码来自系统凭据库**
  // （Windows 凭据管理器，dart:ffi 直连，无第三方依赖）。
  // 任一缺失 → 视为「未记住登录」，降级为手动输入，不影响其它设置恢复。
  //
  // ⚠ **GAP-04 凭据完整性**：账号与口令必须来自**同一份**凭据。凭据库条目里
  //   账号为空时，**不许**拿 settings.json 里的账号去配它的口令 —— 那正好会拼出
  //   「新账号 + 旧口令」这一对（settings 的账号可能是用户新改的，口令还是旧的）。
  //   这种情况按"未记住登录"处理：让用户重新输入一次，界面绝不显示一个
  //   对不上号的"已记住"状态。
  final CredentialStore credentialStore = WindowsCredentialStore();
  Credential? initialCredential;
  if (initialSettings.account.trim().isNotEmpty) {
    final stored = await credentialStore.read(CredentialStore.loginTarget);
    if (stored != null &&
        stored.password.isNotEmpty &&
        stored.account.trim().isNotEmpty) {
      initialCredential = Credential(
        school: initialSettings.school,
        account: stored.account,
        password: stored.password,
        autoLogin: initialSettings.autoLogin,
      );
    }
  }

  // ---- 服务装配（Phase 1：Mock → 真实后端）------------------------------
  //
  // 后端 = `campus-autologin` 的本地 API（只绑 127.0.0.1，不发 CORS）。
  // 地址由 ApiClient **动态发现**（env → data/api.json → 同目录兜底），
  // 绝不硬编码端口；发现/连接失败时界面显示 Backend Unavailable 并有限重连。
  //
  // Mock 实现**保留在仓库里**（测试与预览用：test/ 与 data/services/mock_*.dart）。
  // ⚠ 必须把"exe 所在目录及其上一级"喂进发现器：发布形态下 UI 与后端不同目录、
  //   也没有人替用户设环境变量；无参构造会让"同目录/上一级兜底"永不生效
  //   （2026-10-05 发布审计发现的真实缺陷）。环境变量仍然优先。
  final ApiClient apiClient =
      ApiClient(extraRoots: defaultBackendRootCandidates());
  final BackendStatusService backendStatus = RealBackendStatusService(apiClient);
  // 后端生效配置（**只读**）：设置页用它展示真实值；后端刻意没有写入口。
  final BackendConfigService backendConfig = RealBackendConfigService(apiClient);
  // 认证（Phase 1B）：同一个实例既满足旧接口 ConnectionService，
  // 也提供 LoginApi（POST /api/login）—— 与状态/日志服务共用同一个 ApiClient。
  final RealConnectionService realConnection = RealConnectionService(apiClient);
  final ConnectionService connectionService = realConnection;
  final NetworkService networkService = RealNetworkService(backendStatus);
  final LogService logService = RealLogService(apiClient);
  // 连接台账（V4）：`GET /api/history`（只读、游标分页、最新在前）。
  // 历史页进页面加载一次 + 手动刷新 + 滚到底翻页 —— **不进**状态轮询。
  final BackendHistorySource historySource = RealHistoryService(apiClient);
  // 凭据清除（Clear credentials）：**唯一的破坏性子进程调用** ——
  // 跑后端 CLI 的同一份 `--purge-credentials`（不新增任何 HTTP 凭据端点），
  // 随后由控制器重读 `GET /api/config` 判定真伪。
  // 定位用同一套候选根（env / 应用目录 / 工作目录）+ 安装写下的解释器提示，
  // 不接受"随便一个 python"，也不硬编码开发机路径。
  final CredentialPurgeService credentialPurge = RealCredentialPurgeService();
  // GAP-1：认证前把用户输入的口令从"写入方"（Windows 凭据库，上一步刚写）
  // 刷进后端**权威位置**（config.json 的 DPAPI 密文）—— 调后端既有的
  // `--migrate-credential-authority`（非交互）。不写这一步，在"config 已有旧密文"
  // 的机器上，界面改的密码**不会生效**（后端仍读 config 里的旧口令）。
  final CredentialAuthoritySync credentialAuthoritySync = RealCredentialAuthoritySync();
  // 自动连接控制（v1.1 GAP-01/GAP-02）：把三处"自动连接"开关接到**真实守望**。
  // 启停用后端既有命令 `--watch` / `--watch-stop`（新增零 HTTP 端点、零守望核心
  // 改动），并用同一个 BackendStatusService 回读 `watch.watch_running` 确认结果
  // —— "命令执行成功"不等于"守望在跑"。
  final AutoConnectControlService autoConnectControl =
      RealAutoConnectControlService(statusService: backendStatus);
  // 开机自启（v1.1 GAP-05）：**真实**控制 —— 直接建/删 `schtasks` 的 ONLOGON
  // 计划任务（与 `scripts\安装.bat` / `卸载.bat` 同一套已验证机制），
  // 改完用 `GET /api/status` 的 `service.autostart_*` 回读真实状态确认。
  // 不新增 HTTP 端点、不改后端一行代码。
  final AutostartService autostartService =
      RealAutostartService(statusService: backendStatus);

  // 全局状态控制器在 main 中创建：**退出生命周期**需要同步 flush 挂起的
  // 防抖设置（`AppController.flushSettingsSync`），所有权因此放在装配层。
  final controller = AppController(
    connectionService: connectionService,
    networkService: networkService,
    logService: logService,
    autostartService: autostartService,
    settingsRepository: settingsRepository,
    credentialStore: credentialStore,
    backendStatus: backendStatus,
    loginApi: realConnection,
    backendConfig: backendConfig,
    historySource: historySource,
    credentialPurge: credentialPurge,
    credentialAuthoritySync: credentialAuthoritySync,
    autoConnectControl: autoConnectControl,
    initialSettings: initialSettings,
    initialCredential: initialCredential,
  );

  // 真实后端同步：浅探测（秒回，先把界面画出来）→ 后台深探测 → 定时浅探测。
  // 后端没起时这里只记一次"Backend Unavailable"，界面不会卡在 Loading。
  await controller.startBackendSync();

  // 关闭窗口 → 先同步落盘，再按用户设置「隐藏到托盘」或「直接退出」
  windowManager.addListener(_WindowCloseListener(controller));
  await windowManager.setPreventClose(true);

  // 初始化系统托盘（图标需落盘为真实文件路径）
  final iconPath = await _materializeTrayIcon();
  await appTray.init(iconPath);

  await windowManager.show();
  await windowManager.focus();

  runApp(AppRoot(controller: controller));
}

/// 将打包的图标资源写入**固定**临时路径，供 tray_manager 使用。
///
/// 【清理】原实现用 `Directory.systemTemp.createTempSync('campus_link')`
/// 每次启动新建一个**随机**临时目录且从不回收（实测一天累积 **81 个**
/// `%TEMP%\campus_link*` 目录）。改为固定目录
/// `%TEMP%\campus_link\tray_icon.ico`：只创建一次，之后每次覆盖写入，
/// 不再产生新目录。
Future<String> _materializeTrayIcon() async {
  final data = await rootBundle.load('assets/tray_icon.ico');
  final bytes = data.buffer.asUint8List(data.offsetInBytes, data.lengthInBytes);
  final dir = Directory(
    '${Directory.systemTemp.path}${Platform.pathSeparator}campus_link',
  );
  if (!await dir.exists()) {
    await dir.create(recursive: true);
  }
  final file = File('${dir.path}${Platform.pathSeparator}tray_icon.ico');
  await file.writeAsBytes(bytes, flush: true);
  return file.path;
}

/// 拦截窗口关闭：先把挂起的设置**同步落盘**，再决定「最小化到托盘」或「直接退出」。
///
/// 首次关闭时先请 UI 层弹出一次性说明（窗口保持可见），
/// 用户确认后再隐藏到托盘。
class _WindowCloseListener extends WindowListener {
  _WindowCloseListener(this.controller);

  final AppController controller;

  /// 窗口失焦 = 安全点：把挂起的防抖设置立刻落盘。
  ///
  /// 托盘菜单的「退出」不会走 [onWindowClose]（它会先关掉 `preventClose`），
  /// 但用户去点托盘菜单时窗口必然先失焦 → 这里兜住那一次改动。
  @override
  void onWindowBlur() => controller.flushSettingsSync();

  @override
  void onWindowClose() async {
    // 退出 / 隐藏前同步落盘：即使刚拖完滑杆（< 防抖窗口）也不丢最后一次设置
    controller.flushSettingsSync();

    final behavior = CloseBehavior.instance;

    // 用户选择「直接退出」
    if (!behavior.toTray) {
      await windowManager.destroy();
      return;
    }

    // 首次关闭：展示一次性说明
    if (!behavior.tipShown) {
      behavior.requestTip();
      await windowManager.show();
      await windowManager.focus();
      // 兜底（Fix #6）：若 UI 未能接管（窗口尚未挂载等极端情况），
      // 700ms 后直接隐藏，保证「点 X 一定有结果」，不会出现卡住不响应。
      // UI 正常接管时会在下一帧 `dismissTip()`（tipShown = true），此处自动跳过。
      Future.delayed(const Duration(milliseconds: 700), () {
        if (!behavior.tipShown) windowManager.hide();
      });
      return;
    }

    await windowManager.hide();
  }
}
