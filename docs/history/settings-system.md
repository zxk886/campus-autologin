> ⚠️ **历史档案（2026-10-03 归档）**：本文记录的是**写成当日**的状态与决策，**不再维护**，后续代码已多次变更。
> 现行文档与完整索引见 [`docs/README.md`](../README.md)。
> 文中若出现 `ui.py`、`验收证据/harness/`、`src/ui_contract.py` 等路径，属搬移前的旧布局。

# 统一配置系统（Phase 3）

> 日期：2026-10-02
> 新增：`src/core/settings.py`（464 行）
> 新增验收：`tests/harness/settings_unit.py`（52 项）
> 门禁：`static_audit` 新增 2 条断言（18 → 20）
> 结果：`gate.py --full` **10/10 步通过，334 项断言全绿**

---

## 一、动刀前的问题

同一个配置值散落在**四个地方**，谁想要就自己写死：

| 位置 | 例子 | 谁能改 |
|---|---|---|
| `core/constants.py` | `PORTAL_BASE` / `WATCH_INTERVAL` | 改代码 |
| `data/config.json` | `source_ip` / `username` | 手改文件 |
| 环境变量 | `CAMPUS_AUTOLOGIN_ROOT` | 启动前设 |
| CLI 参数 | `--interval=N` | 敲命令 |

于是「守望间隔到底是几秒」这件事，**答案取决于你问的是哪个模块**。
更麻烦的是 `os.environ.get` 散落在 `constants.py` 和 `servicectl.py` 三处，
各自读各自的字段 —— 环境变量这一层名义上存在，实际上是「哪都能读、哪都不管」。

这不是配置，是四处各自为政的巧合。

---

## 二、动刀后的唯一规则

```
优先级（从高到低）：

    ① CLI 参数        --interval=8  --portal-url=…  --log-level=…
    ② 环境变量        CAMPUS_WATCH_INTERVAL=8  CAMPUS_PORTAL_URL=…
    ③ config.json     {"settings": {"watch": {"interval": 8}}}
    ④ 默认值          core/constants.py 里的字面量
```

### 五个受管配置项

| 键 | 类型 | ① CLI | ② 环境变量 | ④ 默认值出处 | 消费点 |
|---|---|---|---|---|---|
| `portal.url` | str | `--portal-url=` | `CAMPUS_PORTAL_URL` | `constants.PORTAL_BASE` | `portal/probe.py::resolve_portal` 兜底地址 |
| `watch.interval` | int | `--interval=` | `CAMPUS_WATCH_INTERVAL` | `constants.WATCH_INTERVAL` | `cli/main.py` → `do_watch`；`service/winservice.py::default_worker` |
| `log.level` | str | `--log-level=` | `CAMPUS_LOG_LEVEL` | `constants.LOG_LEVEL` | `core/logio.py::log` / `svc_log` |
| `database.path` | str | `--database-path=` | `CAMPUS_DATABASE_PATH` | `sqlite_store.DB_NAME` | `database/sqlite_store.py::db_path` |
| `service.enabled` | bool | `--service=0/1` | `CAMPUS_SERVICE_ENABLED` | `constants.SERVICE_ENABLED` | `service/servicectl.py::install` |

**默认值仍然住在 `core/constants.py`** —— 一个字没删、没改语义。
`constants.py` 从「配置本体」降级为「**默认值宿主**」，
`settings.py` 只负责四层之间的裁决。

### config.json 的两种写法

手写配置时哪种顺手用哪种，解析器都认：

```jsonc
{ "settings": { "watch": { "interval": 30 }, "log": { "level": "warn" } } }   // 嵌套
{ "settings": { "watch.interval": 30, "log.level": "warn" } }                // 扁平
```

嵌套优先，扁平兜底。**与凭据字段（`username` / `password_dpapi`）完全隔离** ——
`settings` 节里不出现任何敏感信息，`--purge-credentials` 的清理范围也不涉及它。

---

## 三、三条硬约束（都是踩过才知道的）

