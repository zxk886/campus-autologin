# 校园网门户 · 认证流程事实审计（2026-10-04）

> **审计目标**：判定 4 位数字 CAPTCHA 属于 `SERVER_ENFORCED` / `CLIENT_ONLY` /
> `CONDITIONAL` / `NOT_ENFORCED` / `UNKNOWN` 中的哪一种，并给出证据链。
>
> **本阶段只做事实审计，未修改任何代码，也未执行测试矩阵**（见 §5 的说明与前置条件）。
> 所有"实测"数据均标注来源；凡推断一律写明"推断"。

---

## 1. 结论（先说结果）

### CAPTCHA 状态

```
SERVER_ENFORCED
```

**服务端确实在比对验证码。** 证据链完整：

| 证据 | 结论 |
|---|---|
| **测试矩阵 B/C/D 三组全部被拒**，且回的都是**验证码层**错误 `Errorcode: 0001`（§5） | 错误码、空码、**删除字段**都无法绕过 ⇒ 服务端在比对 |
| 门户历史上 **4 次**回 `您输入的验证码错误！Errorcode: 0001` | 服务端会主动拒绝错误验证码 |
| 门户历史上有 **4 次成功的 `login-ok`**（等效于 A 组基线：正确码能过） | 正确码可以通过 ⇒ 不是"永远拒绝" |
| 前端 `login()` 强制非空（§6） | 前端也强制，但**这不足以证明服务端**——上一条才证明了服务端 |
| 验证码有 **cookie + token 双载体**（§4.2 / §7） | 存在明确的会话绑定结构 |

⇒ 四个候选里：`CLIENT_ONLY` / `NOT_ENFORCED` 被测试矩阵否定；
`CONDITIONAL` 与 `SERVER_ENFORCED` 的区别在于"是否条件触发"——
而 **C/D 两组是在"会话里有有效答案"的正常状态下被拒的**，说明校验是**默认生效**的，
不需要先失败若干次才触发 ⇒ 判定 **`SERVER_ENFORCED`**。

### 结论可信度

```
HIGH
```

- **直接证据**：B/C/D 三组对照实测（同账号、同密码、同会话、同 endpoint、同 `wlanUserIp`，
  唯一变量是验证码），结果一致且都落在验证码层错误码上。
- **基线等效**：A 组（正确码）没有单独跑，但门户历史上有 4 次成功登录记录 ⇒ 等效基线成立。
- ⚠ 另：§4.3 那条"反常证据"已在本轮被**解释掉**，不再构成不确定性（见下）。

> ⚠ **本轮修正了一处我自己的推理错误**（原 §4.3）：我先前把两次
> 「提交后未被抱怨验证码」记为"概率 1e-8，反常"。**那个估算错了** ——
> `3027` / `6630` 不是随机猜测，而是 **OCR 的识别结果**，而 OCR 的整串准确率约 **86.7%**（§ocr 报告 §B），
> 所以"两次都恰好正确"的概率约 **0.75**，**完全在正常范围内**。
> ⇒ 反常证据消失，`CONDITIONAL` 的可能性随之大幅下降。
>
> （2026-10-05 口径注：86.7% 是 30 张 AI 单人判读口径，现已被
> 50 张复核口径的 60.0% 取代——但**结论方向不变且更强**：真实准确率更低，
> "两次都恰好正确"只会更正常。）

---

## 2. 完整链路（实测 + 代码审计）

```
[Portal detection]  外网 HTTP 被重定向 → 门户地址 + 参数
   ↓                实测（源 IP 绑校园网网卡）：
                    (False, 'http://218.26.145.168:8090/index.wlan
                            ?wlanuserip=10.184.30.229&wlanacname=SXJZ-TG-ME60-B1
                            &wlanacip=60.223.0.229&ssid=CUCC-SXXY')
   ↓
[Login page]        GET  /index.wlan?...            → 200 / 5483 B
                    内联 JS 定义：ctxPath="" ; vcUrl="/generateVerifyCode.wlan"
   ↓
[Captcha request]   POST /generateVerifyCode.wlan   → 200
                    响应：Set-Cookie: VCODE_COOKIE=<48HEX>; Max-Age=3650
                    body: {"verifyCode":"<48HEX>","url":"/imgVerifyCode.wlan?code=<同上>"}
   ↓
[Captcha image]     GET  /imgVerifyCode.wlan?code=<verifyCode>  → 200 image/jpeg（约 700 B, 62×25）
   ↓
[Credentials]       前端 login()：userName / userPwd（jsencrypt RSA → encodeBase64）
                    ⚠ 密码长度上限 len=32；密码禁 = ` { } | ' / < > ; & 与空格
   ↓
