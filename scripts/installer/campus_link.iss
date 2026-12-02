; ============================================================================
;  Campus Link — Windows Setup（Inno Setup 6）
;
;  目标形态：把**已验证的绿色目录**（release\CampusLink-<ver>\）连同内嵌 Python
;  运行时打包成普通用户双击即可安装/卸载的 Setup.exe。安装器**只调用**产品既有
;  的命令语义（不复制第二套安装逻辑）：
;
;    · 版本识别   : autologin.py --version  +  data\version.txt   （同 安装.bat）
;    · 计划任务   : schtasks /Create /TN <TaskName> /TR "\"<pyw>\" \"<app>\src\autologin.py\" --watch" /SC ONLOGON /F
;    · 立即启动   : schtasks /Run（守望进程自带 localhost API，真写 data\api.json）
;    · 停止旧守望 : autologin.py --watch-stop     （升级前 / 卸载时，唯一停法）
;    · 凭据清除   : 仅卸载时**单独询问**后调 autologin.py --purge-credentials --yes
;    · 界面启动   : <app>\ui\campus_net.exe（快捷方式/完成页都直接指它）
;
;  ⚠ 安装器绝不询问/读取/写入校园网账号密码；凭据永远由界面录入 → Windows 凭据库。
;  ⚠ 默认**保留**用户数据（<app>\data 与 %APPDATA%\CampusLink）；credential purge
;     与"删界面缓存"是两个**独立**询问（默认否），绝不绑进普通卸载。
;  ⚠ 内嵌运行时：runtime\python（python.org embeddable，与产品验证过的 3.13 同版），
;     安装时把 <app>\src 写进 python313._pth —— 于是 pythonw.exe 能直接跑 autologin.py，
;     干净机器上**不需要**用户装 Python。
; ============================================================================

#ifndef AppName
  #define AppName "Campus Link"
#endif
; AppId 里带双花括号是 Inno 的转义约定（最终注册表键名 = {GUID}）
#ifndef AppId
  #define AppId "{{8F5D2A61-3C4E-4B7A-9C1D-2E5F7A9B0C31}"
#endif
; ⚠ 这两个默认值只在**直接调 ISCC**（绕过 scripts\build_installer.ps1）时才会生效 ——
;   正式构建由 ps1 从 src\core\constants.py 的 PRODUCT_VERSION 经 /D 传入并覆盖。
;   保留默认值是为了让 .iss 单独可编译；但**必须与产品版本同步**，否则手编会产出
;   版本号错标的安装包（2026-10-07 Phase 4.4：由 1.0.1 更新到 1.0.2；
;   2026-10-13 V1.1.0 同步为 1.1.0）。
#ifndef AppVersion
  #define AppVersion "1.1.0"
#endif
#ifndef AppVersionQuad
  #define AppVersionQuad "1.1.0.0"
#endif
#ifndef TaskName
  #define TaskName "CampusNet-AutoLogin"
#endif
#ifndef PayloadDir
  #define PayloadDir "..\..\release\_build\payload"
#endif
#ifndef OutputDir
  #define OutputDir "..\..\release"
#endif
#ifndef OutputBaseFilename
  #define OutputBaseFilename "CampusLink-" + AppVersion + "-Setup"
#endif
#ifndef IconFile
  #define IconFile "..\..\release\_build\app_icon.ico"
#endif