### 约束① 默认值必须「调用时」从 `constants` 读

`settings.py` 一律写 `getattr(_C, "WATCH_INTERVAL")`，**绝不在 import 期固化成字面量**。

理由：验收沙箱靠 `A.WATCH_INTERVAL = 0` 这种**给模块属性赋值**的方式改参数
（`autologin.py::_FacadeModule.__setattr__` 会广播到所有拥有该名字的模块）。
如果 settings 在 import 时把 `5` 抄成自己的字面量，全仓几十个验收用例会
**静默失效** —— 测的是默认值，测不到被改过的值，而且不会报任何错。

验收钉死这一点（T4 组 4 项）：改 `constants.WATCH_INTERVAL = 77` 之后
`get_setting("watch.interval")` 必须立刻返回 77。

### 约束② `config.json` 由 settings 自己读，不 import `database.config`

两个原因：

1. `core` 是最底层，`database` 在它上面 —— `static_audit` 的
   `core_no_upward_import` 断言会拦。
2. 凭据解析（DPAPI 解密）在 `database.config`，配置中枢不需要口令。
   少一层依赖，也少一处「取个配置顺带触发了一次口令解密」的隐式开销。

### 约束③ 任何非法值一律降级 + 记 warning，**绝不抛异常**

配错了 `CAMPUS_WATCH_INTERVAL=abc`，正确表现是：

```
watch.interval = 5
  来源：默认值
  ⚠ 解析失败并已降级的项：
    · watch.interval：CAMPUS_WATCH_INTERVAL='abc' 不是整数（已回退到下一优先级）
```

而不是**守望起不来、校园网登不上**。这与 `sqlite_store` 的
「坏库降级纯 JSON，绝不让库坏了登不上」是同一条底线。

降级是**逐层**的，不会整条链作废：
`--interval=abc`（① 非法）→ 仍会取 ② 的值 → ② 也非法才取 ③ → 最后才取 ④。

---

## 四、迁移清单（逐个模块，全部保持兼容）

| 文件 | 改动 | 默认行为变化 |
|---|---|---|
| `core/constants.py` | 新增 `LOG_LEVEL` / `SERVICE_ENABLED` 两个默认值；`PORTAL_BASE` / `WATCH_INTERVAL` 加注「这是默认值不是配置本体」；`USAGE` 补配置章节与 `--settings` | 无 |
| `core/logio.py` | `log()` / `svc_log()` 新增可选 `level="info"` | **无**（既有调用点全是单参或 `echo=`，默认 `info` 等于改造前） |
| `portal/probe.py` | `resolve_portal` 兜底地址改走 `settings.portal_base()` | 无（默认即 `PORTAL_BASE`） |
| `database/sqlite_store.py` | `db_path()` 支持 `database.path`（绝对路径直接用，相对按 `BASE_DIR` 解析） | 无（未配 = `os.path.join(BASE_DIR, DB_NAME)`，逐字相同） |
| `database/repository.py` | `_db_path` 补注：显式传 `base_dir` 时**不采纳**配置 | 无 |
| `service/servicectl.py` | `install()` 前置 `service.enabled` 闸门；三处 `os.environ.get` 收口到 settings | 无（默认 `True`，闸门放行） |
| `service/winservice.py` | `default_worker` 间隔走配置 | 无 |
| `cli/main.py` | `main()` 开头 `apply_cli(argv)`；`--watch` 间隔改走配置；新增 `--settings` | 无（`--interval=N` 语义逐字保留，含 `abc` 静默回落） |
| `autologin.py` | 门面再导出 settings 全部公共名 + `cmd_settings` | 无 |

**`--watch --interval=13` 仍然把 13 传下去**，`--interval=abc` 仍然静默回落 5 而不是报错退出 ——
CLI 行为一字未改（T5.4-T5.7b 逐条钉死）。

---

## 五、发现并修掉的两个真实缺陷

### 缺陷① 转发层绑定函数对象，验收桩打不到（Phase 2 同一个坑，第二次踩）

