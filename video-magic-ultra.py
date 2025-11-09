#!/usr/bin/env python3
"""
VideoMagic ULTRA - Optimized for Speed + Maximum Quality
- Uses NVENC lossless/near-lossless
- Removes slow filters (motion interpolation)
- Tracks performance metrics
"""

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from dataclasses import dataclass
from typing import List

try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table
    console = Console()
    RICH = True
except:
    RICH = False

VERSION = "1.0.0-ULTRA"

@dataclass
class PerfMetrics:
    input_size_mb: float
    output_size_mb: float
    duration_sec: float
    processing_time_sec: float
    speed_ratio: float
    encoder: str
    settings: str


def get_video_info(file_path: Path) -> dict:
    """Get video info with ffprobe"""
    cmd = ['ffprobe', '-v', 'quiet', '-print_format', 'json',
           '-show_format', '-show_streams', str(file_path)]
    result = subprocess.run(cmd, capture_output=True, text=True, check=True)
    data = json.loads(result.stdout)
    video = next((s for s in data['streams'] if s['codec_type'] == 'video'), None)
    audio = next((s for s in data['streams'] if s['codec_type'] == 'audio'), None)
    return {
        'width': int(video['width']),
        'height': int(video['height']),
        'duration': float(data['format']['duration']),
        'fps': video.get('r_frame_rate', '60/1'),
        'has_audio': audio is not None,
        'file_size': int(data['format']['size'])
    }