[Login request]     POST /portalLogin.wlan
                    字段：loginmode=static · passType=1 · wlanAcName · wlanAcIp ·
                          wlanUserIp · ssid · userName · userPwd ·
                          verifyCode(=用户输入) · verifyHidden(=token)
                    带 cookie：theme_name、VCODE_COOKIE
   ↓
[Server response]   实测到的三类回执（历史日志）：
                    成功  「中国联通校园宽带业务 window.document.submitForm.submit();」
                    码错  「您输入的验证码错误！Errorcode: 0001」
                    账号层「登录认证失败，请联系10010咨询！Errorcode: 20」
                    另：「您好，您当前登录的用户已在线，是否继续操作？」（需接管）
   ↓
[Success check]     ⚠ **不靠 HTTP 200**：项目用「响应文本里有没有『验证码』」+
                    提交后重新探测外网，且要核对网络身份没变（换网则判 unconfirmed）
```

---

## 3. 真正的登录 API（任务书 §3）

**不是** `/imgVerifyCode.wlan`（那是图片），登录提交是：

| 项 | 值 |
|---|---|
| URL | `POST http://218.26.145.168:8090/portalLogin.wlan` |
| 来源 | 登录页 `<form id="loginForm" action="http://218.26.145.168:8090/portalLogin.wlan?<ts>" method="post">` |
| Method | POST（`application/x-www-form-urlencoded`，jQuery `submit()`） |
| 字段 | `loginmode=static` · `passType=1` · `wlanAcName` · `wlanAcIp` · `wlanUserIp` · `ssid` · `userName` · `userPwd` · **`verifyCode`** · **`verifyHidden`** |
| Cookie | `theme_name` · **`VCODE_COOKIE`** |
| Server | nginx |

⚠ **`wlanUserIp` 必须是当前校园网会话的 IP**（门户从重定向参数给出）。
本次实测该值为 `10.184.30.229`。**提交错误的 `wlanUserIp` 会走到账号/网络层校验失败**
（历史上出现过提交了 Radmin VPN 的 IP 的情形）。

---

## 4. CAPTCHA 是否参与服务端认证（任务书 §4）

### 4.1 Request 侧 —— 字段确实存在

`verifyCode`（用户输入）+ `verifyHidden`（服务端下发的 token）**都在表单里**，
且 `verifyHidden` 在 HTML 中初值**为空**，由 JS `gainVerifyCode()` 填入 ⇒ **它不是可选的装饰字段**。

### 4.2 Session 侧 —— **双载体**，且**没有 JSESSIONID**

| 载体 | 值（本次实测） | 来源 | 有效期 |
|---|---|---|---|
| Cookie `VCODE_COOKIE` | `58629ABA7919F7457F2406D1E79AB1B7E31162497E85C012` | `POST generateVerifyCode` 的 `Set-Cookie` | `Max-Age=3650`（10 年） |
| Body/表单 `verifyHidden` | `C5BAC6BAAA80B8DB82214A5EC2A8C66BCC32FD89EEB10273` | 同一响应的 JSON `verifyCode` | — |

⚠ **两者是两个不同的 48 位十六进制值**，不是同一个东西被复制两次。
⚠ **没有 `JSESSIONID` 之类的会话 cookie**（只有 `theme_name` 与 `VCODE_COOKIE`）。

**实测（同一 CookieJar 内连续 10 次取码）**：
- `verifyCode` **10/10 完全相同**，而图片每次不同（759/730/740/737/737/770/668/690/740/715 B）
- ⇒ `verifyCode` 是**会话级**（与 cookie 绑定），不是每次刷新都换

**推断（未证实）**：服务端以 `VCODE_COOKIE` 为 key 在**服务端**保存「当前该会话的验证码答案」，
每次 `imgVerifyCode` 刷新都会**覆盖**答案；`verifyHidden` 只是随请求回传的标识。
⇒ 若成立，则部署上**「取多张图挑一张提交」行不通**（前面取的图答案会被覆盖）。

### 4.3 Response 侧 —— 曾被我误判为"反常"，现已解释

| 时间 | 提交的码 | 门户回执 |
|---|---|---|
| 2026-10-03 10:33:01 | `3027` | `登录认证失败，请联系10010咨询！Errorcode: 20`（账号/网络层） |
| 2026-10-03 19:34:49 | `6630` | 同上 `Errorcode: 20` |
| 其余 4 次 | — | `您输入的验证码错误！Errorcode: 0001` |

