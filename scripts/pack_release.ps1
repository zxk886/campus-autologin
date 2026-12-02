# Campus Link release packer (2026-10-05, release closure).
#
# Assembles the measured green-directory layout into  <OutDir>\CampusLink-<ver>\
# plus a distributable zip and RELEASE_MANIFEST.json. Enforces:
#   - version consistency: backend PRODUCT_VERSION == UI pubspec version
#   - required files present (backend entry, install/uninstall scripts, UI exe, ...)
#   - forbidden entries absent (data/, tests/, evidence/, docs/, .venv, ...)
#   - secret scan on the FINAL layout (real account / DPAPI magic / dev paths)
#   - no machine-specific absolute paths
#
# Usage:
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\pack_release.ps1 `
#       -BackendRoot <backend repo root> -UiRoot <ui repo root> [-OutDir <dir>]
#
# NOTE: this script does NOT build anything. Run `flutter build windows --release`
# in the UI repo first (the full flow lives in docs/FINAL_RELEASE_AUDIT.md).
# Messages are in English on purpose: the release tooling must not depend on a
# console code page (the product scripts stay Chinese).

param(
    [Parameter(Mandatory = $true)][string]$BackendRoot,
    [Parameter(Mandatory = $true)][string]$UiRoot,
    [string]$OutDir = ""
)

$ErrorActionPreference = "Stop"
$failures = New-Object System.Collections.Generic.List[string]

function Fail([string]$msg) { $script:failures.Add($msg); Write-Host "[FAIL] $msg" }
function Ok([string]$msg)   { Write-Host "[OK]   $msg" }
function Info([string]$msg) { Write-Host "[i]    $msg" }
# .NET hash helper on purpose: Get-FileHash is a module cmdlet and is not always
# resolvable when this script is invoked from another process (smoke harness).
function Get-Sha256([string]$path) {
    $prov = [System.Security.Cryptography.SHA256]::Create()
    $fs = [System.IO.File]::OpenRead($path)
    try { return -join ($prov.ComputeHash($fs) | ForEach-Object { $_.ToString("x2") }) }
    finally { $fs.Dispose(); $prov.Dispose() }
}

$BackendRoot = (Resolve-Path $BackendRoot).Path
$UiRoot      = (Resolve-Path $UiRoot).Path

# ---- 1. version sources (single source on each side) -----------------------
$constantsPath = Join-Path $BackendRoot "src\core\constants.py"
if (-not (Test-Path $constantsPath)) { Fail "missing $constantsPath"; throw "backend constants missing" }
$constants = Get-Content $constantsPath -Raw -Encoding UTF8
if ($constants -notmatch '(?m)^\s*PRODUCT_VERSION\s*=\s*"([0-9]+\.[0-9]+\.[0-9]+)"\s*$') {
    Fail "PRODUCT_VERSION not found in constants.py"
    throw "backend product version missing"
}
$backendVersion = $Matches[1]

$pubspecPath = Join-Path $UiRoot "pubspec.yaml"
if (-not (Test-Path $pubspecPath)) { Fail "missing $pubspecPath"; throw "ui pubspec missing" }
$pubspec = Get-Content $pubspecPath -Raw -Encoding UTF8
if ($pubspec -notmatch '(?m)^version:\s*([0-9]+\.[0-9]+\.[0-9]+)') {
    Fail "version not found in pubspec.yaml"
    throw "ui version missing"
}
$uiVersion = $Matches[1]

Info "backend version = $backendVersion (src/core/constants.py)"
Info "ui version      = $uiVersion (pubspec.yaml)"
if ($backendVersion -ne $uiVersion) {
    Fail "version mismatch: backend $backendVersion vs ui $uiVersion"
    throw "version mismatch"
}
Ok "version consistent: $backendVersion"
$version = $backendVersion

# ---- 2. layout -------------------------------------------------------------
if ($OutDir -eq "") { $OutDir = Join-Path $BackendRoot "release" }
$layout  = Join-Path $OutDir ("CampusLink-" + $version)
$zipPath = Join-Path $OutDir ("CampusLink-" + $version + ".zip")
if (Test-Path $layout)  { Remove-Item $layout  -Recurse -Force }
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
New-Item -ItemType Directory -Path $layout -Force | Out-Null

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

Copy-Tree (Join-Path $BackendRoot "src")     (Join-Path $layout "src")
# The packer itself is a build tool: it must NOT ship (it embeds the scan
# patterns, so shipping it would make every future scan flag its own source).
Copy-Tree (Join-Path $BackendRoot "scripts") (Join-Path $layout "scripts") @("pack_release.ps1")
Copy-Item (Join-Path $BackendRoot "README.md")                $layout -Force
Copy-Item (Join-Path $BackendRoot "README_RELEASE.md")        $layout -Force
Copy-Item (Join-Path $BackendRoot "requirements-release.txt") $layout -Force
Set-Content -Path (Join-Path $layout "VERSION") -Value $version -Encoding Ascii

# ui green dir (the measured artifact)
$uiBuild = Join-Path $UiRoot "build\windows\x64\runner\Release"
if (-not (Test-Path (Join-Path $uiBuild "campus_net.exe"))) {
    Fail "ui release build missing: $uiBuild (run: flutter build windows --release)"
    throw "ui build missing"
}
Copy-Tree $uiBuild (Join-Path $layout "ui")
Ok "layout assembled: $layout"

# ---- 3. required files -----------------------------------------------------
$required = @(
    "src\autologin.py", "scripts\安装.bat", "scripts\卸载.bat",
    "README.md", "README_RELEASE.md", "requirements-release.txt", "VERSION",
    "ui\campus_net.exe", "ui\data\flutter_assets"
)
foreach ($rel in $required) {
    if (Test-Path (Join-Path $layout $rel)) { Ok "required: $rel" }
    else { Fail "required file missing: $rel" }
}

# ---- 4. forbidden entries --------------------------------------------------
$forbidden = @("data", "tests", "test", "evidence", "docs", "tools", ".venv",
               "build", "archive", "dist", ".git", "__pycache__")
foreach ($name in $forbidden) {
    if (Test-Path (Join-Path $layout $name)) { Fail "forbidden entry present: $name" }
    else { Ok "absent: $name" }
}
$pyc = @(Get-ChildItem -LiteralPath $layout -Recurse -Force -Filter "*.pyc" -ErrorAction SilentlyContinue)
if ($pyc.Count -gt 0) { Fail ("*.pyc inside package: " + (($pyc | Select-Object -First 3 | ForEach-Object { $_.FullName }) -join ", ")) }
else { Ok "no *.pyc inside package" }

# ---- 5. secret / dev-path scan on the FINAL layout -------------------------
# The DPAPI magic is allowed only inside src\core\mask.py (its detector regex);
# anywhere else it means a real encrypted blob got shipped.
#
# The "real account number" rule is NOT hardcoded here (hardcoding PII would itself
# leak it into the repo). Instead it is read from the gitignored live config
# ($BackendRoot\data\config.json, field `username`). If the config is absent or has
# no 11-digit account, the rule is skipped with a warning — the scanner still guards
# DPAPI magic and dev paths. The real account therefore lives only in the operator's
# local (untracked) config, never in source or history.
$accountRx = $null
$cfgPath   = Join-Path $BackendRoot "data\config.json"
if (Test-Path $cfgPath) {
    try {
        $cfg = Get-Content -LiteralPath $cfgPath -Raw -Encoding UTF8 -ErrorAction SilentlyContinue | ConvertFrom-Json
        if ($cfg -and ($cfg.username -match '^\d{11}$')) { $accountRx = [regex]::Escape($cfg.username) }
    } catch { }
}
if ($accountRx) { Info "secret scan: real-account rule armed from live config" }
else            { Info "secret scan: real-account rule SKIPPED (no 11-digit account in live config)" }
$patterns = @(
    if ($accountRx) { @{ name = "real account number"; rx = $accountRx } }
    @{ name = "DPAPI ciphertext magic"; rx = [regex]::Escape("AQAAANCMnd8BFdERjHoAwE"); skip = @("\src\core\mask.py") },
    @{ name = "dev path (backend repo)"; rx = [regex]::Escape("D:\campus-autologin") },
    @{ name = "dev path (ui repo)";      rx = [regex]::Escape("ui 1\campus_net_flutter") },
    @{ name = "personal directory";      rx = [regex]::Escape("C:\Users\demo") }
)
$textExt = @(".py", ".md", ".txt", ".bat", ".ps1", ".json", ".yaml", ".yml", ".cfg", ".ini")
$scanned = 0
Get-ChildItem -LiteralPath $layout -Recurse -File -Force | ForEach-Object {
    if ($textExt -notcontains $_.Extension.ToLower()) { return }
    $rel = $_.FullName.Substring($layout.Length)
    $text = Get-Content -LiteralPath $_.FullName -Raw -Encoding UTF8 -ErrorAction SilentlyContinue
    if ($null -eq $text) { return }
    $scanned++
    foreach ($p in $patterns) {
        if ($p.ContainsKey("skip")) {
            $hit = $false
            foreach ($s in $p.skip) { if ($rel -like ("*" + $s)) { $hit = $true } }
            if ($hit) { continue }
        }
        if (([regex]$p.rx).Match($text).Success) {
            Fail ("secret/dev-path hit: '" + $p.name + "' in " + $rel)
        }
    }
}
Ok ("secret/dev-path scan done (text files scanned: $scanned)")

# ---- 6. tree hash + counts -------------------------------------------------
$files     = @(Get-ChildItem -LiteralPath $layout -Recurse -File -Force | Sort-Object FullName)
$sizeBytes = ($files | Measure-Object -Property Length -Sum).Sum
$lines = $files | ForEach-Object {
    $rel = $_.FullName.Substring($layout.Length + 1)
    $h = Get-Sha256 $_.FullName
    "$rel`:$h"
}
$treeInput = [System.Text.Encoding]::UTF8.GetBytes(($lines -join "`n"))
$shaProvider = [System.Security.Cryptography.SHA256]::Create()
$treeHash = -join ($shaProvider.ComputeHash($treeInput) | ForEach-Object { $_.ToString("x2") })
Info ("tree sha256 = " + $treeHash.Substring(0, 16) + "...  size = " + [math]::Round($sizeBytes / 1MB, 1) + " MB  files = " + $files.Count)