最初写的是：

```python
from core.settings import database_path        # ❌ import 期把函数绑死
...
configured = database_path()
```

门面 `A.database_path = <桩>` 的广播只写进**模块字典里已有这个名字**的模块，
而 `sqlite_store` 的键是绑死的函数对象 —— 桩打不进去，测试会假绿。

**修正**：消费侧一律 `from core import settings as _S` + 调用时取属性：

```python
from core import settings as _S
...
configured = _S.database_path()               # ✅ 调用时解析
```

已统一改造 5 个消费点：`logio` / `probe` / `sqlite_store` / `servicectl` /
`cli.main` / `winservice`。

> 这条已经写进项目记忆。**凡是新增转发层，被 harness 打过桩的名字必须动态解析。**

### 缺陷② 门禁按行号设白名单，行号一漂就静默失效

第一版 `no_env_read_outside_settings` 白名单写的是 `("core/constants.py", 90)`。
我在 `constants.py` 上方插了 11 行注释，行号漂到 92，门禁立刻误红。

**修正**：改成**按内容判定** —— 那一行同时含 `os.environ` 与 `CAMPUS_AUTOLOGIN_ROOT` 才放行。
与 Phase 1 的 `PKG_DIRS` 漏 `application` 是同一类错误：
**按位置（行号/清单项）建立的门禁，会在文件一改就悄悄失效。**

---

## 六、新增的两条门禁

### `no_env_read_outside_settings`

AST 扫描全部生产 `.py`，`os.environ` / `os.getenv` 的**读取**只许出现在
`core/settings.py` 一处。

两个白名单例外，都有硬理由：

1. **`core/constants.py` 读 `CAMPUS_AUTOLOGIN_ROOT`** —— 引导变量。
   它决定 `BASE_DIR`，`BASE_DIR` 决定 `config.json` 在哪；
   让「读配置文件」反过来依赖它就是循环依赖。
2. **`service/winservice.py` 的 `os.environ[...] =`** —— 那是**写入**不是读取，
   且必须发生在 import 任何 `core.*` 之前（`core.constants` 在 import 期就靠它
   定位 `data/`），那一刻 `core.settings` 根本还没被 import。
   门禁用 AST 的 `Store` 上下文精确区分读写。

### `settings_gateway_complete`

核对 `core/settings.py` 自身：五键齐备、五键表每项都有 `env`/`flag`/`const`、
模块级四个入口函数齐、`Settings` 类六个方法齐。

---

## 七、验收：settings_unit 52 项

| 组 | 项数 | 验什么 |
|---|---|---|
| **T1 四级优先级** | 9 | 逐键逐层；扁平/嵌套等价；高层非法时**只降这一层**；降级留可读 warning |
| **T2 值与来源同源** | 4 | `get()` 与 `source()` 的**二元组**整体正确（只对一个就可能放过"分家"）；`explain()` 字段齐；未受管键明确报错 |
| **T3 归一与容错** | 11 | `8.0`/`" 8 "` 归一；5 种非法 int、7 种真值、7 种假值；level 大小写；坏 JSON / `settings` 不是 dict / 项不是 dict / 文件不存在 |
| **T4 打桩兼容** | 4 | 改 `constants` 三个默认值后 settings 立刻跟着变；被改过的默认值不反咬高层覆盖 |
| **T5 各层已迁移** | 15 | 五项**真的接上了**（改配置 → 行为跟着变）；`--interval` 四种形态的 CLI 语义；`log.level` 三档过滤；`database.path` 相对/绝对；`service.enabled` 双向 |
| **T6 CLI 与契约** | 6 | `--settings` rc=0 且零副作用；契约 `SETTINGS_KEYS` / `LOG_LEVELS` / `SETTINGS_SOURCES` / `SETTINGS_FIELDS` 与实现逐值一致 |
| **T7 副作用与不抛** | 2 | 五项全配成非法值不抛异常；只读全程未写生产文件 |

### 一个测试侧的坑（也记下来）

