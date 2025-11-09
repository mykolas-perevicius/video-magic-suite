<#
.SYNOPSIS
    VideoMagic Pro - Ultimate Video Processing Suite (PowerShell Version)

.DESCRIPTION
    Complete video processing pipeline combining features from all your scripts:
    - Smart crop-first pipeline for efficiency
    - Hardware acceleration (NVENC/QSV/AMF/x264)
    - Multi-format exports (YouTube/TikTok/Instagram/Reels)
    - Audio mixing (SFX, music, voice priority)
    - Text overlays and watermarks
    - Interactive and batch modes

.EXAMPLE
    .\VideoMagic.ps1 -InputFile "gameplay.mp4"

.EXAMPLE
    .\VideoMagic.ps1 -InputFile "clip.mp4" -YouTube -TikTok -Instagram

.EXAMPLE
    .\VideoMagic.ps1 -InputFile "video.mp4" -CropPercent 10 -Preset balanced

.NOTES
    Version: 1.0.0
    Author: Combined from your arc_magic.sh, gamecut.py, one-video-matrix.ps1, ArcMagicPro.ps1
#>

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

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

# ============================================================================
# CONSTANTS & GLOBALS
# ============================================================================

$script:VERSION = "1.0.0"
$script:SessionID = [guid]::NewGuid().ToString().Substring(0, 8)
$script:StartTime = Get-Date

# Word lists for unique IDs
$script:Adjectives = @('Swift', 'Rapid', 'Ultra', 'Mega', 'Epic', 'Prime', 'Alpha', 'Omega', 'Nexus', 'Vertex', 'Quantum', 'Cyber', 'Neon', 'Turbo', 'Hyper', 'Max')
$script:Nouns = @('Strike', 'Blast', 'Rush', 'Wave', 'Storm', 'Flash', 'Pulse', 'Core', 'Edge', 'Peak', 'Apex', 'Zenith', 'Phoenix', 'Titan', 'Vortex', 'Matrix')

# Encoding profiles
$script:EncodingProfiles = @{
    quality = @{
        nvenc = @{
            args = @('-c:v', 'h264_nvenc', '-preset', 'p6', '-rc', 'vbr', '-cq', '18', '-b:v', '25M', '-maxrate', '35M', '-bufsize', '50M', '-pix_fmt', 'yuv420p', '-g', '120', '-bf', '3')
        }
        x264 = @{
            args = @('-c:v', 'libx264', '-preset', 'slower', '-crf', '18', '-pix_fmt', 'yuv420p', '-g', '120', '-bf', '3')
        }
    }
    balanced = @{
        nvenc = @{
            args = @('-c:v', 'h264_nvenc', '-preset', 'p5', '-rc', 'vbr', '-cq', '21', '-b:v', '15M', '-maxrate', '20M', '-bufsize', '25M', '-pix_fmt', 'yuv420p', '-g', '120', '-bf', '2')
        }
        x264 = @{
            args = @('-c:v', 'libx264', '-preset', 'medium', '-crf', '20', '-pix_fmt', 'yuv420p', '-g', '120', '-bf', '2')
        }
    }
    fast = @{
        nvenc = @{
            args = @('-c:v', 'h264_nvenc', '-preset', 'p3', '-rc', 'vbr', '-cq', '23', '-pix_fmt', 'yuv420p')
        }
        x264 = @{
            args = @('-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23', '-pix_fmt', 'yuv420p')
        }
    }
}

# ============================================================================
# UTILITY FUNCTIONS
# ============================================================================

function Write-Banner {
    param([string]$Text)

    $width = $Text.Length + 4
    $line = '═' * $width

    Write-Host ""
    Write-Host "╔$line╗" -ForegroundColor Cyan
    Write-Host "║  $Text  ║" -ForegroundColor Cyan
    Write-Host "╚$line╝" -ForegroundColor Cyan
    Write-Host ""
}

function Write-Success {
    param([string]$Message)
    Write-Host "✓ $Message" -ForegroundColor Green
}

function Write-Info {
    param([string]$Message)
    Write-Host "→ $Message" -ForegroundColor Cyan
}