[Setup]
AppId={#AppId}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=Campus Link
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableDirPage=no
AllowNoIcons=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#OutputDir}
OutputBaseFilename={#OutputBaseFilename}
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\ui\campus_net.exe
UninstallDisplayName={#AppName} {#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
VersionInfoVersion={#AppVersionQuad}
VersionInfoProductVersion={#AppVersionQuad}
VersionInfoCompany=Campus Link
VersionInfoDescription={#AppName} 安装程序
VersionInfoProductName={#AppName}

[Messages]
SetupAppTitle=安装 - {#AppName}
SetupWindowTitle=安装 {#AppName} {#AppVersion}
WelcomeLabel1=欢迎使用 {#AppName} 安装向导
WelcomeLabel2=即将在此计算机上安装 {#AppName} {#AppVersion}。%n%n安装程序会准备本机运行环境（含独立 Python，无需另外安装）、注册开机守望任务，并在完成后启动校园网自动连接。%n%n校园网账号密码不在这里录入 —— 安装完成后打开 Campus Link，在连接页填写，由 Windows 凭据库保存。
SelectDirDesc=选择安装位置
SelectDirLabel3=安装程序将把 {#AppName} 安装到以下文件夹。
SelectDirBrowseLabel=点击「浏览」选择文件夹。若目标文件夹里已有旧版本，升级将**保留全部用户数据**（配置 / 历史 / 日志 / 凭据）。
DiskSpaceMBLabel=至少需要 [mb] MB 的磁盘空间。
WizardReady=准备安装
ReadyLabel1=安装程序已准备好，即将开始安装 {#AppName}。
ReadyLabel2a=点击「安装」开始安装；如需检查或更改设置，点击「上一步」。
ReadyLabel2b=点击「安装」开始安装。
WizardPreparing=正在准备
PreparingDesc=安装程序正在准备安装 {#AppName}。
WizardInstalling=正在安装
InstallingLabel=正在安装 {#AppName}，请稍候。
WizardFinished=完成
ClickFinish=点击「完成」退出安装程序。
FinishedLabel=安装完成。%n%n{#AppName} 已可使用：桌面/开始菜单的快捷方式直接打开界面，在连接页填写校园网账号密码并保存即可。
FinishedLabelNoIcons=安装完成。%n%n{#AppName} 已可使用：打开界面，在连接页填写校园网账号密码并保存即可。
AdditionalIcons=附加快捷方式：
CreateDesktopIcon=创建桌面快捷方式(&D)
SelectTasksDesc=选择附加任务
SelectTasksLabel2=请选择安装 {#AppName} 时要执行的附加任务，然后点击「下一步」。
ButtonNext=下一步(&N) >
ButtonBack=< 上一步(&B)
ButtonInstall=安装(&I)
ButtonCancel=取消
ButtonFinish=完成(&F)
ButtonYes=是(&Y)
ButtonNo=否(&N)
ButtonOK=确定
ButtonBrowse=浏览(&R)...

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; 载荷 = 已验证的绿色目录 + 内嵌运行时（构建脚本组装到 PayloadDir；不含 data/tests/evidence 等）
Source: "{#PayloadDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\ui\campus_net.exe"; WorkingDir: "{app}\ui"
Name: "{group}\卸载 {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\ui\campus_net.exe"; WorkingDir: "{app}\ui"; Tasks: desktopicon

[Run]
; 完成页的「启动 Campus Link」（默认勾选）。静默安装不自动拉起 —— 测试/批量场景
; 由调用方自己决定何时启动（isolated smoke 就是自己带隔离 APPDATA 启动界面）。
Filename: "{app}\ui\campus_net.exe"; Description: "启动 {#AppName}"; WorkingDir: "{app}\ui"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; 卸载：只删"安装器写下/程序生成"的东西。data\ 下其它文件（config/state/日志/台账）
; 默认**全部保留** —— 与 卸载.bat 的既有语义一致。
Type: files; Name: "{app}\data\python_path.txt"
Type: filesandordirs; Name: "{app}\src\__pycache__"
Type: filesandordirs; Name: "{app}\runtime\python\__pycache__"

[Code]
var
  PrevVersion: String;          // 目标目录 data\version.txt 里记录的已装版本
  VersionNote: String;          // 版本结论（Ready 页备注 + 日志；安装路径零弹窗）
  DowngradeConfirmed: Boolean;  // 用户在交互提示里明确同意降级
  AllowDowngradeParam: Boolean; // /ALLOWDOWNGRADE=1（静默场景唯一放行方式）
  SelfCheckMsg: String;         // 非空 = 自检失败（完成页显示真实错误，不谎报成功）

function B2S(const B: Boolean): String;
begin
  if B then Result := 'yes' else Result := 'no';
end;

function CompareVer(const A, B: String): Integer;
var
  i, n1, n2: Integer;
  s1, s2: String;
begin
  Result := 0;
  s1 := A; s2 := B;
  for i := 1 to 4 do
  begin
    n1 := 0; n2 := 0;
    if Pos('.', s1) > 0 then
    begin
      n1 := StrToIntDef(Copy(s1, 1, Pos('.', s1) - 1), 0);
      s1 := Copy(s1, Pos('.', s1) + 1, Length(s1));
    end else
    begin
      n1 := StrToIntDef(s1, 0); s1 := '';
    end;
    if Pos('.', s2) > 0 then
    begin
      n2 := StrToIntDef(Copy(s2, 1, Pos('.', s2) - 1), 0);
      s2 := Copy(s2, Pos('.', s2) + 1, Length(s2));
    end else
    begin
      n2 := StrToIntDef(s2, 0); s2 := '';
    end;
    if n1 <> n2 then
    begin
      if n1 > n2 then Result := 1 else Result := -1;
      Exit;
    end;
  end;
end;

function ReadVersionTxt(const Dir: String): String;
var
  s: AnsiString;                 // Inno 6 的 LoadStringFromFile 是 AnsiString 原型（version.txt 是 ASCII）
  p, i: Integer;
  t: String;
begin
  Result := '';
  if not FileExists(Dir + '\data\version.txt') then Exit;
  if not LoadStringFromFile(Dir + '\data\version.txt', s) then Exit;
  t := Trim(String(s));
  p := Pos(#13, t); if p > 0 then t := Copy(t, 1, p - 1);
  p := Pos(#10, t); if p > 0 then t := Copy(t, 1, p - 1);
  Result := Trim(t);
end;

function PywToPy(const Path: String): String;
begin
  Result := Path;
  if CompareText(Copy(Result, Length(Result) - 11, 12), 'pythonw.exe') = 0 then
    Result := Copy(Result, 1, Length(Result) - 12) + 'python.exe';
end;

function ResolveOldPython: String;
var
  s: AnsiString;
  t, cand: String;
  p: Integer;
begin
  // 旧装解释器唯一真相的**读法**：优先 .venv，其次 data\python_path.txt（同 resolve_python.bat）
  Result := '';
  if FileExists(ExpandConstant('{app}\.venv\Scripts\python.exe')) then
  begin
    Result := ExpandConstant('{app}\.venv\Scripts\python.exe'); Exit;
  end;
  if FileExists(ExpandConstant('{app}\data\python_path.txt')) then
  begin
    if LoadStringFromFile(ExpandConstant('{app}\data\python_path.txt'), s) then
    begin
      t := Trim(String(s));
      p := Pos(#13, t); if p > 0 then t := Copy(t, 1, p - 1);
      p := Pos(#10, t); if p > 0 then t := Copy(t, 1, p - 1);
      t := Trim(t);
      cand := PywToPy(t);
      if (t <> '') and FileExists(cand) then Result := cand;
    end;
  end;
end;

function StopOldWatch(): Boolean;
var
  py, script: String;
  rc: Integer;
begin
  Result := False;
  py := ResolveOldPython;
  if py = '' then Exit;
  script := ExpandConstant('{app}\src\autologin.py');
  if not FileExists(script) then Exit;
  Result := Exec(py, '-E "' + script + '" --watch-stop', ExpandConstant('{app}'),
                 SW_HIDE, ewWaitUntilTerminated, rc);
  Log(Format('stop old watch: py=%s rc=%d', [py, rc]));
end;

// ---------------------------------------------------------------- 版本识别
// 与 安装.bat 相同的两个来源：--version（本次要装的版本 = {#AppVersion}，由打包核对）
// 与 data\version.txt（上次安装写入）。只识别 + 明确提示；**降级**才拦。
// 版本识别（与 安装.bat 同一语义：autologin.py --version + data\version.txt）。
// ⚠ 安装路径**绝不弹 MsgBox**：2026-10-06 实测 /VERYSILENT 下弹窗会把安装**挂死**，
//   而 /SUPPRESSMSGBOXES 管不到 [Code] 里的 MsgBox。交互反馈走 Ready 页备注，
//   结论行写安装日志（自动化/冒烟直接断言）。
// 降级策略（§十四）：**硬拒绝** —— 不静默覆盖，也不做"是/否"假选择；
//   确需回退的用户显式加 /ALLOWDOWNGRADE=1（提示里给出该参数）。
function CheckTargetDirVersion(const Dir: String): Boolean;
var
  inst: String;
  cmp: Integer;
begin
  Result := True;
  inst := ReadVersionTxt(Dir);
  PrevVersion := inst;
  if inst = '' then Exit;                       // 没有版本记录 = 新装（或非本产品的目录）
  cmp := CompareVer(inst, '{#AppVersion}');
  if cmp = 0 then
  begin
    VersionNote := '版本：检测到已安装 {#AppVersion}（版本一致）—— 覆盖式重装，用户数据全部保留。';
    Log(Format('version: same (%s) - overwrite reinstall, user data kept', [inst]));
    Exit;
  end;
  if cmp < 0 then                            // 旧 → 新：升级
  begin
    VersionNote := '版本：检测到已安装 ' + inst + '，将升级到 {#AppVersion} —— 用户数据全部保留。';
    Log(Format('version: upgrade %s -> {#AppVersion}, user data kept', [inst]));
    Exit;
  end;
  // 降级：绝不静默覆盖
  Log(Format('version: DOWNGRADE detected installed=%s target={#AppVersion}', [inst]));
  if AllowDowngradeParam then
  begin
    DowngradeConfirmed := True;
    VersionNote := '版本：降级安装 ' + inst + ' → {#AppVersion}（已用 /ALLOWDOWNGRADE=1 显式放行）。';
    Log('version: downgrade allowed by /ALLOWDOWNGRADE=1');
    Exit;
  end;
  if DowngradeConfirmed then Exit;
  Log('version: downgrade refused - aborting');
  Result := False;
end;

function InitializeSetup(): Boolean;
begin
  AllowDowngradeParam := ExpandConstant('{param:ALLOWDOWNGRADE|}') = '1';
  DowngradeConfirmed := False;
  SelfCheckMsg := '';
  VersionNote := '';
  Result := True;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if CurPageID = wpSelectDir then
    CheckTargetDirVersion(WizardDirValue);    // 只识别 + 记日志/备注，不做任何弹窗
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  // 静默/交互都走这里：权威版本判定（向导页在 /SILENT 下会被跳过）
  if not CheckTargetDirVersion(ExpandConstant('{app}')) then
  begin
    Result := '安装已中止：检测到降级安装（Downgrade is not supported automatically）。' + #13#10 +
      '已安装版本 ' + PrevVersion + ' 高于本次要安装的 {#AppVersion}；程序文件与用户数据都**没有被改动**。' + #13#10 +
      '若确有回退需要：先备份 data\ 目录，然后加 /ALLOWDOWNGRADE=1 参数重新运行本安装程序。';
    Exit;
  end;
  // 升级前先让旧守望退出（唯一停法 = --watch-stop），避免覆盖文件后两个版本并存
  StopOldWatch();
end;

// ---------------------------------------------------------------- 安装动作
function WaitForApiJson(const Path: String; Tries: Integer): Boolean;
var
  i: Integer;
begin
  Result := False;
  for i := 1 to Tries do
  begin
    if FileExists(Path) then
    begin
      Result := True; Exit;
    end;
    Sleep(500);
  end;
end;

procedure WriteUtf8(const Path, Text: String);
begin
  SaveStringToFile(Path, Text, False);
end;

// ---------------------------------------------------------------- 守望预检
// 2026-10-08：安装完成后要 schtasks /Run 拉起新守望，但守望是**单实例**的
// （`src/service/watch.py` 用命名互斥体 CampusNetAutoLogin-Watch 把关）。若旧版本
// watcher 仍在跑（它可能来自另一个安装根目录，见下），新守望会 ERROR_ALREADY_EXISTS
// 立刻退出、既不写 data\api.json，安装器只能盲等 45 秒再报一句笼统的 "Backend failed"。
// 所以这里在 /Run **之前**先只读探一次互斥体，把「已有守望」与「真启动失败」分开。
//
// 复用 [Code] 里已有的"内嵌小助手"同一手法（见下面 verifier），但这次跑的是
// **随包发布的真实脚本** <app>\scripts\installer\check_watch_mutex.py —— 可单测、
// 可用临时互斥体名验证，而不是一段测不到的字符串。
//
// ⚠ 助手只调 OpenMutexW：**不创建、不修改、不关闭**任何东西，对正在运行的守望零副作用。
//   本轮刻意**不做**"扫进程找旧 root / 调旧实例 --watch-stop"的跨 root 接管。
//
// 返回码：0=空闲（可启动）/ 4=已被持有（CASE B）/ 其它=助手没跑成（按"未知"处理，
//        绝不把助手自身的失败伪装成互斥体冲突 —— 那种情况照旧走正常启动 + 等待）。
function ProbeWatchMutex(const Py: String): Integer;
var
  helper: String;
  rc: Integer;
begin
  Result := 2;                                  // 2 = 未知
  helper := ExpandConstant('{app}\scripts\installer\check_watch_mutex.py');
  if not FileExists(helper) then Exit;
  if not FileExists(Py) then Exit;
  if not Exec(Py, '-E "' + helper + '"', ExpandConstant('{app}'), SW_HIDE,
              ewWaitUntilTerminated, rc) then
    Exit;
  Result := rc;
  Log(Format('watch mutex preflight: rc=%d', [rc]));
end;

// CASE C 的日志提示：**只有日志文件真的存在**才给用户指路。
// 旧文案无条件写"日志：data\autologin.log"，而日志不存在时等于把用户指向空气
// （2026-10-08 实测：真启动失败那一刻 data\autologin.log 可能还没被创建）。
function BackendLogHint(const App: String): String;
begin
  if FileExists(App + '\data\autologin.log') then
    Result := '排查：请查看 data\autologin.log'
  else
    Result := '日志文件当前尚未生成（data\autologin.log 不存在），说明后端进程没有走到写日志这一步。';
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  app, pyw, py, task, api, verifier, pth, s: String;
  rc, i, loops, mutexRc: Integer;
  pyFromVenv: Boolean;
  ok: Boolean;
begin
  if CurStep <> ssPostInstall then Exit;

  app := ExpandConstant('{app}');
  task := '{#TaskName}';
  pyw := app + '\runtime\python\pythonw.exe';
  py := app + '\runtime\python\python.exe';
  // 与 resolve_python.bat 的优先级一致：.venv（验证码组件装过）优先，否则内嵌运行时
  pyFromVenv := FileExists(app + '\.venv\Scripts\python.exe');
  if pyFromVenv then
  begin
    pyw := app + '\.venv\Scripts\pythonw.exe';
    py := app + '\.venv\Scripts\python.exe';
  end;
  Log(Format('post-install: app=%s pyw=%s (venv=%s)', [app, pyw, B2S(pyFromVenv)]));

  // 1) data 目录 + 写权限（安装目录本体保持只读；运行期只有 data\ 需要可写）
  ForceDirectories(app + '\data');
  Exec('icacls.exe', '"' + app + '\data" /grant *S-1-5-32-545:(OI)(CI)M /T /C /Q',
       app, SW_HIDE, ewWaitUntilTerminated, rc);
  Log(Format('acl grant on data: rc=%d', [rc]));

  // 2) 内嵌运行时的 ._pth：让 python(w).exe 直接把 <app>\src 认成可导入的根
  pth := app + '\runtime\python\python313._pth';
  if FileExists(pth) and not pyFromVenv then
  begin
    // ⚠ 必须带 Lib\site-packages（相对 runtime 目录）：完整离线包里 ddddocr /
    //   onnxruntime / numpy / PIL 都装在那里，漏了它 OCR 就 import 不到
    //   （2026-10-06 由 installer_smoke 抓到：装完 ModuleNotFoundError: ddddocr）。
    // ⚠ 表达式必须写在**同一行**：以 `#13` 开头的续行会被 Inno 预处理当成指令
    //   （"Unknown preprocessor directive"，与以 `[` 开头被当节标签是同一类坑）。
    WriteUtf8(pth, 'python313.zip' + #13#10 + '.' + #13#10 + 'Lib\site-packages' + #13#10 + app + '\src' + #13#10);
    Log('._pth rewritten with Lib\site-packages + ' + app + '\src');
  end;

  // 3) python_path.txt（安装.bat 的同一语义：写 pythonw 单行）
  WriteUtf8(app + '\data\python_path.txt', pyw + #13#10);
  Log('python_path.txt written');

  // 4) 再次尝试停旧守望（覆盖文件后；幂等；失败不拦）
  StopOldWatch();

  // 4b) 启动前清掉陈旧 api.json —— 保证下面等到的 api.json 必然属于**本次启动**。
  //     为什么不这么做会出事：原地覆盖安装时上一版留下的 data\api.json 还在，
  //     而 WaitForApiJson 只判"文件是否存在"，于是后端根本没起来也会**假通过**。
  //     只删这一个文件；campus.db / config / 凭据 / 设置 / autologin.log 一概不动。
  api := app + '\data\api.json';
  if FileExists(api) then
  begin
    DeleteFile(api);
    Log('stale api.json removed before backend self-check');
  end;

  // 5) 注册计划任务 —— 与 安装.bat 逐字相同的动作
  //    ⚠ CASE B（下面探到已有守望）时这里**照常执行**：它把开机任务改指本次安装的
  //      版本，重启后旧 watcher 就不会再被拉起 —— CASE B 的提示正依赖这一点。
  //      真正要跳过的是 /Run（已有守望时再 Run 一个只会 ERROR_ALREADY_EXISTS 静默退出）。
  ok := Exec('schtasks.exe',
             '/Create /TN "' + task + '" /TR "\"' + pyw + '\" \"' + app +
             '\src\autologin.py\" --watch" /SC ONLOGON /F',
             app, SW_HIDE, ewWaitUntilTerminated, rc) and (rc = 0);
  Log(Format('schtasks create: ok=%s rc=%d', [B2S(ok), rc]));
  if not ok then
    SelfCheckMsg := 'Task Scheduler registration failed（计划任务注册失败，schtasks rc=' + IntToStr(rc) +
                    '）。请以管理员身份重新运行安装程序。';

  // 5b) 只读探测单实例互斥体 —— 必须在 /Run **之前**（本轮修复的落点）
  mutexRc := ProbeWatchMutex(py);

  // 6) 立即执行一次（守望自带 localhost API，会写 data\api.json）
  //    ⚠ mutexRc=4 → **绝不 /Run**：已有守望在跑，新守望只会静默退出，
  //      安装器接着盲等 45 秒 —— 这正是要修掉的行为。
  if ok and (mutexRc <> 4) then
  begin
    Exec('schtasks.exe', '/Run /TN "' + task + '"', app, SW_HIDE, ewWaitUntilTerminated, rc);
    Log(Format('schtasks run: rc=%d', [rc]));
  end;

  // 7) 起没起来 —— 等 api.json（真由后端生成；绝不预置）
  //    严格三分（2026-10-08）：
  //      CASE B  启动前就发现互斥体被持有 → 立即报告，**不进等待**（绝不盲等 45 秒）
  //      CASE C  没有互斥、/Run 之后等待窗口内仍无 api.json → 真·后端启动失败
  //      CASE A  没有互斥且 api.json 出现 → 通过（再补一次 API 可达性自检）
  if SelfCheckMsg = '' then
  begin
    if mutexRc = 4 then
      // 注意措辞：**安装本身已经成功**（程序文件已复制、开机任务已指向本次版本），
      // 没通过的只是"安装完成后的即时后端自检"。所以这里刻意不写"安装失败"。
      SelfCheckMsg := '检测到另一个 Campus Link 守望正在运行，本次无法立即启动新的守望。' + #13#10 +
        '安装本身已经完成（程序文件已复制，开机任务也已指向本次安装的版本）。' + #13#10 +
        '请先退出旧的 Campus Link 守望，或重启计算机后再启动 Campus Link —— ' +
        '重启后旧版本的守望不会再被开机任务拉起。'
    else if not WaitForApiJson(api, 90) then
      SelfCheckMsg := 'Backend failed to start（等待 45 秒仍未生成 data\api.json）。' + #13#10 +
        BackendLogHint(app)
    else
    begin
      // 8) API 可达性（只读 GET /api/）—— 用产品自己的内嵌解释器做这一项自检
      verifier := ExpandConstant('{tmp}') + '\campus_link_verify.py';
      WriteUtf8(verifier,
        'import json, sys, urllib.request' + #13#10 +
        'd = json.load(open(sys.argv[1], encoding="utf-8"))' + #13#10 +
        'with urllib.request.urlopen("http://127.0.0.1:%d/api/" % int(d["port"]), timeout=8) as r:' + #13#10 +
        '    sys.exit(0 if r.status == 200 else 1)' + #13#10);
      Exec(py, '-E "' + verifier + '" "' + api + '"', app, SW_HIDE, ewWaitUntilTerminated, rc);
      DeleteFile(verifier);
      Log(Format('api reachability: rc=%d', [rc]));
      if rc <> 0 then
        SelfCheckMsg := 'API did not become ready（后端进程在跑，但 127.0.0.1 上的 API 未通过就绪检查）。' + #13#10 +
                        BackendLogHint(app);
    end;
  end;

  // 9) 记录本次安装版本（安装.bat 的同一语义，供下次升级识别）
  WriteUtf8(app + '\data\version.txt', '{#AppVersion}' + #13#10);
  Log('version.txt = {#AppVersion}');
end;

function GetCustomSetupExitCode: Integer;
begin
  // 自检失败（任务没注册 / 后端没起来 / API 未就绪）时，静默安装必须返回非 0
  // —— 批量/自动化场景宁可看到真实失败，也不要"退出码 0 但后端没跑"。
  if SelfCheckMsg <> '' then Result := 1 else Result := 0;
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if (CurPageID = wpReady) and (VersionNote <> '') then
  begin
    // 版本结论显示在"准备安装"页（安装路径零弹窗；静默模式无页面，但日志里有同一结论）
    try
      WizardForm.ReadyMemo.Lines.Add('');
      WizardForm.ReadyMemo.Lines.Add(VersionNote);
    except
    end;
  end;
  if (CurPageID = wpFinished) and (SelfCheckMsg <> '') then
  begin
    // 自检失败时**不许**显示"安装成功"——把完成页文案换成真实错误
    WizardForm.FinishedLabel.Caption :=
      '程序文件已复制，但安装自检未通过：' + #13#10 + #13#10 + SelfCheckMsg + #13#10 + #13#10 +
      '请先按上面的提示处理，再打开 Campus Link。';
  end;
end;

// ---------------------------------------------------------------- 卸载
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  app, py, script, task: String;
  rc: Integer;
  msg: String;
begin
  if CurUninstallStep <> usUninstall then Exit;

  app := ExpandConstant('{app}');
  task := '{#TaskName}';
  py := app + '\runtime\python\python.exe';
  if FileExists(app + '\.venv\Scripts\python.exe') then py := app + '\.venv\Scripts\python.exe';
  script := app + '\src\autologin.py';

  // 1) 停止后台守望（唯一停法）—— 程序文件还在，来得及跑
  if FileExists(script) and FileExists(py) then
  begin
    Exec(py, '-E "' + script + '" --watch-stop', app, SW_HIDE, ewWaitUntilTerminated, rc);
    Log(Format('uninstall: watch-stop rc=%d', [rc]));
  end;
  // 2) 删除计划任务（安装.bat/卸载.bat 的同一命令）
  Exec('schtasks.exe', '/Delete /TN "' + task + '" /F', app, SW_HIDE, ewWaitUntilTerminated, rc);
  Log(Format('uninstall: schtasks delete rc=%d', [rc]));

  // 3) 用户数据：默认保留；两类清理**分开询问**（静默卸载 = 全部保留）
  if not UninstallSilent then
  begin
    MsgBox('即将卸载 {#AppName}。' + #13#10 + #13#10 +
           '将删除：程序文件、计划任务、开始菜单/桌面快捷方式。' + #13#10 +
           '默认保留：配置 config.json、连接历史、日志、以及 {#AppName} 的界面设置。',
           mbInformation, MB_OK);

    if MsgBox('是否同时删除**界面设置与背景图缓存**（%APPDATA%\CampusLink）？' + #13#10 + #13#10 +
              '默认保留（重装后设置还在）。此选项不含账号密码。',
              mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
    begin
      DelTree(ExpandConstant('{userappdata}\CampusLink'), True, True, True);
      Log('uninstall: UI settings removed (explicit yes)');
    end
    else
      Log('uninstall: UI settings kept (default)');

    if MsgBox('是否同时**彻底清除已保存的校园网账号密码**？' + #13#10 + #13#10 +
              '（Windows 凭据库条目 + config.json 里的 DPAPI 密文；此操作不可恢复）' + #13#10 +
              '默认保留；清除后需在界面里重新填写才能自动认证。',
              mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
    begin
      if FileExists(script) and FileExists(py) then
      begin
        Exec(py, '-E "' + script + '" --purge-credentials --yes', app, SW_HIDE,
             ewWaitUntilTerminated, rc);
        Log(Format('uninstall: credential purge rc=%d (explicit yes)', [rc]));
      end
      else
        Log('uninstall: credential purge skipped - interpreter missing');
    end
    else
      Log('uninstall: credentials kept (default)');
  end
  else
    Log('uninstall: silent - all user data kept (default)');
end;