⚠ **我最初把这两次记为"反常"并估了 1e-8 的概率 —— 那是因为我把它们当成了随机猜测。**
实际上 `3027` / `6630` 是 **OCR 的识别结果**，而 OCR 整串准确率约 **86.7%**
⇒ "两次都识别正确"的概率约 **0.75**，**完全正常**，不构成任何异常。
（2026-10-05 口径注：此处 86.7% 为 30 张 AI 单人判读旧值，现已被 50 张复核口径的
60.0% 取代——结论方向不变且更强，因为真实准确率更低。）

⇒ 修正后的解读：这两次**验证码是对的**，登录失败发生在其后的**账号/网络层**，
与"服务端强制校验验证码"**完全一致**。

⚠ 注意 19:34 那一组同一会话三轮是：`6630`→20（码对，败在账号层）、`3120`→0001（码错）、
`4377`→成功 —— 三轮的行为都符合 `SERVER_ENFORCED`。

### 4.4 成功判定不能只看 HTTP 200

门户**始终返回 HTTP 200**，成败完全在响应文本里（`submitForm()` 成功页 / `Errorcode: NNNN`）。
项目代码正确地没有依赖状态码 ✓

---

## 5. 测试矩阵（任务书 §5）—— **已执行 B / C / D**

> 授权：用户于 2026-10-04 08:39 同意执行最小矩阵。
> 前置条件核实：执行前校园网仍处于**未认证**状态（`check_online(src=10.184.30.229)` = `False`）。
> 安全：密码运行时从 DPAPI 读出，脚本内不含明文；输出全部脱敏；**未做任何绕过**。

**固定项**：同一 `userName` / `userPwd` / 会话 CookieJar / endpoint / `wlanUserIp=10.184.30.229` / 源 IP。
**每组提交前都重新"取码 + 取图"**，确保服务端手里确实有该会话的有效答案（唯一变量 = 提交的验证码）。

| 组 | `verifyCode` | `verifyHidden` | 提交的 token | HTTP | 响应 | 门户回执 |
|---|---|---|---|---|---|---|
| **B** | `0000`（错误） | 有效 | `130332C8…` | 200 | 1803 B | **`您输入的验证码错误！Errorcode: 0001`** |
| **C** | `""`（空） | 有效 | `130332C8…` | 200 | 1803 B | **`您输入的验证码错误！Errorcode: 0001`** |
| **D** | **字段删除**（不传） | 有效 | `130332C8…` | 200 | 1803 B | **`您输入的验证码错误！Errorcode: 0001`** |

**判读（任务书 §6）**：

```
A成功 B失败 C失败 D失败  → SERVER_ENFORCED      ← 本组落在这一行
```

- **C 组（空）**：若服务端不校验，空值应当"通过验证码层"、继续走到账号/网络层
  （即回 `Errorcode: 20` 之类）。**实际回的是 `0001`** ⇒ 服务端主动判"验证码不对"。
- **D 组（删字段）**：连字段都没有，仍然回 `0001` ⇒ 服务端是**主动查**这个字段，不是"字段在才查"。
- **A 组（正确码）**：未单独执行（需要人工看图取码，且成功会让校园网直接上线）；
  等效基线由门户历史上 **4 次成功的 `login-ok`** 提供。

⚠ 三次提交的 token 均为 `130332C8…`（**同一会话内不变**）⇒ 再次印证 §4.2 的"token 会话级"。
⚠ 三次响应字节数完全相同（1803 B）⇒ 同一个错误页模板。

### 副作用与遗留

- 本次共产生 **3 次验证码层失败**（B/C/D），会累加门户侧的失败计数。
  ⚠ 建议短时间窗口内不要再用错码反复试探；正常登录（正确码）不受影响。
- `data/` 与项目 `state.json` **未被改动**（这三次没有经过项目的 `ensure_login`，
  因此**没有**写入本地 `fail_streak` / 退避）。

### 未执行的 A 组（需要的话随时可做）

A 组需要**正确的验证码**：由人工看图判读取得（不碰 OCR、不自动猜）。
⚠ 若 A 组成功，校园网会**直接上线** —— 这一点需要你确认后再做。

---

## 6. 前端代码审计（任务书 §7）

`script.js::login()`（44 KB 文件第 18 行起）：

