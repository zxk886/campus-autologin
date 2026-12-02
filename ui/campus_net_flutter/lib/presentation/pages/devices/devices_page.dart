import 'dart:io';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../app/navigation/app_navigation.dart';
import '../../../design/spacing.dart';
import '../../../design/typography.dart';
import '../../controllers/app_controller.dart';
import '../../controllers/network_ui_state.dart';
import '../../widgets/composition_shift.dart';
import '../../widgets/info_group.dart';

/// 网络信息页（Devices）。
///
/// 【v2.6.3】去掉了全部写死示例值（Windows 11 / 假 MAC / 假 DNS / 假信号强度）。
/// 【Phase 3】把**后端真正拥有**的字段接上真实数据：
///
/// | 字段 | 来源 | 说明 |
/// |---|---|---|
/// | 状态 / 本机 IP / 延迟 / 最近连接 | `AppController`（`/api/status` + 客户端实测） | 真实 |
/// | SSID / WiFi / 网关 / DNS | `/api/status` 的 `network.*` | 真实；浅探测下后端给占位串（`未检测`/`未测`）→ 界面显示「暂未获取」，**不编造** |
/// | 电脑名 | `Platform.localHostname` | 真实（本机自己知道，零网络依赖） |
/// | 公网 IP / MAC / 网卡型号 | **无人拥有** | 后端不提供公网 IP；MAC/网卡型号需要平台耦合的系统调用 → 一律「暂未获取」，并用副标题说明原因 |
class DevicesPage extends StatelessWidget {
  const DevicesPage({super.key});

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<AppController>();
    final scheme = Theme.of(context).colorScheme;
    final shift = CompositionShift.offsetFor(controller.background.alignment.x);
    final ui = NetworkUiStateResolver.resolve(
      controller.status,
      isDetecting: controller.isDetecting,
    );

    Widget value(String? text) => Text(
          _hasValue(text) ? text!.trim() : '暂未获取',
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: AppTypography.mono(
            size: AppTypography.label,
            color: scheme.onSurface.withValues(alpha: 0.85),
          ),
        );

    Widget row(String title, String? text, {String? note}) => ListTile(
          title: Text(title),
          subtitle: note == null
              ? null
              : Text(
                  note,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    fontSize: AppTypography.caption,
                    color: scheme.onSurface.withValues(alpha: 0.6),
                  ),
                ),
          trailing: value(text),
        );

    /// 一行"标题 + **长文本**"：文本放 subtitle（那里有宽度约束 + 省略号）。
    ///
    /// ⚠ 长文本**不能**放 `trailing`：`ListTile.trailing` 拿到的是无界宽度，
    /// 一句中文诊断（几十个字符）会把 ListTile 的 performLayout 直接打断
    /// （实测：`Failed assertion: 'hasSize'`，整页渲染失败）。
    Widget longRow(String title, String? text, {String? note}) {
      final empty = !_hasValue(text);
      return ListTile(
        title: Text(title),
        subtitle: Text(
          empty ? (note == null ? '暂未获取' : '暂未获取 · $note') : text!.trim(),
          maxLines: 2,
          overflow: TextOverflow.ellipsis,
          style: TextStyle(
            fontSize: AppTypography.caption,
            color: scheme.onSurface.withValues(alpha: empty ? 0.5 : 0.75),
          ),
        ),
      );
    }

    return Scaffold(
      backgroundColor: Colors.transparent,
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 520),
          child: ListView(
            padding: EdgeInsets.only(
              // Composition Zones：内容视觉中心按焦点位置微偏（±24px）
              left: AppSpacing.xl + shift,
              right: AppSpacing.xl - shift,
              top: AppSpacing.xl,
              bottom: AppSpacing.xl,
            ),
            children: [
              Text(
                pageTitles[AppPage.devices]!,
                style: TextStyle(
                  fontSize: AppTypography.pageTitle,
                  fontWeight: FontWeight.w600,
                  color: scheme.onSurface,
                ),
              ),
              const SizedBox(height: AppSpacing.xl),

              /* ---------- 当前网络（全部来自 /api/status） ---------- */
              InfoGroup(
                title: '当前网络',
                children: [
                  row('状态', ui.trayLabel),
                  // v1.1 GAP-12：后端网络体检的现场说明（`network.detail`）。
                  // 浅探测（本轮没体检）为空串 → 走既有空值规则显示「暂未获取」，
                  // **不编造**一句"正常"。
                  longRow(
                    '诊断细节',
                    controller.detail,
                    note: '来自后端网络体检（浅探测本轮不体检）',
                  ),
                  row('SSID', controller.ssid),
                  row('WiFi', controller.wifiText),
                  row('本机 IP', controller.ip),
                  row(
                    '公网 IP',
                    null,
                    note: '后端不提供该字段（不猜测、不引第三方服务）',
                  ),
                  row('网关', controller.gateway),
                  row('DNS', controller.dns),
                  row(
                    '延迟',
                    controller.latency > 0 ? '${controller.latency} ms' : null,
                    note: '客户端实测的一次本地 HTTP 往返',
                  ),
                  row('最近连接', _formatTime(controller.lastConnectedAt)),
                ],
              ),
              const SizedBox(height: AppSpacing.lg),

              /* ---------- 本机（本机可自证 / 其余明确不可得） ---------- */
              InfoGroup(
                title: '本机',
                children: [
                  row('电脑名', _localHostname(), note: '取自本机系统信息'),
                  row(
                    'MAC 地址',
                    null,
                    note: '需要平台耦合的系统调用，本轮不引入（不给占位假值）',
                  ),
                  Padding(
                    padding: const EdgeInsets.symmetric(
                      horizontal: AppSpacing.lg,
                      vertical: AppSpacing.lg,
                    ),
                    child: Text(
                      '网卡型号、信道、信号强度等信息当前没有数据来源；'
                      '需要读取系统网络接口后才能显示，这里不做占位假值。',
                      style: TextStyle(
                        fontSize: AppTypography.caption,
                        height: 1.5,
                        color: scheme.onSurface.withValues(alpha: 0.6),
                      ),
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }

  /// 本机电脑名（零依赖：`dart:io` 的 `Platform.localHostname`）。
  ///
  /// 取不到就返回 null → 界面显示「暂未获取」（不编造名称）。
  String? _localHostname() {
    try {
      final name = Platform.localHostname.trim();
      return name.isEmpty ? null : name;
    } catch (_) {
      return null;
    }
  }

  /// 是否有有效值。
  ///
  /// 需要把三类"其实没有值"的表达都当作空：
  /// - 控制器里 `ip` / `publicIp` 未连接时的英文占位 `Not available`；
  /// - 后端浅探测给的**内部占位串** `未检测` / `未测`（那是后端的字眼，不是值）；
  /// - `—` / `-` / 空串。
  bool _hasValue(String? v) {
    if (v == null) return false;
    final s = v.trim();
    if (s.isEmpty) return false;
    if (s == 'Not available' || s == '—' || s == '-') return false;
    if (s == '未检测' || s == '未测' || s == '无') return false;
    return true;
  }

  /// 最近连接时间：今天 → HH:mm，否则 MM-DD HH:mm；无记录返回 null。
  String? _formatTime(DateTime? time) {
    if (time == null) return null;
    String p(int n) => n.toString().padLeft(2, '0');
    final now = DateTime.now();
    final hm = '${p(time.hour)}:${p(time.minute)}';
    final sameDay = time.year == now.year &&
        time.month == now.month &&
        time.day == now.day;
    return sameDay ? hm : '${p(time.month)}-${p(time.day)} $hm';
  }
}
