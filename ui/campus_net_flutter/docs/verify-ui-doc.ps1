# ============================================================
# Campus Link - UI Doc Drift Guard  (fixed maintenance action)
# ------------------------------------------------------------
# Usage (from project root):
#   powershell -ExecutionPolicy Bypass -File docs\verify-ui-doc.ps1
#
# Purpose: read design tokens + structure counts from CODE (source of
#          truth) and compare against the values recorded in the doc.
#          Outputs OK / DRIFT per item.
# Rule   : on DRIFT, fix the doc "current values" sections first
#          (§2 / §20), then append a record chapter. Do NOT edit code
#          unless the change is an intentional design change.
# NOTE   : ASCII-only output on purpose (PowerShell 5.1 reads scripts
#          as ANSI, non-ASCII text can break parsing).
# ============================================================

$ErrorActionPreference = 'Stop'

# Project root = parent of this script's docs/ folder
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

# ---------- 1. read code truth ----------
$spacingTxt = Get-Content 'lib\design\spacing.dart' -Raw
$colorsTxt  = Get-Content 'lib\design\colors.dart'  -Raw
$typoTxt    = Get-Content 'lib\design\typography.dart' -Raw

function Get-Num($text, $pattern) {
  $m = [regex]::Match($text, $pattern)
  if ($m.Success) { return [double]$m.Groups[1].Value }
  return -1
}

$actual = [ordered]@{
  'sidebarWidth'          = Get-Num $spacingTxt 'sidebarWidth = (\d+)'
  'sidebarWidthCollapsed' = Get-Num $spacingTxt 'sidebarWidthCollapsed = (\d+)'
  'navItemHeight'         = Get-Num $spacingTxt 'navItemHeight = (\d+)'
  'tileHeight'            = Get-Num $spacingTxt 'tileHeight = (\d+)'
  'titleBarHeight'        = Get-Num $spacingTxt 'titleBarHeight = (\d+)'
  'buttonHeight'          = Get-Num $spacingTxt 'buttonHeight = (\d+)'
  'statusOrbSize'         = Get-Num $spacingTxt 'statusOrbSize = (\d+)'
  'primaryButtonWidth'    = Get-Num $spacingTxt 'primaryButtonWidth = (\d+)'
  'primaryButtonHeight'   = Get-Num $spacingTxt 'primaryButtonHeight = (\d+)'
  'compositionShift'      = Get-Num $spacingTxt 'compositionShift = (\d+)'
  'safeZoneDash'          = Get-Num $spacingTxt 'safeZoneDash = (\d+)'
  'safeZoneGap'           = Get-Num $spacingTxt 'safeZoneGap = (\d+)'
  'enhancementDefault'    = Get-Num $typoTxt    'enhancementDefault = ([\d.]+)'
  'sidebarHoverAlpha'     = Get-Num $colorsTxt  'sidebarHoverAlpha = ([\d.]+)'
  'orbRingAlpha'          = Get-Num $colorsTxt  'orbRingAlpha = ([\d.]+)'
  'orbGlassAlpha'         = Get-Num $colorsTxt  'orbGlassAlpha = ([\d.]+)'
  'safeZoneAlpha'         = Get-Num $colorsTxt  'safeZoneAlpha = ([\d.]+)'
  'orbGlowConnected'      = Get-Num $colorsTxt  'orbGlowConnected = ([\d.]+)'
}

# ---------- 2. structure counts ----------
$all  = Get-ChildItem lib -Recurse -Filter *.dart
$pres = Get-ChildItem lib\presentation -Recurse -Filter *.dart
$appx = Get-ChildItem lib\app -Recurse -Filter *.dart

