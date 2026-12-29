[CmdletBinding()]
param(
    [Parameter(Mandatory=$true, Position=0)]
    [string]$InputFile,

    [string]$OutputDir = "",

    # Processing Options
    [ValidateRange(0, 20)]
    [int]$CropPercent = 8,

    [ValidateSet('quality', 'balanced', 'fast')]
    [string]$Preset = 'quality',

    [int]$TargetFPS = 60,

    # Export Formats
    [switch]$YouTube,
    [switch]$TikTok,
    [switch]$Instagram,
    [switch]$Reels,
    [switch]$Cinematic,
    [switch]$AllFormats,

    # Enhancements
    [string]$Watermark = "",
    [string]$Subtitles = "",
    [string]$SfxCsv = "",
    [string]$MusicCsv = "",
    [string]$OverlaysCsv = "",

    # Advanced
    [ValidateRange(1, 8)]
    [int]$MaxParallel = 2,

    [switch]$KeepTemp,
    [switch]$DryRun,
    [switch]$NoOpen,

    [ValidateSet('auto', 'nvenc', 'qsv', 'amf', 'x264')]
    [string]$EncoderPreference = 'auto'
)

$ErrorActionPreference = 'Stop'
if ($OverlaysCsv) {
    throw 'OverlaysCsv is unsupported. Use -Watermark or -Subtitles.'
}
$python = Get-Command python3, python -CommandType Application -ErrorAction SilentlyContinue |
    Select-Object -First 1
if (-not $python) { throw 'Install Python 3 and add it to PATH.' }

$options = @((Join-Path $PSScriptRoot 'video-magic.py'),
    '--crop', $CropPercent, '--preset', $Preset.ToLowerInvariant(),
    '--fps', $TargetFPS, '--parallel', $MaxParallel)
if ($EncoderPreference -ne 'auto') {
    $options += @('--encoder', $EncoderPreference.ToLowerInvariant())
}
$paths = @{
    '--output-dir' = $OutputDir
    '--watermark' = $Watermark
    '--subtitles' = $Subtitles
    '--sfx-csv' = $SfxCsv
    '--music-csv' = $MusicCsv
}
foreach ($key in $paths.Keys) {
    if ($paths[$key]) { $options += @($key, $paths[$key]) }
}
$flags = @{
    '--youtube' = $YouTube
    '--tiktok' = $TikTok
    '--instagram' = $Instagram
    '--reels' = $Reels
    '--cinematic' = $Cinematic
    '--all-formats' = $AllFormats
    '--keep-temp' = $KeepTemp
    '--dry-run' = $DryRun
}
foreach ($key in $flags.Keys) {
    if ($flags[$key]) { $options += $key }
}
$options += @('--', $InputFile)
$files = @(& $python.Source @options)
$status = $LASTEXITCODE
$files
if ($status -eq 0 -and !$DryRun -and !$NoOpen -and $files.Count) {
    Invoke-Item -LiteralPath $files[0]
}
exit $status