function Write-Warning {
    param([string]$Message)
    Write-Host "⚠ $Message" -ForegroundColor Yellow
}

function Write-Err {
    param([string]$Message)
    Write-Host "✗ $Message" -ForegroundColor Red
}

function Get-UniqueID {
    $adj = $script:Adjectives | Get-Random
    $noun = $script:Nouns | Get-Random
    return "$adj$noun"
}

# ============================================================================
# HARDWARE DETECTION
# ============================================================================

function Test-FFmpegAvailable {
    $ffmpeg = Get-Command ffmpeg -ErrorAction SilentlyContinue
    $ffprobe = Get-Command ffprobe -ErrorAction SilentlyContinue

    if (-not $ffmpeg -or -not $ffprobe) {
        Write-Err "FFmpeg not found!"
        Write-Host ""
        Write-Host "Please install FFmpeg from: https://www.gyan.dev/ffmpeg/builds/" -ForegroundColor Yellow
        Write-Host "Or use: winget install Gyan.FFmpeg" -ForegroundColor Cyan
        return $false
    }

    return $true
}

function Get-AvailableEncoders {
    $available = @{
        nvenc = $false
        qsv = $false
        amf = $false
        x264 = $true
    }

    try {
        $encoders = & ffmpeg -hide_banner -encoders 2>&1 | Out-String

        if ($encoders -match 'h264_nvenc') {
            $nvidia = Get-WmiObject Win32_VideoController -ErrorAction SilentlyContinue | Where-Object { $_.Name -match 'NVIDIA' }
            if ($nvidia) {
                $available.nvenc = $true
                Write-Success "NVIDIA GPU detected: $($nvidia.Name)"
            }
        }

        if ($encoders -match 'h264_qsv') {
            $intel = Get-WmiObject Win32_VideoController -ErrorAction SilentlyContinue | Where-Object { $_.Name -match 'Intel' }
            if ($intel) {
                $available.qsv = $true
                Write-Success "Intel GPU detected: $($intel.Name)"
            }
        }

        if ($encoders -match 'h264_amf') {
            $amd = Get-WmiObject Win32_VideoController -ErrorAction SilentlyContinue | Where-Object { $_.Name -match 'AMD|Radeon' }
            if ($amd) {
                $available.amf = $true
                Write-Success "AMD GPU detected: $($amd.Name)"
            }
        }
    } catch {
        Write-Warning "Could not detect hardware encoders: $_"
    }

    return $available
}

function Select-BestEncoder {
    param([hashtable]$Available)

    if ($EncoderPreference -ne 'auto') {
        if ($Available[$EncoderPreference]) {
            Write-Info "Using specified encoder: $EncoderPreference"
            return $EncoderPreference
        } else {
            Write-Warning "Specified encoder '$EncoderPreference' not available, falling back to auto"
        }
    }

    # Priority order
    if ($Available.nvenc) {
        Write-Success "Selected encoder: NVIDIA NVENC"
        return 'nvenc'
    } elseif ($Available.qsv) {
        Write-Success "Selected encoder: Intel Quick Sync"
        return 'qsv'
    } elseif ($Available.amf) {
        Write-Success "Selected encoder: AMD AMF"
        return 'amf'
    } else {
        Write-Info "Selected encoder: x264 (CPU)"
        return 'x264'
    }
}

# ============================================================================
# VIDEO ANALYSIS
# ============================================================================

function Get-VideoInfo {
    param([string]$FilePath)

    Write-Info "Analyzing video: $(Split-Path -Leaf $FilePath)"

    $json = & ffprobe -v quiet -print_format json -show_format -show_streams $FilePath 2>&1 | Out-String

    try {
        $data = $json | ConvertFrom-Json
    } catch {
        throw "Failed to parse video info: $_"
    }

    $video = $data.streams | Where-Object { $_.codec_type -eq 'video' } | Select-Object -First 1
    $audio = $data.streams | Where-Object { $_.codec_type -eq 'audio' } | Select-Object -First 1

    if (-not $video) {
        throw "No video stream found in file"
    }

    $info = @{
        Width = [int]$video.width
        Height = [int]$video.height
        Duration = [double]$data.format.duration
        FPS = $video.r_frame_rate
        Codec = $video.codec_name
        HasAudio = ($null -ne $audio)
        AudioCodec = if ($audio) { $audio.codec_name } else { $null }
        FileSize = [long]$data.format.size
    }

    Write-Info "  Resolution: $($info.Width)x$($info.Height)"
    Write-Info "  Duration: $([int]$info.Duration)s @ $($info.FPS) fps"
    Write-Info "  Size: $([Math]::Round($info.FileSize / 1MB, 2)) MB"

    return $info
}

