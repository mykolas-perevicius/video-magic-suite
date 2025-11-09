#!/usr/bin/env python3
"""
VideoMagic Pro - MAXIMUM QUALITY Edition
Optimized for high-end hardware with NVIDIA GPU

Focus: Near-lossless quality, maximum performance utilization
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Dict, List, Tuple

try:
    from rich import print as rprint
    from rich.console import Console
    from rich.panel import Panel
    from rich.progress import Progress, SpinnerColumn, BarColumn, TextColumn, TimeElapsedColumn
    from rich.table import Table
    RICH_AVAILABLE = True
    console = Console()
except ImportError:
    RICH_AVAILABLE = False
    console = None
    rprint = print

VERSION = "1.0.0-MAX"

# Maximum quality encoding profiles
NVENC_MAX_QUALITY = [
    '-c:v', 'h264_nvenc',
    '-preset', 'p7',           # Slowest, highest quality preset
    '-tune', 'hq',             # High quality tuning
    '-rc', 'constqp',          # Constant QP for maximum quality
    '-qp', '0',                # Lossless mode (0 = best)
    '-profile:v', 'high',
    '-level', '5.2',
    '-spatial_aq', '1',        # Spatial AQ
    '-temporal_aq', '1',       # Temporal AQ
    '-aq-strength', '15',      # Maximum AQ strength
    '-rc-lookahead', '32',     # Maximum lookahead
    '-b_ref_mode', 'middle',   # B-frame reference mode
    '-bf', '3',                # Max B-frames for compression efficiency
    '-refs', '16',             # Maximum reference frames
    '-dpb_size', '16',         # DPB size
    '-multipass', 'fullres',   # Two-pass full resolution
    '-gpu', '0',
    '-pix_fmt', 'yuv420p',
    '-g', '120',               # GOP size (2 seconds at 60fps)
]

X264_MAX_QUALITY = [
    '-c:v', 'libx264',
    '-preset', 'veryslow',     # Slowest, highest quality
    '-crf', '0',               # Lossless
    '-profile:v', 'high',
    '-level', '5.2',
    '-tune', 'film',
    '-refs', '16',
    '-bf', '3',
    '-deblock', '-1:-1',
    '-aq-mode', '3',
    '-aq-strength', '1.0',
    '-psy-rd', '1.0:0.15',
    '-me_method', 'umh',
    '-subq', '10',
    '-trellis', '2',
    '-pix_fmt', 'yuv420p',
    '-g', '120',
    '-threads', '0',
]


class VideoInfo:
    def __init__(self, width: int, height: int, duration: float, fps: str,
                 codec: str, has_audio: bool, audio_codec: str, file_size: int):
        self.width = width
        self.height = height
        self.duration = duration
        self.fps = fps
        self.codec = codec
        self.has_audio = has_audio
        self.audio_codec = audio_codec
        self.file_size = file_size


def get_video_info(file_path: Path) -> VideoInfo:
    """Analyze video with ffprobe"""
    cmd = [
        'ffprobe', '-v', 'quiet', '-print_format', 'json',
        '-show_format', '-show_streams', str(file_path)
    ]

    result = subprocess.run(cmd, capture_output=True, text=True, check=True)
    data = json.loads(result.stdout)

    video = next((s for s in data['streams'] if s['codec_type'] == 'video'), None)
    audio = next((s for s in data['streams'] if s['codec_type'] == 'audio'), None)

    return VideoInfo(
        width=int(video['width']),
        height=int(video['height']),
        duration=float(data['format']['duration']),
        fps=video.get('r_frame_rate', '60/1'),
        codec=video['codec_name'],
        has_audio=audio is not None,
        audio_codec=audio['codec_name'] if audio else None,
        file_size=int(data['format']['size'])
    )


def detect_gpu() -> bool:
    """Check for NVIDIA GPU with NVENC"""
    try:
        result = subprocess.run(['nvidia-smi'], capture_output=True, timeout=5)
        if result.returncode == 0:
            # Check if h264_nvenc is available
            encoders = subprocess.run(
                ['ffmpeg', '-hide_banner', '-encoders'],
                capture_output=True, text=True
            )
            if 'h264_nvenc' in encoders.stdout:
                if RICH_AVAILABLE:
                    console.print("[bold green]✓ NVIDIA GPU with NVENC detected[/bold green]")
                return True
    except:
        pass

    if RICH_AVAILABLE:
        console.print("[yellow]⚠ No NVIDIA GPU detected, using CPU (slower but same quality)[/yellow]")
    return False


def build_max_quality_filter(width: int, height: int, crop_percent: int, target_fps: int = 60) -> str:
    """Build maximum quality filter chain"""
    filters = []

    # 1. Crop (center-focused to remove HUD)
    keep_fraction = (100 - crop_percent * 2) / 100.0
    crop_width = int(width * keep_fraction)
    crop_width = (crop_width // 2) * 2  # Ensure even
    crop_x = (width - crop_width) // 2

    filters.append(f"crop={crop_width}:1080:{crop_x}:0")

    # 2. High-quality scaling (Lanczos for best quality)
    filters.append("scale=1920:1080:flags=lanczos+accurate_rnd+full_chroma_int+full_chroma_inp+bitexact")

    # 3. Deinterlace if needed (yadif for highest quality)
    filters.append("yadif=1:-1:0")

    # 4. High quality sharpening (unsharp with careful settings)
    filters.append("unsharp=5:5:0.8:3:3:0.4")

    # 5. Color space and range correction
    filters.append("format=yuv420p,colorspace=all=bt709:iall=bt709:fast=0")

    # 6. SAR and field order
    filters.append("setsar=1:1,setfield=prog")

    # 7. FPS (using minterpolate for highest quality motion)
    if target_fps:
        filters.append(f"minterpolate=fps={target_fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1")

    return ','.join(filters)


def build_audio_filter() -> List[str]:
    """Build maximum quality audio filter"""
    return [
        '-af',
        'loudnorm=I=-16:TP=-1.5:LRA=11:print_format=summary',
        '-c:a', 'aac',
        '-b:a', '320k',  # Maximum AAC bitrate
        '-ar', '48000',
        '-ac', '2'
    ]


def process_video(input_file: Path, output_dir: Path, crop_percent: int,
                 use_gpu: bool, export_formats: List[str]) -> List[Path]:
    """Process video with maximum quality settings"""

    if RICH_AVAILABLE:
        console.print(Panel.fit(
            f"[bold cyan]VideoMagic Pro v{VERSION}[/bold cyan]\n"
            "[dim]Maximum Quality Edition[/dim]",
            border_style="cyan"
        ))

    # Analyze input
    if RICH_AVAILABLE:
        console.print(f"\n[cyan]Analyzing: {input_file.name}[/cyan]")

    info = get_video_info(input_file)

    if RICH_AVAILABLE:
        console.print(f"[cyan]  Resolution: {info.width}x{info.height}[/cyan]")
        console.print(f"[cyan]  Duration: {info.duration:.1f}s @ {info.fps} fps[/cyan]")
        console.print(f"[cyan]  Size: {info.file_size / 1024 / 1024:.1f} MB[/cyan]")
        console.print(f"[cyan]  Codec: {info.codec}[/cyan]\n")

    # Create temp directory
    temp_dir = Path(f"/tmp/videomagic_max_{uuid.uuid4().hex[:8]}")
    temp_dir.mkdir(parents=True, exist_ok=True)

    outputs = []

    try:
        # Build base file with maximum quality
        base_file = temp_dir / "base_max.mp4"

        if RICH_AVAILABLE:
            console.print("[bold green]▶ Processing with MAXIMUM QUALITY settings[/bold green]\n")

        # Build filter
        vf = build_max_quality_filter(info.width, info.height, crop_percent, target_fps=60)

        # Build command
        cmd = [
            'ffmpeg', '-y',
            '-hide_banner', '-loglevel', 'info', '-stats',
            '-i', str(input_file),
            '-vf', vf
        ]

        # Add encoder
        if use_gpu:
            cmd.extend(NVENC_MAX_QUALITY)
            if RICH_AVAILABLE:
                console.print("[green]Using NVIDIA NVENC - Lossless Mode (QP 0)[/green]")
        else:
            cmd.extend(X264_MAX_QUALITY)
            if RICH_AVAILABLE:
                console.print("[yellow]Using x264 - Lossless Mode (CRF 0)[/yellow]")

        # Audio
        if info.has_audio:
            cmd.extend(build_audio_filter())

        # Output
        cmd.extend(['-movflags', '+faststart', str(base_file)])

        if RICH_AVAILABLE:
            console.print(f"\n[dim]Command: {' '.join(cmd[:10])}...[/dim]\n")

        # Execute
        start_time = time.time()
        result = subprocess.run(cmd)
        elapsed = time.time() - start_time

        if result.returncode != 0:
            raise RuntimeError("Processing failed")

        if RICH_AVAILABLE:
            console.print(f"\n[bold green]✓ Base processing complete in {elapsed:.1f}s[/bold green]")

        # Process exports
        for fmt in export_formats:
            if fmt == 'youtube':
                output = output_dir / f"{input_file.stem}_MAX_YT1080p.mp4"

                # For YouTube, we'll use slightly lower but still excellent quality
                # to meet YouTube's recommendations
                export_cmd = [
                    'ffmpeg', '-y',
                    '-hide_banner', '-loglevel', 'warning', '-stats',
                    '-i', str(base_file),
                    '-vf', "crop=w='if(gte(iw/ih,16/9),ih*16/9,iw)':h='if(gte(iw/ih,16/9),ih,iw*9/16)':x='if(gte(iw/ih,16/9),(iw-ih*16/9)/2,0)':y='if(gte(iw/ih,16/9),0,(ih-iw*9/16)/2)',scale=-2:1080:flags=lanczos,setsar=1:1"
                ]

                if use_gpu:
                    # NVENC with CQ 10 for excellent quality (better than typical YouTube needs)
                    export_cmd.extend([
                        '-c:v', 'h264_nvenc',
                        '-preset', 'p7',
                        '-tune', 'hq',
                        '-rc', 'constqp',
                        '-qp', '10',  # Near-lossless for YouTube
                        '-profile:v', 'high',
                        '-spatial_aq', '1',
                        '-temporal_aq', '1',
                        '-aq-strength', '15',
                        '-rc-lookahead', '32',
                        '-multipass', 'fullres',
                        '-pix_fmt', 'yuv420p',
                        '-g', '120'
                    ])
                else:
                    export_cmd.extend([
                        '-c:v', 'libx264',
                        '-preset', 'veryslow',
                        '-crf', '10',  # Near-lossless
                        '-profile:v', 'high',
                        '-tune', 'film',
                        '-pix_fmt', 'yuv420p'
                    ])

                if info.has_audio:
                    export_cmd.extend(build_audio_filter())

                export_cmd.extend(['-movflags', '+faststart', str(output)])

                if RICH_AVAILABLE:
                    console.print(f"\n[cyan]▶ Exporting YouTube 16:9 (maximum quality)[/cyan]")

                subprocess.run(export_cmd)
                outputs.append(output)

        # Cleanup
        shutil.rmtree(temp_dir, ignore_errors=True)

        return outputs

    except Exception as e:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise e


def main():
    parser = argparse.ArgumentParser(
        description="VideoMagic Pro - Maximum Quality Edition",
        formatter_class=argparse.RawDescriptionHelpFormatter
    )

    parser.add_argument('input', type=Path, help="Input video file")
    parser.add_argument('-o', '--output-dir', type=Path, help="Output directory")
    parser.add_argument('--crop', type=int, default=8, help="Crop percentage (default: 8)")
    parser.add_argument('--youtube', action='store_true', help="Export YouTube 16:9")
    parser.add_argument('--no-gpu', action='store_true', help="Force CPU encoding")

    args = parser.parse_args()

    # Validate
    if not args.input.exists():
        print(f"Error: Input file not found: {args.input}")
        sys.exit(1)

    if not shutil.which('ffmpeg'):
        print("Error: FFmpeg not found")
        sys.exit(1)

    output_dir = args.output_dir or args.input.parent
    output_dir.mkdir(parents=True, exist_ok=True)

    # Detect GPU
    use_gpu = not args.no_gpu and detect_gpu()

    # Export formats
    formats = ['youtube'] if args.youtube else ['youtube']

    # Process
    try:
        outputs = process_video(args.input, output_dir, args.crop, use_gpu, formats)

        if RICH_AVAILABLE:
            console.print("\n[bold green]✓ Processing complete![/bold green]\n")

            table = Table(title="Output Files (Maximum Quality)")
            table.add_column("File", style="cyan")
            table.add_column("Size", justify="right")

            for output in outputs:
                size_mb = output.stat().st_size / 1024 / 1024
                table.add_row(output.name, f"{size_mb:.1f} MB")

            console.print(table)
        else:
            print("\n✓ Processing complete!\n")
            for output in outputs:
                size_mb = output.stat().st_size / 1024 / 1024
                print(f"  - {output.name} ({size_mb:.1f} MB)")

    except KeyboardInterrupt:
        print("\n\nAborted by user.")
        sys.exit(130)
    except Exception as e:
        if RICH_AVAILABLE:
            console.print(f"\n[bold red]Error: {e}[/bold red]")
        else:
            print(f"\nError: {e}")
        sys.exit(1)


if __name__ == '__main__':
    main()