$counts = [ordered]@{
  'dartFiles'        = $all.Count
  'customPainter'    = ($all  | Select-String -Pattern 'extends CustomPainter'   | Measure-Object).Count
  'backdropFilter'   = ($all  | Select-String -Pattern 'BackdropFilter\('        | Measure-Object).Count
  'animController'   = ($all  | Select-String -Pattern 'AnimationController\('   | Measure-Object).Count
  'repeat'           = ($all  | Select-String -Pattern '\.repeat\('              | Measure-Object).Count
  'card'             = ($all  | Select-String -Pattern 'Card\('                  | Measure-Object).Count
  'gridView'         = ($all  | Select-String -Pattern 'GridView'                | Measure-Object).Count
  'dataTable'        = ($all  | Select-String -Pattern 'DataTable\('             | Measure-Object).Count
  'fab'              = ($all  | Select-String -Pattern 'FloatingActionButton'    | Measure-Object).Count
  'hardcodedSize'    = ($pres | Select-String -Pattern 'fontSize:\s*[0-9]'       | Measure-Object).Count
  'hardcodedDur'     = ($pres | Select-String -Pattern 'Duration\(milliseconds'  | Measure-Object).Count
  'hardcodedColorUI' = (($pres + $appx) | Select-String -Pattern 'Color\(0xFF'   | Measure-Object).Count
  'statusStyleRef'   = ($pres | Select-String -Pattern 'StatusStyle'             | Measure-Object).Count
}

# ---------- 3. expected values (recorded in the doc) ----------
$expected = [ordered]@{
  'sidebarWidth'          = 196
  'sidebarWidthCollapsed' = 56
  'navItemHeight'         = 38
  'tileHeight'            = 56
  'titleBarHeight'        = 40
  'buttonHeight'          = 40
  'statusOrbSize'         = 144
  'primaryButtonWidth'    = 240
  'primaryButtonHeight'   = 44
  'compositionShift'      = 24
  'safeZoneDash'          = 4
  'safeZoneGap'           = 4
  'enhancementDefault'    = 0.22
  'sidebarHoverAlpha'     = 0.04
  'orbRingAlpha'          = 0.34
  'orbGlassAlpha'         = 0.04
  'safeZoneAlpha'         = 0.26
  'orbGlowConnected'      = 0.08
}

$expectedCounts = [ordered]@{
  'customPainter'    = 0
  'backdropFilter'   = 1
  'animController'   = 1
  'repeat'           = 0
  'card'             = 0
  'gridView'         = 0
  'dataTable'        = 0
  'fab'              = 0
  'hardcodedSize'    = 0
  'hardcodedDur'     = 0
  'hardcodedColorUI' = 0
  'statusStyleRef'   = 0
}

# ---------- 4. compare and print ----------
$drift = 0

Write-Host ''
Write-Host '=== Campus Link - UI Token Truth Check ===' -ForegroundColor Cyan
foreach ($k in $expected.Keys) {
  $a = $actual[$k]
  $e = $expected[$k]
  if ($a -eq $e) {
    Write-Host ("  OK    {0,-22} = {1}" -f $k, $a) -ForegroundColor DarkGreen
  } else {
    $drift++
    Write-Host ("  DRIFT {0,-22} code={1}  doc={2}" -f $k, $a, $e) -ForegroundColor Red
  }
}

Write-Host ''
Write-Host '=== Structure Count Check ===' -ForegroundColor Cyan
foreach ($k in $expectedCounts.Keys) {
  $a = $counts[$k]
  $e = $expectedCounts[$k]
  if ($a -eq $e) {
    Write-Host ("  OK    {0,-22} = {1}" -f $k, $a) -ForegroundColor DarkGreen
  } else {
    $drift++
    Write-Host ("  DRIFT {0,-22} code={1}  doc={2}" -f $k, $a, $e) -ForegroundColor Red
  }
}

# info: bare-word mentions (comments / doc strings), NOT usage counts
$dtMentions = ($all | Select-String -Pattern 'DataTable' | Measure-Object).Count

Write-Host ''
Write-Host ("=== Dart files (info): {0} ===" -f $counts['dartFiles']) -ForegroundColor DarkGray
Write-Host ("=== DataTable bare mentions incl. comments: {0} (usage must stay 0) ===" -f $dtMentions) -ForegroundColor DarkGray

Write-Host ''
if ($drift -eq 0) {
  Write-Host 'RESULT: NO DRIFT - doc current values match code.' -ForegroundColor Green
  exit 0
} else {
  Write-Host ("RESULT: {0} DRIFT(s) - fix doc current values (sections 2 / 20) first, then append a record chapter." -f $drift) -ForegroundColor Yellow
  exit 1
}