def process_ultra(input_file: Path, output_dir: Path, crop_percent: int,
                  quality_level: str) -> PerfMetrics:
    """
    Process with ULTRA settings
    quality_level: 'lossless' | 'near-lossless' | 'excellent'
    """

    if RICH:
        console.print(Panel.fit(
            f"[bold cyan]VideoMagic ULTRA v{VERSION}[/bold cyan]\n"
            f"[dim]Quality: {quality_level.upper()} | GPU Accelerated[/dim]",
            border_style="cyan"
        ))

    # Analyze input
    info = get_video_info(input_file)

    if RICH:
        console.print(f"\n[cyan]Input: {input_file.name}[/cyan]")
        console.print(f"[cyan]  {info['width']}x{info['height']} @ {info['fps']} fps[/cyan]")
        console.print(f"[cyan]  Duration: {info['duration']:.1f}s[/cyan]")
        console.print(f"[cyan]  Size: {info['file_size']/1024/1024:.1f} MB[/cyan]\n")

    # Build optimized filter (NO motion interpolation - too slow)
    keep_frac = (100 - crop_percent * 2) / 100.0
    crop_w = int(info['width'] * keep_frac)
    crop_w = (crop_w // 2) * 2
    crop_x = (info['width'] - crop_w) // 2

    vf = [
        f"crop={crop_w}:1080:{crop_x}:0",
        "scale=1920:1080:flags=lanczos",
        "unsharp=5:5:0.8:3:3:0.4",  # Quality sharpening
        "format=yuv420p",
        "setsar=1:1"
    ]

    # FPS - simple, no interpolation
    if '60' not in info['fps']:
        vf.append("fps=60")

    vf_str = ','.join(vf)

    # Encoder settings based on quality level
    if quality_level == 'lossless':
        qp = '0'
        preset = 'p7'
        settings_desc = "Lossless (QP 0)"
    elif quality_level == 'near-lossless':
        qp = '10'
        preset = 'p7'
        settings_desc = "Near-Lossless (QP 10)"
    else:  # excellent
        qp = '15'
        preset = 'p6'
        settings_desc = "Excellent (QP 15)"

    encoder_args = [
        '-c:v', 'h264_nvenc',
        '-preset', preset,
        '-tune', 'hq',
        '-rc', 'constqp',
        '-qp', qp,
        '-profile:v', 'high',
        '-spatial_aq', '1',
        '-temporal_aq', '1',
        '-aq-strength', '15',
        '-rc-lookahead', '32',
        '-bf', '3',
        '-refs', '16',
        '-pix_fmt', 'yuv420p',
        '-g', '120'
    ]

    output_file = output_dir / f"{input_file.stem}_ULTRA_{quality_level.upper()}_YT1080p.mp4"

    cmd = [
        'ffmpeg', '-y',
        '-hide_banner', '-loglevel', 'warning', '-stats',
        '-i', str(input_file),
        '-vf', vf_str
    ]

    cmd.extend(encoder_args)

    if info['has_audio']:
        cmd.extend([
            '-af', 'loudnorm=I=-16:TP=-1.5:LRA=11',
            '-c:a', 'aac', '-b:a', '320k', '-ar', '48000'
        ])

    cmd.extend(['-movflags', '+faststart', str(output_file)])

    if RICH:
        console.print(f"[green]▶ Processing: {settings_desc} | Preset: {preset}[/green]\n")

    # Execute with timing
    start_time = time.time()
    result = subprocess.run(cmd)
    proc_time = time.time() - start_time

    if result.returncode != 0:
        raise RuntimeError("Processing failed")

    # Get output info
    output_size = output_file.stat().st_size
    speed_ratio = info['duration'] / proc_time

    metrics = PerfMetrics(
        input_size_mb=info['file_size'] / 1024 / 1024,
        output_size_mb=output_size / 1024 / 1024,
        duration_sec=info['duration'],
        processing_time_sec=proc_time,
        speed_ratio=speed_ratio,
        encoder=f"NVENC {preset}",
        settings=settings_desc
    )

    if RICH:
        console.print(f"\n[bold green]✓ Complete![/bold green]\n")

        table = Table(title="Performance Metrics")
        table.add_column("Metric", style="cyan")
        table.add_column("Value", justify="right", style="green")

        table.add_row("Processing Time", f"{metrics.processing_time_sec:.1f}s")
        table.add_row("Speed Ratio", f"{metrics.speed_ratio:.2f}x realtime")
        table.add_row("Input Size", f"{metrics.input_size_mb:.1f} MB")
        table.add_row("Output Size", f"{metrics.output_size_mb:.1f} MB")
        table.add_row("Compression", f"{(1-metrics.output_size_mb/metrics.input_size_mb)*100:.1f}%")
        table.add_row("Encoder", metrics.encoder)
        table.add_row("Settings", metrics.settings)

        console.print(table)
        console.print(f"\n[cyan]Output: {output_file.name}[/cyan]\n")

    return metrics


def main():
    parser = argparse.ArgumentParser(description="VideoMagic ULTRA - Fast + Maximum Quality")
    parser.add_argument('input', type=Path, help="Input video file")
    parser.add_argument('-o', '--output-dir', type=Path, help="Output directory")
    parser.add_argument('--crop', type=int, default=8, help="Crop percentage (default: 8)")
    parser.add_argument('--quality', choices=['lossless', 'near-lossless', 'excellent'],
                       default='near-lossless', help="Quality level (default: near-lossless)")

    args = parser.parse_args()

    if not args.input.exists():
        print(f"Error: Input not found: {args.input}")
        sys.exit(1)

    if not shutil.which('ffmpeg'):
        print("Error: FFmpeg not found")
        sys.exit(1)

    output_dir = args.output_dir or args.input.parent
    output_dir.mkdir(parents=True, exist_ok=True)

    try:
        metrics = process_ultra(args.input, output_dir, args.crop, args.quality)

        # Save metrics to log
        log_file = output_dir / f"perf_log_{int(time.time())}.txt"
        with open(log_file, 'w') as f:
            f.write(f"VideoMagic ULTRA Performance Log\n")
            f.write(f"================================\n\n")
            f.write(f"Input: {args.input.name}\n")
            f.write(f"Quality: {args.quality}\n")
            f.write(f"Duration: {metrics.duration_sec:.1f}s\n")
            f.write(f"Processing Time: {metrics.processing_time_sec:.1f}s\n")
            f.write(f"Speed Ratio: {metrics.speed_ratio:.2f}x realtime\n")
            f.write(f"Input Size: {metrics.input_size_mb:.1f} MB\n")
            f.write(f"Output Size: {metrics.output_size_mb:.1f} MB\n")
            f.write(f"Compression: {(1-metrics.output_size_mb/metrics.input_size_mb)*100:.1f}%\n")
            f.write(f"Encoder: {metrics.encoder}\n")
            f.write(f"Settings: {metrics.settings}\n")

        if RICH:
            console.print(f"[dim]Performance log: {log_file.name}[/dim]\n")

    except KeyboardInterrupt:
        print("\nAborted")
        sys.exit(130)
    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)


if __name__ == '__main__':
    main()
