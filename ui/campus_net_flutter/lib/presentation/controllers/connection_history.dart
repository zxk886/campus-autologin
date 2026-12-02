/// 一条连接事件（**仅 UI 层**的记录，不进入 core / data）。
///
/// 【设计说明】连接历史此前是页面里写死的示例数据（假数据）；
/// v2.6.3 起改为由 [AppController] 在真实的连接流程中追加事件：
/// - 连接成功 / 连接失败 / 主动断开 / 重新检测网络
/// 这样「空历史」「1 条」「多条」「跨天」四种状态都是**真实可达**的，
/// 且不引入任何后端依赖。
enum ConnectionEventKind {
  /// 认证成功并分配 IP
  success,

  /// 认证失败 / 连接错误
  failure,

  /// 主动断开
  disconnect,

  /// 手动重新检测网络
  recheck,
}

/// 连接事件记录。
class ConnectionEvent {
  final DateTime time;
  final ConnectionEventKind kind;
  final String detail;

  const ConnectionEvent({
    required this.time,
    required this.kind,
    required this.detail,
  });
}

/// 事件分组结果（今天 / 更早）。
typedef ConnectionEventGroups = ({
  List<ConnectionEvent> today,
  List<ConnectionEvent> earlier,
});

/// 按「今天 / 更早」拆分事件。
///
/// 【可测性抽取】原逻辑写在历史页 `build` 内，无法单测跨天分支；
/// 这里抽成**纯函数**（无任何 UI 变化），便于用固定 `now` 覆盖长时间记录场景。
ConnectionEventGroups splitByToday(
  List<ConnectionEvent> events, {
  DateTime? now,
}) {
  final ref = now ?? DateTime.now();
  bool isToday(ConnectionEvent e) =>
      e.time.year == ref.year && e.time.month == ref.month && e.time.day == ref.day;

  return (
    today: events.where(isToday).toList(),
    earlier: events.where((e) => !isToday(e)).toList(),
  );
}
