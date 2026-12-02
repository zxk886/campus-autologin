# Phase 3-B · MI-2 基线 + 只读审计（Before MI-2）

```text
生成时间:   2026-10-06（Step 0，MI-2 动代码之前）
性质:       记录 + 审计结论。**本轮未修改任何代码**。
⚠ 执行时不得引用本文的历史值代替实测（同 MI-4A 基线约定）。
```

---

## 1. Step 0 基线

| 项 | 值 |
|---|---|
| Backend HEAD | `d9a0dec` feat(settings): 非交互配置写通道（--set-setting / --unset-setting）· Phase 3-B MI-1 |
| Backend `git status --short` | 仅既有脏项：`.gitignore` · `data/last_rejected_captcha.jpg` · `evidence/*`（gate 产物） · `tests/harness/gate.py`(+5，上一阶段 G-1) · 3 份未跟踪文档 · `tests/harness/flutter_contract_check.py`（未跟踪） |
| **冻结面核对** | `git diff --stat -- src/api src/ui` = **空**（API / 契约零变化）✓ |
| UI HEAD | `c91a0699…`（未变）· `git diff --stat -- lib` = **空**（lib/** 零变化）✓ · 未提交项全在 `test/` `tool/` |
| `API_CONTRACT_VERSION` | 1 |

**gate 基线（`--full --discovery`）**

```text
命令: .venv\Scripts\python.exe -B tests\harness\gate.py --full --discovery
      （PYTHONIOENCODING=utf-8；见 MI-4A 基线的环境注记）
结果: 网关小结 14/14 步通过   rc=0   638.3s
重点五步: unit_core 137/137 · service_unit 67/67 · db_unit 103/103 ·
          api_unit 85/85 · settings_unit 69/69
其余: watch_unit 46/46 · health_unit 34/34 · static_audit 29/29 · readonly_probe 9/9 ·
      status_unit 26/26 · live_verify_unit 26/26 · flutter_contract 20/20 ·
      atomic_repro rc=0 · discovery_smoke OK（T4 n=60 pass=60 fail=0）
明细: evidence/gate-results.json（本次已重新生成）
```

---

## 2. 只读审计结论（五份重点文件）

### 2.1 现状：四个来源 + 当前读序（逐行取证）

```text
src/database/config.py::get_credentials(conf)              ← **唯一缝**
    :152-156  ① WinCred（read_wincred）→ 命中即返回（**当前最高优先级**）
    ↳ 否则 → _credentials_from_dpapi(conf)
src/database/config.py::_credentials_from_dpapi(conf)      :161-185
    :164  ② 明文  pwd = conf.get("password") or ""          ← **明文可用（待禁）**
    :165-170 ③ password_dpapi（用户作用域，dpapi_unprotect）
    :175-181 ④ password_dpapi_machine（机器作用域）
src/application/log_manager.py::credentials_status(conf)    :164-229
    :192-198 读一次 WinCred（判定"有没有"与"用的是不是它"）
    :200  blob_from_conf = bool(conf.get("password") or conf.get("password_dpapi")
                                or conf.get("password_dpapi_machine"))   ← **明文置真（待禁）**
    :205-213 dpapi_ok：`if wc_pwd: True`（**WinCred 优先的判定**，随读序变更必须同步）
```

**本机现场（只报有无，不打印值）**

```text
WinCred 条目 CampusLink/login : **不存在**（wincred.available()=True）
生产 data/config.json 顶层键  : ['password_dpapi', 'source_ip', 'username']
                              → 有 password_dpapi ✓ · 无 password_dpapi_machine · 无明文 password ✓
```

**两条实测证据（合成输入，不碰真实凭据）**

```text
① 当前读序：WinCred=B + config 密文坏 → 取到 'FROM-WINCRED'（WinCred 确实压过 config）
② 明文可用：{"username":"u","password":"PLAINTEXT-CANARY"}（无密文）→ 取到 'PLAINTEXT-CANARY'
```

### 2.2 调用面（决定"改缝是否够"）

```text
get_credentials() 的 5 个调用点，**全部经唯一缝**：
  application/login_manager.py:98（认证主链 · **冻结面，本轮不改**）
  application/log_manager.py:210（状态回退路径）
  application/live_verify.py:198 · cli/main.py:643（--is-configured）· selftest.py:56,288
credentials_status() 的消费方：api/routes/{login,config}.py（**冻结**）+ 验收
⇒ 结论：读序变更只需改**缝内部**（config.py），冻结的 login_manager / API 一行不动。
```

### 2.3 被"旧读序"编码的既有测试（Commit B 必须同步翻转）

| 用例 | 现断言 | Commit B 后 |
|---|---|---|
| `db_unit` **F1.1** | 凭据管理器有该条目 → **优先用它（压过 config 的 DPAPI 密文）** | 规格要求反转为：**config 的 DPAPI 优先**（这正是 §七 Mutation 1 的判据） |
| `db_unit` **F1.2** | 该场景日志写 `Credential source: Windows Credential Manager` | 改为 `DPAPI fallback`（来源如实反映新读序） |
| `db_unit` G1.1 / G5.1 / G6.1 | 标题里称 WinCred 为「**主来源**」 | 措辞改为「最后兼容回退」（断言不变；G1.1 的"detail 点出凭据管理器"仍成立） |

**与读序无关、预期无需改动**（审计已逐条确认）：`db_unit` F2.1/F2.2/F2.3/F3.x、G2.1/G3.1/G4.1/G7.1；
`service_unit` D2.1-D2.5（直接传 dict，WinCred 已桩成 None）；`unit_core` B3.x/B6.x；
`live_verify_unit`（桩掉 `get_credentials`）；`api_unit` A2.3；`contract_check`。

### 2.4 硬约束（改动的边界，全部有机器门禁盯着）

```text
① credentials_status() 的**字段集固定 6 键**：api_unit A2.3 + contract_check
   api_contract_credentials_shape → Commit B/C 只能改"取值与 detail"，不得增删字段。
② static_audit 的凭据断言只管 `安装.bat 不触碰凭据` → 对读序**无约束**（不冲突）。
③ api_unit A4.10/A4.11/A4.25 + contract_check 不许凭据值/键名出现在响应体 → 不得为
   调试往 API 加字段（本轮 API 冻结，也不会动）。
④ 全部 harness 默认把 WinCred 桩成"条目不存在"（db_unit:98-103 · unit_core:2168-2174 ·
   service_unit:42-47 · settings_unit T8.17）⇒ 既有期望编码的是"无 WinCred"路径，
   与"config 优先"天然一致 —— 这是 F 组之外基本不用改的原因。
```

---

## 3. 三个提交的实施锚点（方案，尚未执行）

### Commit A · credential migration only（不改读序 / 不删 WinCred）

```text
src/cli/main.py            新增 `cmd_migrate_credential_authority()`（非交互、幂等、
                           不提示输入）+ main() 分派；放在 ensure_ready() 之前
                           （同 --settings/--set-setting：只读 argv + 写 config.json）
src/core/constants.py      USAGE 登记一行（**纯文档**，同 MI-1 先例）
tests/harness/db_unit.py   新 H 组：A 迁移（WinCred 有、config 无 → 写出 password_dpapi；
                           WinCred 仍在）/ 幂等 / 已迁移 no-op / 口令取不到时不写 /
                           不写明文 / 不打印凭据 / rc 语义
行为:  读（WinCred → config 回退）→ 有则 dpapi_protect 写回 config.json 的
       username + password_dpapi（经 save_conf）→ 不删 WinCred、不改读序
```

### Commit B · credential read order

```text
src/database/config.py::get_credentials        读序改为：config 的 password_dpapi
                                               → password_dpapi_machine → WinCred（最后）
src/application/log_manager.py::credentials_status  来源署名与 dpapi_ok 判定同步新读序
                                               （**字段集 6 键不变**）
tests/harness/db_unit.py                       F1.1/F1.2 期望按规格翻转（= Mutation 1 判据）
                                               + 新增：config=A 且 WinCred=B → 取到 A；
                                                 删掉 config 密文 → 回退到 WinCred
```

### Commit C · remove plaintext password usage

```text
src/database/config.py::_credentials_from_dpapi :164   去掉 conf.get("password")
src/application/log_manager.py:200                     blob_from_conf 去掉明文项
tests/harness/db_unit.py                               注入 password="fake" → 认证取不到它；
                                                       has_password 不因明文为真（= Mutation 2 判据）
保留:  save_conf 里无条件 pop("password")（写侧清理）· purge 的 CREDENTIAL_KEYS 口径
```

**每个提交都跑** `gate.py --full --discovery`（14/14）+ 对应 mutation 对照，并逐字节还原验证。

---

## 4. 风险与**必须由委员会知道**的一项

```text
⚠ 顺序反转的产品含义（Commit B）：
   UI（冻结，只写 WinCred）改了密码之后，后端将**优先用 config.json 里的旧密文** ——
   即"界面改密码后需要再跑一次 --migrate-credential-authority（或 --set-password）"。
   这是规格明确指定的读序（config → machine → WinCred）的必然结果，不是实现缺陷。
   缓解：① Commit A 的迁移工具幂等、可随时重跑；② 迁移命令的输出里明写这一点；
        ③ 在本文件与 CLI USAGE 里登记。

P1  Commit C 是**唯一不可逆面**（明文不再可用）：需 canary 证伪 + 幂等 + 写侧 pop 仍在。
P1  Commit B 翻转既有用例期望 —— 属**规格要求的语义变更**（不是"降低测试"）：
    翻转后的 F1.1/F1.2 正是 Mutation 1（把读序改回旧序）的判据。
P2  若将来解冻 UI，应把"界面保存"改为同时写 config 的 password_dpapi（那时仍需 ADR 批准）。
```

---

## 5. 本文件生成时**未**改动的任何文件

除本文件自身外，仓库工作区与 HEAD `d9a0dec` 一致（§1 的 status 即证）。