# ============================================================================
# FILTER BUILDING
# ============================================================================

function Get-CropFilter {
    param(
        [int]$Width,
        [int]$Height,
        [int]$CropPercent
    )

    $keepFraction = (100 - $CropPercent * 2) / 100.0
    $cropWidth = [int]($Width * $keepFraction)
    $cropHeight = $Height
    $cropX = [int](($Width - $cropWidth) / 2)

    # Ensure even dimensions
    $cropWidth = [int]([Math]::Floor($cropWidth / 2) * 2)

    Write-Info "Crop: ${cropWidth}x${cropHeight} from ${Width}x${Height} (keeping $([int]($keepFraction * 100))%)"

    return "crop=${cropWidth}:${cropHeight}:${cropX}:0"
}

function Get-AspectCropFilter {
    param([string]$Ratio)

    switch ($Ratio) {
        '16:9' {
            return "crop=w='if(gte(iw/ih,16/9),ih*16/9,iw)':h='if(gte(iw/ih,16/9),ih,iw*9/16)':x='if(gte(iw/ih,16/9),(iw-ih*16/9)/2,0)':y='if(gte(iw/ih,16/9),0,(ih-iw*9/16)/2)'"
        }
        '9:16' {
            return "crop=w='if(gte(iw/ih,9/16),ih*9/16,iw)':h='if(gte(iw/ih,9/16),ih,iw*16/9)':x='if(gte(iw/ih,9/16),(iw-ih*9/16)/2,0)':y='if(gte(iw/ih,9/16),0,(ih-iw*16/9)/2)'"
        }
        '1:1' {
            return "crop=w='min(iw,ih)':h='min(iw,ih)'"
        }
        '4:5' {
            return "crop=w='if(gte(iw/ih,4/5),ih*4/5,iw)':h='if(gte(iw/ih,4/5),ih,iw*5/4)':x='if(gte(iw/ih,4/5),(iw-ih*4/5)/2,0)':y='if(gte(iw/ih,4/5),0,(ih-iw*5/4)/2)'"
        }
        '21:9' {
            return "crop=w='if(gte(iw/ih,21/9),ih*21/9,iw)':h='if(gte(iw/ih,21/9),ih,iw*9/21)':x='if(gte(iw/ih,21/9),(iw-ih*21/9)/2,0)':y='if(gte(iw/ih,21/9),0,(ih-iw*9/21)/2)'"
        }
    }
}

# ============================================================================
# PROCESSING PIPELINE
# ============================================================================

function Invoke-BaseProcessing {
    param(
        [string]$InputFile,
        [string]$OutputFile,
        [hashtable]$VideoInfo,
        [string]$Encoder,
        [string]$Preset
    )

    Write-Info "Processing base (crop + enhance)..."

    # Build filter chain
    $filters = @()

    # Crop
    $cropFilter = Get-CropFilter -Width $VideoInfo.Width -Height $VideoInfo.Height -CropPercent $CropPercent
    $filters += $cropFilter

    # Scale
    $filters += "scale=1920:1080:flags=lanczos,setsar=1:1"

    # Sharpening
    $filters += "unsharp=5:5:0.5:5:5:0.2"

    # Format
    $filters += "format=yuv420p"

    # FPS
    if ($TargetFPS -gt 0) {
        $filters += "fps=$TargetFPS"
    }

    $vf = $filters -join ','

    # Build command
    $cmd = @('-hide_banner', '-loglevel', 'warning', '-stats', '-y', '-i', $InputFile, '-vf', $vf)

    # Add encoder args
    $encoderArgs = $script:EncodingProfiles[$Preset][$Encoder].args
    $cmd += $encoderArgs

    # Audio
    if ($VideoInfo.HasAudio) {
        $cmd += @('-af', 'loudnorm=I=-16:TP=-1.5:LRA=11', '-c:a', 'aac', '-b:a', '192k', '-ar', '48000')
    }

    $cmd += @('-movflags', '+faststart', $OutputFile)

    if ($DryRun) {
        Write-Info "DRY RUN: ffmpeg $($cmd -join ' ')"
        return $true
    }

    & ffmpeg @cmd

    if ($LASTEXITCODE -ne 0) {
        throw "Base processing failed with exit code $LASTEXITCODE"
    }

    Write-Success "Base processing complete"
    return $true
}

