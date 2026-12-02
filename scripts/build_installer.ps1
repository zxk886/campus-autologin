# =============================================================================
#  Campus Link — Setup.exe 构建器（Inno Setup 6）
#
#  职责（只做组装 + 编译，不改产品代码）：
#    1. 保证已验证的绿色目录存在：release\CampusLink-<ver>\（缺则调 pack_release.ps1）
#    2. 准备内嵌 Python 运行时（python.org embeddable，缓存于 release\_build\downloads）
#    3. 组装安装器载荷 = 绿色目录 + runtime\python\（tests/docs/evidence/data 等一概不进）
#    4. 用 scripts\installer\campus_link.iss 编译出 release\CampusLink-<ver>-Setup.exe
#    5. 写 .sha256 sidecar；打印 Setup/ZIP 的大小与哈希（供最终报告引用）
#
#  版本单一来源：src\core\constants.py 的 PRODUCT_VERSION（与 UI pubspec 由
#  pack_release.ps1 强制核对一致）。本脚本不复制任何版本号字面量。
#
#  -TestMode：用另一套 AppId / TaskName（CampusNet-AutoLogin-SMOKE）/ 输出名，
#  供隔离冒烟在**不触碰生产计划任务**的前提下安装真 Setup。
# =============================================================================
param(
    [string]$UiRoot   = "",
    [string]$OutDir   = "",
    [string]$CacheDir = "",
    [string]$ISCC     = "",
    [string]$PythonVersion = "3.13.13",
    [switch]$TestMode,
    [switch]$SkipOcr,          # 仅调试用：不装 OCR 运行时（正式发布不要用）
    [switch]$OcrFromVenv       # 跳过 pip download，直接从本机 .venv 拷贝（离线构建路径）
)

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
Add-Type -AssemblyName System.IO.Compression.FileSystem | Out-Null

$RepoRoot = Split-Path -Parent $PSScriptRoot          # scripts\ 的上一级 = 仓库根
if ($OutDir   -eq "") { $OutDir   = Join-Path $RepoRoot "release" }
if ($CacheDir -eq "") { $CacheDir = Join-Path $OutDir "_build" }
$ScriptDir = Join-Path $RepoRoot "scripts"
$IssPath   = Join-Path $ScriptDir "installer\campus_link.iss"

function Ok([string]$m)   { Write-Host "[OK]   $m" }
function Info([string]$m) { Write-Host "[i]    $m" }
function Fail([string]$m) { Write-Host "[X]    $m"; throw $m }

function Get-Sha256([string]$path) {
    $prov = [System.Security.Cryptography.SHA256]::Create()
    $fs = [System.IO.File]::OpenRead($path)
    try { return -join ($prov.ComputeHash($fs) | ForEach-Object { $_.ToString("x2") }) }
    finally { $fs.Dispose(); $prov.Dispose() }
}

function Copy-Tree([string]$src, [string]$dst, [string[]]$excludeNames = @()) {
    New-Item -ItemType Directory -Path $dst -Force | Out-Null
    Get-ChildItem -LiteralPath $src -Force | ForEach-Object {
        if ($excludeNames -contains $_.Name) { return }
        if ($_.PSIsContainer) {
            if ($_.Name -ne "__pycache__") { Copy-Tree $_.FullName (Join-Path $dst $_.Name) $excludeNames }
        } else {
            if ($_.Extension -ne ".pyc") { Copy-Item -LiteralPath $_.FullName -Destination $dst -Force }
        }
    }
}

# ---- 0. 版本（单一来源）-----------------------------------------------------
$constants = Get-Content -Raw -LiteralPath (Join-Path $RepoRoot "src\core\constants.py")
if ($constants -notmatch '(?m)^\s*PRODUCT_VERSION\s*=\s*"([0-9]+\.[0-9]+\.[0-9]+)"\s*$') {
    Fail "PRODUCT_VERSION not found in src\core\constants.py"
}
$version = $Matches[1]
$versionQuad = "$version.0"
Info "product version = $version"