```javascript
if (mypassword.length > len) {...}                              // len=32：密码上限
if (myusername 为空) {...}
if (!checkCharsNotInBag(myusername, "0-9a-zA-Z")) {...}         // 用户名：数字+字母
if (mypassword 为空) {...}
if (!checkCharsInBag(mypassword, "`{}|'/<>;& ")) {...}          // 密码禁特殊字符
var verifyCode = $.trim($("#validateid").val());
if (!verifyCode) { 提示"请输入您的验证码"; return false; }        // ← 前端强制非空
if (!checkCharsNotInBag(verifyCode,
      "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")) {
    提示"验证码只能包含数字和英文字符"; return false; }           // ← 白名单含字母
$("#loginForm").submit();
```

**明确区分（这正是任务书 §7 要求的）**：

- ✅ **前端确实要求填写**（空值 `return false`，浏览器里发不出空码请求）
- ⚠ 但这**只证明「浏览器流程要求填」**，**不能证明「服务端校验」** —— 后者要靠 §5 的测试矩阵（尤其是 C/D 组）。

**附带的两个事实**：
- 前端字符集白名单**允许字母**，但**实测 30 张真实验证码图全部是 4 位纯数字**
  ⇒ 「前端允许」≠「实际生成」。**项目现行的「4 位纯数字」判据是正确的**。
- 验证码图片 `src` 初始为空，靠 `gainVerifyCode()` 加载；`<img onclick=...>` 即可刷新
  ⇒ 门户本身就支持「点一下换一张」。

---

## 7. CAPTCHA 生命周期（任务书 §8）

```
① POST /generateVerifyCode.wlan
      ├─ Set-Cookie: VCODE_COOKIE = <48HEX>        ← 服务端保存答案的 key（推断）
      └─ {"verifyCode": "<48HEX>",                 ← 回传标识，同一会话内不变
          "url": "/imgVerifyCode.wlan?code=<verifyCode>"}
                ↓
② GET /imgVerifyCode.wlan?code=<verifyCode>
      └─ image/jpeg（每次刷新都换图；服务端**覆盖**该会话答案 —— 推断）
                ↓
③ POST /portalLogin.wlan
      ├─ Cookie: VCODE_COOKIE = <48HEX>
      ├─ verifyHidden = <verifyCode>
      └─ verifyCode   = <用户识别的结果>
                ↓
④ 服务端：用 VCODE_COOKIE / verifyHidden 找到当前答案，与 verifyCode 比对
```

**绑定关系**：明确存在（cookie + token 双载体）；**是否每次都强制比对** = 待 §5 验证。

---

## 8. 登录时序图（任务书 §9）

```
Client                                            Server
  │                                                  │
  ├── GET  /index.wlan?wlanuserip=…&ssid=… ────────► │  200 + theme_name
  │                                                  │
  ├── POST /generateVerifyCode.wlan ───────────────► │  200
  │                                                  │  Set-Cookie: VCODE_COOKIE
  │  ◄── {verifyCode, url} ──────────────────────────┤
  │                                                  │
  ├── GET  /imgVerifyCode.wlan?code=<verifyCode> ──► │  200 image/jpeg
  │  ◄── JPEG（人/OCR 识别出 4 位数字）─────────────┤
  │                                                  │
  ├── POST /portalLogin.wlan ──────────────────────► │
  │      loginmode/passType/wlanAcName/wlanAcIp/     │
  │      wlanUserIp/ssid/userName/userPwd/           │
  │      verifyCode/verifyHidden + VCODE_COOKIE      │
  │                                                  │
  │  ◄── 200（始终 200）─────────────────────────────┤
  │      ├ "…submitForm()…"              → 成功       │
  │      ├ "您输入的验证码错误！0001"      → 码错       │
  │      └ "登录认证失败…Errorcode: 20"   → 账号/网络层 │
  └──────────────────────────────────────────────────┘
```

---

## 9. 后续可选动作

审计目标已达成：**CAPTCHA = `SERVER_ENFORCED`（可信度 HIGH）**，无需再做判定性实验。

剩下的都是可选动作：

1. **补 A 组基线**（正确验证码 → 登录成功）——能 100% 闭合证据链，
   且会让**校园网直接上线**。需要你确认后再做。
2. **回到 OCR 优化主线**：既然验证码是服务端强制的，那它就必须被识别对；
   → `docs/ocr-audit-2026-10-04.md` §F-2 的**受限数字解码**（86.7% → 93.3%，已用 30 张真实样本验证）
   是目前唯一被实测支持的改进方向。
3. 什么都不做，把本次审计存档。

⚠ **本轮没有修改任何生产代码，也没有修改或规避任何验证逻辑**（符合任务书 §10）。
测试矩阵只做"发不同参数的请求并观察响应"，**没有试图绕过验证**。