`SB.load()` 会把本项目模块从 `sys.modules` 整族清掉再从沙箱副本重导，
所以**沙箱代码读的是沙箱那份 `core.settings`**，不是测试文件顶部 import 的生产那份。

往单例注入覆盖层必须用 `sys.modules["core.settings"]`，
否则注入到了一个「没有任何生产代码会读的对象」上 —— **测试会假绿**。

---

## 八、验证证据

### gate 全套

```
网关小结：10/10 步通过
  unit_core      OK   80 项    watch_unit   OK   22 项
  db_unit        OK   54 项    service_unit OK   50 项
  health_unit    OK   34 项    static_audit OK   20/20 断言
  readonly_probe OK   7 通过 0 失败 2 环境不适用（生产文件差异：无）
  status_unit    OK   20 项    settings_unit OK  52 项
  atomic_repro   OK
```

合计 **334 项断言**（Phase 2 是 283 项，+51）。

### 真机四级链实测

```
$ python src/autologin.py --settings
 watch.interval    = 5
                   来源：默认值

$ python src/autologin.py --settings --interval=22 --log-level=warn
 watch.interval    = 22
                   来源：命令行

$ CAMPUS_WATCH_INTERVAL=99 python src/autologin.py --settings
 watch.interval    = 99
                   来源：环境变量

$ CAMPUS_WATCH_INTERVAL=abc python src/autologin.py --settings
 watch.interval    = 5
                   来源：默认值
 ⚠ 解析失败并已降级的项：
   · watch.interval：CAMPUS_WATCH_INTERVAL='abc' 不是整数（已回退到下一优先级）
```

`--check` 仍 rc=0，认证链路未受影响。

---

## 九、UI 契约同步

`ui/contract.py` 新增（**纯声明，零实现**）：

- `Backend.settings_snapshot()` —— 设置页的唯一取数入口
- `SETTINGS_KEYS` / `SETTINGS_SOURCES` / `SETTINGS_FIELDS` / `LOG_LEVELS`

`static_audit` 的 `CONTRACT_METHOD_MAP` 已补 `settings_snapshot → settings_explain`，
契约值与实现逐值核对由 static_audit + status/settings 两套件双向覆盖。

设置页要**同时显示 `value` 和 `source`** —— 只显示值的话，
用户改了配置却不生效、界面上还写着旧值，根本看不出是哪一层压住了哪一层。

---

## 十、遗留问题

| 级别 | 项 | 说明 |
|---|---|---|
| — | **`config.json` 的 `settings` 节无写入口** | 本阶段只做读。写配置仍走 `save_conf()` 手改文件。CLI 加 `--set` 开关或界面设置页落地时再补 |
| — | **`log.level=debug` 无 debug 级调用点** | 过滤机制已就位且验过，但生产代码还没有 `level="debug"` 的日志点。加日志时用上即可 |
| — | **`service.enabled` 只拦安装** | `start()` / `uninstall()` 未拦。已装的服务不受该配置影响（符合"关掉只防新装"的语义） |
| R3 | `drift_status()` 未接状态面板 | Phase 2 遗留 |
| R3 | `export_state()` 未接 CLI 开关 | Phase 2 遗留 |
| **P0** | 计划任务仍指向已删除的 `autologin.py` | 开机不会自动认证，需管理员重装 |
| **P0/P2** | `watch.pid` 残留污染状态页 | — |

---

## 十一、给下一阶段的建议

1. **配置写入口**（`--set key=value` 或界面设置页）会让这套系统闭环：
   现在能读能覆盖，但改 `config.json` 还得手敲 JSON。
2. **`log.level=debug` 的实际用点**建议加在 `watch_manager` 的每轮决策上 ——
   「这轮为什么没触发认证」是当前最难自查的问题，而它每轮都在做决策。
3. **Phase 4 若做 WebView2 界面**，`settings_snapshot` 已经是现成的对接契约，
   加上写入口就能直接做设置页，不需要再动后端。