# ---- 1. 绿色目录（缺则先打包）-----------------------------------------------
$layout = Join-Path $OutDir ("CampusLink-" + $version)
$layoutVersion = Join-Path $layout "VERSION"
if (-not (Test-Path -LiteralPath $layoutVersion)) {
    if ($UiRoot -eq "") { Fail "layout missing ($layout) and -UiRoot not given (needed to run pack_release.ps1)" }
    Info "layout missing - running pack_release.ps1 first"
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $ScriptDir "pack_release.ps1") `
        -BackendRoot $RepoRoot -UiRoot $UiRoot
    if ($LASTEXITCODE -ne 0) { Fail "pack_release.ps1 failed" }
}
$layoutVer = (Get-Content -Raw -LiteralPath $layoutVersion).Trim()
if ($layoutVer -ne $version) { Fail "layout VERSION ($layoutVer) != $version" }
Ok "layout: $layout"

# ---- 2. 内嵌运行时（下载缓存 + 解压）----------------------------------------
$dl = Join-Path $CacheDir "downloads"
New-Item -ItemType Directory -Path $dl -Force | Out-Null
$zipName = "python-$PythonVersion-embed-amd64.zip"
$zipPath = Join-Path $dl $zipName
if (-not (Test-Path -LiteralPath $zipPath)) {
    $url = "https://www.python.org/ftp/python/$PythonVersion/$zipName"
    Info "downloading $url"
    Invoke-WebRequest -Uri $url -OutFile $zipPath -UseBasicParsing
}
$zipSize = (Get-Item -LiteralPath $zipPath).Length
if ($zipSize -lt 1MB) { Fail "embedded runtime zip too small ($zipSize bytes): $zipPath" }
$zipHash = Get-Sha256 $zipPath
Ok ("embedded runtime: python {0} ({1:N1} MB, sha256 {2}...)" -f $PythonVersion, ($zipSize / 1MB), $zipHash.Substring(0, 16))
Info "runtime source: https://www.python.org/ftp/python/$PythonVersion/$zipName"

# ---- 3. 组装载荷 ------------------------------------------------------------
$payload = Join-Path $CacheDir "payload"
if (Test-Path -LiteralPath $payload) { Remove-Item -LiteralPath $payload -Recurse -Force }
Copy-Tree $layout $payload
$rtDst = Join-Path $payload "runtime\python"
New-Item -ItemType Directory -Path $rtDst -Force | Out-Null
[System.IO.Compression.ZipFile]::ExtractToDirectory($zipPath, $rtDst)
if (-not (Test-Path -LiteralPath (Join-Path $rtDst "pythonw.exe"))) { Fail "pythonw.exe missing after extraction" }
if (-not (Test-Path -LiteralPath (Join-Path $payload "ui\campus_net.exe"))) { Fail "ui\campus_net.exe missing in payload" }
if (-not (Test-Path -LiteralPath (Join-Path $payload "src\autologin.py"))) { Fail "src\autologin.py missing in payload" }

# ---- 3b. OCR 运行时（ddddocr + onnxruntime + 闭包）---------------------------
# 依赖闭包来自 **实测**（2026-10-06，Python 3.13.13 + 真图识别验证）：
#   ddddocr 1.6.1 · onnxruntime 1.30.0 · numpy 2.5.3 · pillow 12.3.0 · cv2(自带瘦身桩)
# onnxruntime 1.30 元数据声明的 flatbuffers/protobuf/packaging 与 sympy(extra) 在
# **导入 + 载模型 + 推理** 全链路上实测为不必要（删掉后 rc=0），故不打包。
# cv2：ddddocr 的 detection/slide/preprocessing 模块在**模块级**执行
#   `cv2 = safe_import_opencv()`，但产品只用 `DdddOcr(show_ad=False).classification()`，
#   从不调用 cv2 函数 —— 项目在 venv 里即以此"瘦身桩"运行并通过了 OCR 基准；
#   这里**复刻同一桩**（避免为死代码背 60+ MiB 的 OpenCV）。要装完整 OpenCV：
#   删掉本节的 shim 写入并加入 opencv-python==5.0.0.93 即可（-SkipOcr 则是完全不带 OCR）。
if (-not $SkipOcr) {
    $pins = [ordered]@{
        "ddddocr"     = "1.6.1"
        "onnxruntime" = "1.30.0"
        "numpy"       = "2.5.3"
        "pillow"      = "12.3.0"
    }
    $spDir = Join-Path $rtDst "Lib\site-packages"
    New-Item -ItemType Directory -Path $spDir -Force | Out-Null
    $wheels = Join-Path $CacheDir "wheels"
    New-Item -ItemType Directory -Path $wheels -Force | Out-Null

    $pinList = @()
    foreach ($k in $pins.Keys) { $pinList += ("{0}=={1}" -f $k, $pins[$k]) }
    Info ("ocr pins: " + ($pinList -join ", "))

    $useVenv = $OcrFromVenv.IsPresent
    if (-not $useVenv) {
        $pipPy = $null; $pipPre = @()
        $venvPy = Join-Path $RepoRoot ".venv\Scripts\python.exe"
        if (Test-Path -LiteralPath $venvPy) { $pipPy = $venvPy }
        elseif (Get-Command python -ErrorAction SilentlyContinue) { $pipPy = (Get-Command python).Source }
        elseif (Get-Command py -ErrorAction SilentlyContinue) { $pipPy = (Get-Command py).Source; $pipPre = @("-3") }
        if ($null -eq $pipPy) {
            Info "no pip-capable interpreter found - falling back to local .venv copy"
            $useVenv = $true
        } else {
            $missing = $false
            foreach ($k in $pins.Keys) {
                $wh = Get-ChildItem -LiteralPath $wheels -Filter ("{0}-{1}-*.whl" -f $k, $pins[$k]) -ErrorAction SilentlyContinue
                if (-not $wh) { $missing = $true }
            }
            if ($missing) {
                Info "downloading pinned wheels (cached in $wheels)"
                # ⚠ PS 5.1：$ErrorActionPreference=Stop 时，native 命令往 stderr 写一行就会
                #   变成终止错误（pip 的 "ERROR: ..." 正是 stderr）—— 必须临时降级成 Continue，
                #   否则永远走不到下面的回退分支（2026-10-06 实测被卡在这里）。
                $oldEap = $ErrorActionPreference
                $ErrorActionPreference = "Continue"
                $indexes = @($null, "https://pypi.org/simple")
                foreach ($idx in $indexes) {
                    $pipArgs = @("-m", "pip", "download", "--no-deps", "--only-binary=:all:",
                                 "--disable-pip-version-check", "-d", $wheels)
                    if ($idx) { $pipArgs += @("--index-url", $idx) }
                    $pipArgs += $pinList
                    if ($idx) { Info ("  trying index: " + $idx) }
                    & $pipPy @pipPre @pipArgs 2>&1 | ForEach-Object { Write-Host "    $_" }
                    if ($LASTEXITCODE -eq 0) {
                        $missing = $false
                        foreach ($k in $pins.Keys) {
                            $wh = Get-ChildItem -LiteralPath $wheels -Filter ("{0}-{1}-*.whl" -f $k, $pins[$k]) -ErrorAction SilentlyContinue
                            if (-not $wh) { $missing = $true }
                        }
                        if (-not $missing) { break }
                    }
                }
                $ErrorActionPreference = $oldEap
                if ($missing) {
                    Info "pip download failed - falling back to local .venv copy (offline path)"
                    $useVenv = $true
                }
            } else {
                Info "pinned wheels already cached"
            }
        }
    }

    if ($useVenv) {
        $venvSite = Join-Path $RepoRoot ".venv\Lib\site-packages"
        if (-not (Test-Path -LiteralPath $venvSite)) { Fail "OCR wheels unavailable and no local .venv to copy from" }
        # 版本核对：venv 里的 dist-info 必须与 pin 一致，否则拒绝（不猜版本）
        foreach ($k in $pins.Keys) {
            $found = Get-ChildItem -LiteralPath $venvSite -Directory -Filter ("{0}-{1}.dist-info" -f $k, $pins[$k]) -ErrorAction SilentlyContinue
            if (-not $found) { Fail ("local .venv has no {0}=={1} (refusing to guess versions)" -f $k, $pins[$k]) }
        }
        $copyNames = @("ddddocr", "onnxruntime", "numpy", "numpy.libs", "PIL") +
                     @(($pins.Keys | ForEach-Object { "{0}-{1}.dist-info" -f $_, $pins[$_] }))
        foreach ($n in $copyNames) {
            $src = Join-Path $venvSite $n
            if (-not (Test-Path -LiteralPath $src)) { Fail "missing in .venv: $n" }
            $dst = Join-Path $spDir $n
            if (Test-Path -LiteralPath $dst) { Remove-Item -LiteralPath $dst -Recurse -Force }
            Copy-Item -LiteralPath $src -Destination $dst -Recurse
        }
        # 清掉可能被复制进来的 __pycache__/*.pyc（发布洁净度）
        Get-ChildItem -LiteralPath $spDir -Recurse -Force -Directory |
            Where-Object { $_.Name -eq "__pycache__" } | Remove-Item -Recurse -Force
        Get-ChildItem -LiteralPath $spDir -Recurse -Force -File |
            Where-Object { $_.Extension -eq ".pyc" } | Remove-Item -Force
        Ok "ocr runtime copied from .venv (pinned versions verified)"
    } else {
        foreach ($k in $pins.Keys) {
            $wh = Get-ChildItem -LiteralPath $wheels -Filter ("{0}-{1}-*.whl" -f $k, $pins[$k]) -ErrorAction SilentlyContinue
            if (-not $wh) { Fail ("wheel missing for {0}=={1}" -f $k, $pins[$k]) }
            [System.IO.Compression.ZipFile]::ExtractToDirectory($wh.FullName, $spDir)
        }
        Ok "ocr runtime unpacked from pinned wheels"
    }

    # 剥离 __pycache__/*.pyc（有些 wheel 自带；发布洁净度要求）
    Get-ChildItem -LiteralPath $spDir -Recurse -Force -Directory -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -eq "__pycache__" } | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    Get-ChildItem -LiteralPath $spDir -Recurse -Force -File -ErrorAction SilentlyContinue |
        Where-Object { $_.Extension -eq ".pyc" } | Remove-Item -Force -ErrorAction SilentlyContinue

    # ddddocr 只留默认路径真正加载的模型（与产品验证过的环境逐字一致）：
    #   model_loader.load_ocr_model():  old=False,beta=False → common_old.onnx（默认，产品路径）
    #                                   beta=True           → common.onnx     （51.6 MB，不用）
    #                                   det=True            → common_det.onnx （19.2 MB，不用）
    $ddModelDir = Join-Path $spDir "ddddocr"
    foreach ($unused in @("common.onnx", "common_det.onnx")) {
        $p = Join-Path $ddModelDir $unused
        if (Test-Path -LiteralPath $p) {
            $mb = (Get-Item -LiteralPath $p).Length / 1MB
            Remove-Item -LiteralPath $p -Force
            Info ("trimmed unused model: {0} ({1:N1} MB - only beta=/det= paths use it)" -f $unused, $mb)
        }
    }
    if (-not (Test-Path -LiteralPath (Join-Path $ddModelDir "common_old.onnx"))) {
        Fail "ddddocr common_old.onnx missing (the default classification model)"
    }

    # cv2 瘦身桩（与产品验证环境逐字同源；见本节顶部说明）
    $shimDir = Join-Path $spDir "cv2"
    New-Item -ItemType Directory -Path $shimDir -Force | Out-Null
    $shimText = @'
# Minimal OpenCV stub (campus-autologin slimming).
# ddddocr's default classification path only needs `import cv2` to succeed;
# it never calls a cv2 function. Paths that do use cv2 (detection / slide /
# pre-processing) are not used by this project, so this raises if invoked.
def __getattr__(name):
    raise AttributeError(
        'cv2 is not included in this trimmed build (tried: %s)' % name)
'@
    [System.IO.File]::WriteAllText((Join-Path $shimDir "__init__.py"), $shimText)
    # opencv-python 的 dist-info：仅作版本可见性（实际不装二进制）
    $ocvDi = Join-Path $spDir "opencv_python-5.0.0.93.dist-info"
    if (-not (Test-Path -LiteralPath $ocvDi)) {
        New-Item -ItemType Directory -Path $ocvDi -Force | Out-Null
        [System.IO.File]::WriteAllText((Join-Path $ocvDi "METADATA"),
            "Metadata-Version: 2.1`r`nName: opencv-python`r`nVersion: 5.0.0.93`r`n" +
            "Summary: trimmed build - cv2 API intentionally absent (see cv2/__init__.py)`r`n")
    }

    # 构建期自证：staging runtime 必须能 import + 初始化 + 真图识别（失败即拒绝打包）
    $spFiles = (Get-ChildItem -LiteralPath $spDir -Recurse -Force -File)
    $spSize = ($spFiles | Measure-Object Length -Sum).Sum
    Info ("ocr site-packages: {0} files, {1:N1} MB" -f $spFiles.Count, ($spSize / 1MB))

    $verifyPy = Join-Path $CacheDir "_ocr_verify.py"
    $verifySrc = @'
import io as _io, json, os, sys, time, importlib.metadata as md
t0 = time.perf_counter()
import ddddocr
t1 = time.perf_counter()
import onnxruntime as ort
t2 = time.perf_counter()
eng = ddddocr.DdddOcr(show_ad=False)
t3 = time.perf_counter()
img_path = sys.argv[1] if len(sys.argv) > 1 else ""
if img_path and os.path.isfile(img_path):
    img = open(img_path, "rb").read(); src = "fixture:" + os.path.basename(img_path)
else:
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (120, 40), "white"); ImageDraw.Draw(im).text((8, 8), "A1B2", fill="black")
    buf = _io.BytesIO(); im.save(buf, "PNG"); img = buf.getvalue(); src = "synthetic"
t4 = time.perf_counter()
res = eng.classification(img)
t5 = time.perf_counter()
print(json.dumps({
    "ddddocr": md.version("ddddocr"), "onnxruntime": ort.__version__,
    "numpy": md.version("numpy"), "pillow": md.version("pillow"),
    "providers": ort.get_available_providers(),
    "import_ddddocr_s": round(t1 - t0, 3), "init_s": round(t3 - t2, 3),
    "classify_s": round(t5 - t4, 3), "image": src, "result": repr(res)[:40],
}, ensure_ascii=False))
'@
    [System.IO.File]::WriteAllText($verifyPy, $verifySrc)

    # staging 自己的 ._pth（安装器在安装时会按 <app> 路径重写 —— 这里只为构建期自证）
    $stagePth = Join-Path $rtDst "python313._pth"
    [System.IO.File]::WriteAllText($stagePth,
        ("python313.zip`r`n.`r`nLib\site-packages`r`n{0}\src`r`n" -f $payload))

    $fixture = Join-Path $RepoRoot "evidence\ocr-benchmark-2026-10-04-expanded\samples\f001.jpg"
    $vArgs = @("-B", "-E", $verifyPy)          # -B：自证不许写 __pycache__（发布洁净度）
    if (Test-Path -LiteralPath $fixture) { $vArgs += $fixture }
    $vOut = & (Join-Path $rtDst "python.exe") @vArgs 2>&1
    $vRc = $LASTEXITCODE
    Write-Host ("    " + ($vOut -join " "))
    if ($vRc -ne 0) { Fail "OCR runtime self-test failed (rc=$vRc)" }
    Ok "ocr runtime self-test passed (import + DdddOcr init + classification)"

    # 兜底：即便有 -B，个别第三方模块仍可能落盘缓存 → 校验完再彻底剥离一次
    Get-ChildItem -LiteralPath $rtDst -Recurse -Force -Directory -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -eq "__pycache__" } | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    Get-ChildItem -LiteralPath $rtDst -Recurse -Force -File -ErrorAction SilentlyContinue |
        Where-Object { $_.Extension -eq ".pyc" } | Remove-Item -Force -ErrorAction SilentlyContinue
}

# 载荷洁净度（与 pack_release.ps1 同口径；安装器包内也不许出现这些）
# ⚠ 分两级：**根层**禁止 data/tests/... 这些"仓库目录"；递归只禁 __pycache__/.git/*.pyc
#   —— `ui\data\` 是 Flutter 运行时的合法目录（app.so/icudtl.dat），不是用户数据。
$rootForbidden = @("data", "tests", "test", "evidence", "docs", "tools", ".venv", "build",
                   "archive", "dist", ".git")
$bad = @()
foreach ($f in $rootForbidden) {
    if (Test-Path -LiteralPath (Join-Path $payload $f)) { $bad += $f }
}
if (Get-ChildItem -LiteralPath $payload -Recurse -Force -Directory |
    Where-Object { $_.Name -eq "__pycache__" -or $_.Name -eq ".git" }) { $bad += "__pycache__/.git (recursive)" }
if (Get-ChildItem -LiteralPath $payload -Recurse -Force -File | Where-Object { $_.Extension -eq ".pyc" }) { $bad += "*.pyc" }
if ($bad.Count -gt 0) { Fail ("payload contains forbidden entries: " + ($bad -join ", ")) }
$payloadFiles = (Get-ChildItem -LiteralPath $payload -Recurse -Force -File).Count
$payloadSize = (Get-ChildItem -LiteralPath $payload -Recurse -Force -File | Measure-Object Length -Sum).Sum
Ok ("payload assembled: $payloadFiles files, {0:N1} MB" -f ($payloadSize / 1MB))

# ---- 4. 图标 ----------------------------------------------------------------
$icon = Join-Path $CacheDir "app_icon.ico"
if ($UiRoot -ne "") {
    $iconSrc = Join-Path $UiRoot "windows\runner\resources\app_icon.ico"
    if (-not (Test-Path -LiteralPath $iconSrc)) { Fail "app icon missing: $iconSrc" }
    Copy-Item -LiteralPath $iconSrc -Destination $icon -Force
} elseif (-not (Test-Path -LiteralPath $icon)) {
    Fail "no icon: pass -UiRoot or pre-place $icon"
}

# ---- 5. ISCC ---------------------------------------------------------------
$isccCandidates = @(
    $ISCC,
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe"
) | Where-Object { $_ -ne "" }
$isccExe = $null
foreach ($c in $isccCandidates) { if (Test-Path -LiteralPath $c) { $isccExe = $c; break } }
if ($null -eq $isccExe) {
    $cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($cmd) { $isccExe = $cmd.Source }
}
if ($null -eq $isccExe) { Fail "ISCC.exe not found (install Inno Setup 6 or pass -ISCC)" }
Ok "ISCC: $isccExe"

# ---- 6. 编译 ---------------------------------------------------------------
# .iss 必须是 UTF-8 **带 BOM**（否则 ISCC 按 ANSI 读，中文全乱）
$issBytes = [System.IO.File]::ReadAllBytes($IssPath)
if (-not ($issBytes.Length -ge 3 -and $issBytes[0] -eq 0xEF -and $issBytes[1] -eq 0xBB -and $issBytes[2] -eq 0xBF)) {
    [System.IO.File]::WriteAllBytes($IssPath, ([byte[]](0xEF, 0xBB, 0xBF) + $issBytes))
    Info "added UTF-8 BOM to campus_link.iss"
}

$appId = "{{8F5D2A61-3C4E-4B7A-9C1D-2E5F7A9B0C31}"
$taskName = "CampusNet-AutoLogin"
$setupName = "CampusLink-$version-Setup"
if ($TestMode) {
    $appId = "{{8F5D2A61-3C4E-4B7A-9C1D-2E5F7A9B0C32}"
    $taskName = "CampusNet-AutoLogin-SMOKE"
    $setupName = "CampusLink-$version-Setup-smoke"
    Info "TEST MODE: appid/task/output use smoke variants"
}

$isccArgs = @(
    "/Qp",
    "/DAppVersion=$version",
    "/DAppVersionQuad=$versionQuad",
    "/DAppId=$appId",
    "/DTaskName=$taskName",
    "/DPayloadDir=$payload",
    "/DOutputDir=$OutDir",
    "/DOutputBaseFilename=$setupName",
    "/DIconFile=$icon",
    (Join-Path $ScriptDir "installer\campus_link.iss")
)
& $isccExe @isccArgs | Write-Host
if ($LASTEXITCODE -ne 0) { Fail "ISCC failed (rc=$LASTEXITCODE)" }

$setupPath = Join-Path $OutDir ($setupName + ".exe")
if (-not (Test-Path -LiteralPath $setupPath)) { Fail "setup not produced: $setupPath" }
$setupSize = (Get-Item -LiteralPath $setupPath).Length
$setupHash = Get-Sha256 $setupPath

$sidecar = Join-Path $OutDir ($setupName + ".exe.sha256")
[System.IO.File]::WriteAllText($sidecar, "$setupHash  $setupName.exe`r`n", [System.Text.Encoding]::ASCII)

$zipPath2 = Join-Path $OutDir ("CampusLink-" + $version + ".zip")
if (Test-Path -LiteralPath $zipPath2) {
    $zs = (Get-Item -LiteralPath $zipPath2).Length
    $zh = Get-Sha256 $zipPath2
    Info ("zip   : {0}  {1:N1} MB  sha256 {2}" -f $zipPath2, ($zs / 1MB), $zh)
}

Write-Host ""
Ok ("SETUP OK: " + $setupName + ".exe")
Write-Host ("  setup  : {0}" -f $setupPath)
Write-Host ("  size   : {0:N1} MB ({1} bytes)" -f ($setupSize / 1MB), $setupSize)
Write-Host ("  sha256 : {0}" -f $setupHash)
Write-Host ("  sidecar: {0}" -f $sidecar)

# ---- 7. 体积记账（§十/§十一/§二十四：raw / embedded / installed 三者分开报）----
$payFiles = Get-ChildItem -LiteralPath $payload -Recurse -Force -File
$rtFiles = Get-ChildItem -LiteralPath $rtDst -Recurse -Force -File
$siteFiles = Get-ChildItem -LiteralPath (Join-Path $rtDst "Lib\site-packages") -Recurse -Force -File -ErrorAction SilentlyContinue
$layoutFiles = Get-ChildItem -LiteralPath $layout -Recurse -Force -File
$sum = { param($x) if ($x) { ($x | Measure-Object Length -Sum).Sum } else { 0 } }
Write-Host ""
Write-Host "---- size accounting (MB = MiB) ----"
Write-Host ("  payload (installed program+runtime) : {0,8:N1} MB  {1} files" -f ((& $sum $payFiles) / 1MB), $payFiles.Count)
Write-Host ("    layout  (src/ui/scripts/docs)     : {0,8:N1} MB  {1} files" -f ((& $sum $layoutFiles) / 1MB), $layoutFiles.Count)
Write-Host ("    runtime (python + ocr)            : {0,8:N1} MB  {1} files" -f ((& $sum $rtFiles) / 1MB), $rtFiles.Count)
if ($siteFiles) {
    Write-Host ("      ocr site-packages               : {0,8:N1} MB  {1} files" -f ((& $sum $siteFiles) / 1MB), $siteFiles.Count)
    foreach ($k in @("ddddocr", "onnxruntime", "numpy", "numpy.libs", "PIL")) {
        $d = Get-ChildItem -LiteralPath (Join-Path $rtDst "Lib\site-packages\$k") -Recurse -Force -File -ErrorAction SilentlyContinue
        if ($d) { Write-Host ("        {0,-12}                    : {1,8:N1} MB  {2} files" -f $k, ((& $sum $d) / 1MB), $d.Count) }
    }
}
Write-Host ("  setup.exe (compressed)              : {0,8:N1} MB" -f ($setupSize / 1MB))
