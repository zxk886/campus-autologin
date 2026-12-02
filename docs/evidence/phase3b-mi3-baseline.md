# Phase 3-B · MI-3 基线 + 凭据残留状态（Before MI-3）

```text
生成时间:   2026-10-07（MI-3 Step 0，动 MI-3.2 代码之前）
性质:       冻结检查记录 + 凭据状态快照 + 实现落点。**Step 0 阶段未修改任何代码**。
⚠ 执行时不得引用本文的历史值代替实测（同 MI-4A / MI-2 基线约定）。
```

---

## 1. Step 0 冻结检查

| 项 | 值 |
|---|---|
| Backend HEAD（Step 0 开始时） | `2700dcd` fix(credentials): remove legacy plaintext password usage |
| Backend HEAD（MI-3 收口时） | `8fa3389` fix(credentials): cleanup legacy credential residue |
| UI HEAD | `c91a0699…`（**未变**）· `git diff --stat -- lib` = **空**（Flutter lib/ 零变化）✓ |
| `src/api` / `src/ui` | 相对 HEAD `git diff --stat` = **空**（API / 契约零变化）✓ |
| `API_CONTRACT_VERSION` | `1`（未变）✓ |
| 并行改动 | step 0 期间 HEAD 从 `2700dcd` 前进到 **`e3c4138`（MI-3.1 已提交）**；工作区另有 purge.py（MI-3.3）与 db_unit.py（M3-A*/B* 用例）的未提交改动 |

**gate 基线（`--full --discovery`）**

```text
命令: .venv\Scripts\python.exe -B tests\harness\gate.py --full --discovery
      （PYTHONIOENCODING=utf-8；见 MI-4A 基线的环境注记）
结果: 网关小结 14/14 步通过   rc=0   746.6s
重点: unit_core 137/137 · db_unit 130/130（当时；收口时 139/139）· service_unit 67/67 ·
      api_unit 85/85 · settings_unit 69/69 · static_audit 29/29 · discovery_smoke OK
      （readonly_probe：7 通过 + 2「环境不适用」= R3.1/R3.2 验证码取图 0 字节，网络环境相关）
```

---

## 2. 凭据残留状态快照（**只报键名/长度，不打印任何凭据值**）

```text
① data/config.json
   username            str(len=11)
   password_dpapi      str(len=308)      ← 唯一有效口令来源（用户作用域）
   source_ip           str(len=0)
   password_dpapi_machine : 无            ← 本机当前没有机器作用域副本
   legacy 明文 password   : 无            ← MI-2 Commit C 之后即使有也不参与认证

② 备份
   config.json.bak                     : 不存在（正常保存后会出现）
   config.json.bak-20261004-120253     : **存在**（派生备份；MI-3.3 的处置对象）
   state.json / state.json.bak         : 只有 state.json（**一律不碰**）

③ DB 镜像（data/campus.db 的 config 表）
   表结构: ['key', 'value'] · 行数 = 0
   ⚠ 漂移方向：只在 config.json、不在 DB 的键 = ['password_dpapi', 'source_ip', 'username']
     ⇒ 镜像当前是空的（生产库未经过 save_conf 镜像），**反向**残留（DB 有、JSON 无）
       在本机没有实例 —— 但它是 MI-3.1 的处置对象，测试里按合成现场验证
```

**drop-machine-scope 的实现位置（只读）**：`src/service/servicectl.py:474
drop_machine_scope_credential()` → `load_conf → pop("password_dpapi_machine") →
save_conf(conf)`。**该文件本轮禁止修改**，所以 MI-3.2 落在 `save_conf` 自身
（它本来就是唯一写盘入口）。

---

## 3. MI-3 三件事的落点与状态

| 子项 | 目标 | 落点（允许修改的文件） | 状态 |
|---|---|---|---|
| **MI-3.1** | DB 镜像 = 与 config.json 逐键一致（conf 里没有的键 → DELETE；空 conf → 清空） | `src/database/sqlite_store.py::save_config_db` | **已随 `e3c4138` 提交**（Step 0 前已在工作区） |
| **MI-3.2** | `--drop-machine-scope` 后 **`.bak` 里也不留**被撤销的机器作用域密文 | `src/database/config.py::save_conf`（③ 之外的 ④ 规则） | **本提交实现**（`8fa3389`） |
| **MI-3.3** | `config.json.bak-*` 只在**显式 purge** 下清：严格前缀 `config.json.bak-` **且**含凭据键 | `src/database/purge.py`（`CONF_BAK_PREFIX` / `stale_conf_baks` / `_credential_bearing` / `_verify` 第四条读路径） | **本提交收口**（实现随 `8fa3389`；Step 0 前已在工作区） |

**MI-3.2 的精确规则**（为什么是这个条件）：

```text
save_conf 这次写入**不含** password_dpapi_machine  ⇒ .bak 里的同名字段一并擦掉
save_conf 这次写入**含**  password_dpapi_machine  ⇒ .bak 原样保留（回滚点语义不变）
只擦**这一个键**：username / password_dpapi / source_ip / settings 一律不动
```

理由：`load_conf()` 的回退链是 **JSON → .bak → DB**，所以"主文件删了、备份还在"等于没删
（与 ② 的明文残留、MI-3.1 的 DB 残留是同一个形状的三个落点）。

---

## 4. 收口结果（本文件生成时已完成的验证）

```text
db_unit: 133 → 139/139（新增 M3-C1..C6）
gate:    14/14 PASS（rc=0，749.3s；db_unit 139/139 · unit_core 137 · service_unit 67 ·
         api_unit 85 · settings_unit 69 · static_audit 29 · discovery_smoke OK）
Mutation:
  M1 恢复旧 save_config_db（从不删键）        → M3-A1/A2/A2b/C1 红 ✓  逐字节还原 ✓
  M2 取消严格前缀边界（宽松匹配）             → M3-C5/C6 红 ✓
  M3 去掉擦除的字段过滤（误伤 password_dpapi） → M3-C3 红 ✓（数据安全）
冻结面: src/api · src/ui · Flutter lib/ 全程零改动（API_CONTRACT_VERSION 仍 = 1）
行尾:   purge.py 由 LF 归一为 CRLF（**只动行尾**，内容指纹前后一致）
```

---

## 5. 本文件的生成**未**引入任何代码改动

除本文件自身外，仓库代码状态以 `8fa3389` 为准（§1 的 status 即证）。