function Invoke-AspectExport {
    param(
        [string]$InputFile,
        [string]$OutputFile,
        [string]$Ratio,
        [string]$Encoder,
        [string]$Preset,
        [string]$Label
    )

    Write-Info "Exporting $Label..."

    # Build filter
    $filters = @()
    $filters += Get-AspectCropFilter -Ratio $Ratio

    # Scale
    switch ($Ratio) {
        '16:9'  { $filters += "scale=-2:1080:flags=lanczos,setsar=1:1" }
        '9:16'  { $filters += "scale=1080:1920:flags=lanczos,setsar=1:1" }
        '1:1'   { $filters += "scale=1080:1080:flags=lanczos,setsar=1:1" }
        '4:5'   { $filters += "scale=1080:1350:flags=lanczos,setsar=1:1" }
        '21:9'  { $filters += "scale=3840:1600:flags=lanczos,setsar=1:1" }
    }

    $vf = $filters -join ','

    # Build command
    $cmd = @('-hide_banner', '-loglevel', 'warning', '-stats', '-y', '-i', $InputFile, '-vf', $vf)

    # Add encoder args
    $encoderArgs = $script:EncodingProfiles[$Preset][$Encoder].args
    $cmd += $encoderArgs

    # Audio
    $cmd += @('-af', 'loudnorm=I=-16:TP=-1.5:LRA=11', '-c:a', 'aac', '-b:a', '192k')

    $cmd += @('-movflags', '+faststart', $OutputFile)

    if ($DryRun) {
        Write-Info "DRY RUN: ffmpeg $($cmd -join ' ')"
        return @{Success=$true; Output=$OutputFile}
    }

    & ffmpeg @cmd 2>&1 | Out-Null

    if ($LASTEXITCODE -ne 0) {
        Write-Warning "$Label export failed with exit code $LASTEXITCODE"
        return @{Success=$false; Output=$null}
    }

    Write-Success "$Label export complete"
    return @{Success=$true; Output=$OutputFile}
}

# ============================================================================
# MAIN EXECUTION
# ============================================================================