# ---- 7. git commits --------------------------------------------------------
function Head([string]$repo) {
    try { return (git -C $repo rev-parse HEAD).Trim() } catch { return "unknown" }
}
$commitBackend = Head $BackendRoot
$commitUi      = Head $UiRoot
Info "backend commit = $commitBackend"
Info "ui commit      = $commitUi"

# ---- 8. manifest -----------------------------------------------------------
$buildTime = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
$manifest = [ordered]@{
    product            = "Campus Link"
    version            = $version
    build_time         = $buildTime
    git_commit_backend = $commitBackend
    git_commit_ui      = $commitUi
    artifact           = ("CampusLink-" + $version + ".zip")
    artifact_sha256    = ""
    tree_sha256        = $treeHash
    size_bytes         = $sizeBytes
    file_count         = $files.Count
}
$manifestPath = Join-Path $layout "RELEASE_MANIFEST.json"
$json = ($manifest | ConvertTo-Json)
[System.IO.File]::WriteAllText($manifestPath, $json)

# ---- 9. zip + zip sha256 ---------------------------------------------------
Compress-Archive -Path (Join-Path $layout "*") -DestinationPath $zipPath -Force
$zipHash = Get-Sha256 $zipPath
$zipSize = (Get-Item -LiteralPath $zipPath).Length

# artifact hash lands in the sidecar AND is printed; the manifest inside the zip
# intentionally carries tree_sha256 (hashing a zip that contains its own hash is circular).
$sidecar = Join-Path $OutDir ("CampusLink-" + $version + ".zip.sha256")
[System.IO.File]::WriteAllText($sidecar, "$zipHash  CampusLink-$version.zip`r`n")
$manifest.artifact_sha256 = $zipHash
[System.IO.File]::WriteAllText($manifestPath, ($manifest | ConvertTo-Json))
Ok ("zip  = $zipPath (" + [math]::Round($zipSize / 1MB, 1) + " MB)")
Ok ("sha256 = $zipHash")

# ---- 10. verdict -----------------------------------------------------------
if ($failures.Count -gt 0) {
    Write-Host ""
    Write-Host ("PACK FAILED: " + $failures.Count + " problem(s)")
    throw "release pack failed"
}
Write-Host ""
Write-Host "PACK OK: CampusLink-$version"
Write-Host ("  layout : " + $layout)
Write-Host ("  zip    : " + $zipPath)
Write-Host ("  sha256 : " + $zipHash)
