# 后端发现稳定性 · 隔离 Release Smoke

> 2026-10-06 新增。回答一个问题：**"界面有时候找不到 Backend"到底是哪一类故障？**
> 定位记录与结论见 `docs/discovery-stability-2026-10-06.md`。

## 三个文件

| 文件 | 角色 |
|---|---|
| `backend_runner.py` | **后端半边**：在隔离 root 里跑**真实**的 `api.server.serve_forever`，并在 `ApiServer.start` / `claim_discovery` / `write_json_atomic` 三处打**纳秒级时序埋点**（只在本进程内包一层，不改生产文件） |
| `discovery_smoke.py` | **编排器**：跑 7 个发现场景 + 4 个专项测试，逐次记录可诊断事实 |
| `metrics.py` | **指标**：从 `rows.jsonl` 算出任务书要求的四个成功率与延迟分布 |

UI 半边在**另一个仓库**：
`<UI 仓库>/tool/discovery_probe.dart`（用**真实** `ApiClient` / `ApiEndpointLocator` 驱动）
与 `<UI 仓库>/tool/discovery_selftest.dart`（25 项纯 Dart 自检）。

## 用法

```bash
# 全量（约 13 分钟；n=20 → 命令名称里的 100+ 次）
.venv\Scripts\python.exe -B tests\discovery\discovery_smoke.py \
    --backend <后端仓> --ui <UI 仓> --n 20 \
    --out evidence\discovery-stability

# 只看某几个场景（调试用）
.venv\Scripts\python.exe -B tests\discovery\discovery_smoke.py \
    --backend <后端仓> --ui <UI 仓> --n 3 --only S1,T4

# 指标
.venv\Scripts\python.exe -B tests\discovery\metrics.py evidence\discovery-stability

# 走验收网关（可选步，缺 UI 仓 / 缺 Dart SDK 时**报失败而不是跳过**）
.venv\Scripts\python.exe -B tests\harness\gate.py --full --discovery
```

## 场景表

| 编号 | 场景 | 次数 | 断言什么 |
|---|---|---|---|
| S1 | Cold Start（空 root，两边一起起） | n | 冷启动最终必须 100% 发现 |
| S2 | Warm Start（上次遗留的**指向死端口**的 api.json + 残留 `.tmp`） | n | 陈旧发现文件不能挡住新实例 |
| S3 | Backend Restart（A 硬杀 → 文件变陈旧 → B 起） | n | 换端口后必须重新发现并连上 |
| S4 | UI First / Backend Later（**真退避 0/15/30/60 s**） | n | 后端晚起时 UI 最终必须自己恢复 |
| S5 | Backend First / UI Later | n | 后端已在跑时必须 100% 发现 |
| S6 | Windows Login / Task Startup（cwd=System32、无 `CAMPUS_*` 环境变量、src 副本） | n | **不许依赖 cwd**，也不许往 System32 写东西 |
| S7 | UI First（**短启动窗口** = 修复目标形态） | n | 与 S4 对比量化首屏恢复延迟 |
| T1 | `bind/listen` ↔ `api.json` publish **时序** | n | 必须是"先 bind 再发布"（反过来就有竞态） |
| T2 | api.json **并发读×写** | 100 轮 | 读方不许读到半截/被拒 |
| T3 | 只读 `data/`（等价 Program Files 未授权） | 1 | 失败必须**看得见**，且 UI 诊断不能指错方向 |
| T4 | 重复后端 / 发现文件所有权 | n | 不许出现第二个后端；旧端口被**别人**占时不许永久卡死 |

## 安全边界

- 全程在 `%TEMP%\ca_discovery_smoke\` 的临时 root 里跑，**绝不触碰**生产 `data/`、
  生产计划任务、凭据库；
- 只起 localhost API，**不发任何校园门户请求、不做认证**；
- `T3` 会在临时目录上临时加一条 `icacls` 拒绝写权限，结束时**撤销并删目录**。

## ⚠ 踩过的坑（写用例时别再踩）

1. **停止信号文件必须每次唯一**。复用同名会让下一次启动立刻看到上一轮的停止信号 →
   `api.json` 一闪而过，被误读成"D7 启动竞态"。
2. **`wait_ready` 必须带 `not_before`**。Warm/Stale 场景下 root 里本来就有陈旧
   `api.json`，只按"文件存在"判定会立刻返回**旧实例**的端口 → 把"没就绪"误报成就绪。
3. **T1 的判据不能用 `write_done`**。`write_done` 是写线程自己回填的时间戳，可能
   在观察线程已经看到文件之后才记上（跨线程调度）→ 会误报"发布早于写入"。
   用 `write_enter`。
4. **`dart run` 偶发"起来了但没有 attempt"**（沙箱资源竞争，与项目无关）。
   探针空结果要**自动重试并记账**，否则统计里会掺假失败。
5. **本机对被关闭的回环端口，连接有时表现为超时而不是拒绝** → D5/D6 的判定必须
   同时覆盖 `ApiConnectionError` 与 `ApiTimeoutError`。
6. **Windows 文件时间戳有系统时钟粒度**：同一进程里"先建客户端、后写文件"，
   读回的 mtime 仍可能早于客户端创建时刻 → 陈旧判定必须留容差（本仓用 2 s）。