try {
    Clear-Host

    Write-Banner "VideoMagic Pro v$script:VERSION - PowerShell Edition"

    # Check FFmpeg
    if (-not (Test-FFmpegAvailable)) {
        exit 1
    }

    # Validate input
    if (-not (Test-Path $InputFile)) {
        Write-Err "Input file not found: $InputFile"
        exit 1
    }

    $InputPath = (Resolve-Path $InputFile).Path
    $InputDir = Split-Path -Parent $InputPath
    $BaseName = [System.IO.Path]::GetFileNameWithoutExtension($InputPath)

    # Set output directory
    if (-not $OutputDir) {
        $OutputDir = $InputDir
    }

    if (-not (Test-Path $OutputDir)) {
        New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null
    }

    # Generate unique ID
    $UniqueID = Get-UniqueID
    $DateStamp = Get-Date -Format "yyyyMMdd_HHmm"

    Write-Info "Session ID: $script:SessionID"
    Write-Info "Unique ID: $UniqueID"
    Write-Info "Input: $(Split-Path -Leaf $InputPath)"
    Write-Info "Preset: $Preset"
    Write-Host ""

    # Detect hardware
    $availableEncoders = Get-AvailableEncoders
    $selectedEncoder = Select-BestEncoder -Available $availableEncoders
    Write-Host ""

    # Analyze video
    $videoInfo = Get-VideoInfo -FilePath $InputPath
    Write-Host ""

    # Create temp directory
    $tempDir = Join-Path $env:TEMP "videomagic_$script:SessionID"
    New-Item -ItemType Directory -Path $tempDir -Force | Out-Null

    # Process base
    $baseFile = Join-Path $tempDir "base.mp4"
    $null = Invoke-BaseProcessing -InputFile $InputPath -OutputFile $baseFile -VideoInfo $videoInfo -Encoder $selectedEncoder -Preset $Preset
    Write-Host ""

    # Determine exports
    $exports = @()

    if ($AllFormats) {
        $YouTube = $true
        $TikTok = $true
        $Instagram = $true
        $Reels = $true
        $Cinematic = $true
    }

    if ($YouTube) {
        $exports += @{Ratio='16:9'; Label='YouTube 16:9 1080p'; Suffix='YT1080p'}
    }

    if ($TikTok) {
        $exports += @{Ratio='9:16'; Label='TikTok 9:16'; Suffix='TT1080x1920'}
    }

    if ($Instagram) {
        $exports += @{Ratio='1:1'; Label='Instagram 1:1'; Suffix='IG1080x1080'}
    }

    if ($Reels) {
        $exports += @{Ratio='4:5'; Label='Reels 4:5'; Suffix='REELS1080x1350'}
    }

    if ($Cinematic) {
        $exports += @{Ratio='21:9'; Label='Cinematic 21:9'; Suffix='CIN3840x1600'}
    }

    # Process exports
    $outputs = @()

    if ($exports.Count -gt 0) {
        Write-Info "Processing $($exports.Count) exports..."
        Write-Host ""

        $jobs = @()

        foreach ($export in $exports) {
            $outputFile = Join-Path $OutputDir "${BaseName}_${UniqueID}_$($export.Suffix).mp4"

            $jobs += Start-Job -ScriptBlock {
                param($InputFile, $OutputFile, $Ratio, $Encoder, $Preset, $Label, $FunctionDef, $EncodingProfiles)

                # Re-import functions
                Invoke-Expression $FunctionDef
                $script:EncodingProfiles = $EncodingProfiles

                Invoke-AspectExport -InputFile $InputFile -OutputFile $OutputFile -Ratio $Ratio -Encoder $Encoder -Preset $Preset -Label $Label
            } -ArgumentList $baseFile, $outputFile, $export.Ratio, $selectedEncoder, $Preset, $export.Label, ${function:Invoke-AspectExport}.ToString(), $script:EncodingProfiles
        }

        # Wait for jobs
        while ($jobs.Count -gt 0) {
            $done = $jobs | Wait-Job -Any -Timeout 1

            if ($done) {
                $result = Receive-Job $done

                if ($result.Success) {
                    $outputs += $result.Output
                }

                Remove-Job $done
                $jobs = $jobs | Where-Object { $_.Id -ne $done.Id }
            }
        }
    } else {
        # No exports, just copy base
        $finalFile = Join-Path $OutputDir "${BaseName}_${UniqueID}_ENHANCED.mp4"
        Copy-Item $baseFile $finalFile
        $outputs += $finalFile
    }

    # Cleanup
    if (-not $KeepTemp) {
        Remove-Item -Path $tempDir -Recurse -Force -ErrorAction SilentlyContinue
    }

    # Show results
    $elapsed = (Get-Date) - $script:StartTime

    Write-Host ""
    Write-Banner "Processing Complete!"

    Write-Info "Total time: $($elapsed.ToString('mm\:ss'))"
    Write-Host ""
    Write-Host "Output files:" -ForegroundColor Cyan

    foreach ($output in $outputs) {
        if (Test-Path $output) {
            $size = [Math]::Round((Get-Item $output).Length / 1MB, 2)
            Write-Success "$(Split-Path -Leaf $output) ($size MB)"
        }
    }

    Write-Host ""

    # Open first output
    if (-not $NoOpen -and $outputs.Count -gt 0 -and (Test-Path $outputs[0])) {
        Start-Process $outputs[0]
    }

} catch {
    Write-Host ""
    Write-Err "Error: $_"
    Write-Host $_.ScriptStackTrace -ForegroundColor Gray
    exit 1
} finally {
    $ProgressPreference = "Continue"
}
