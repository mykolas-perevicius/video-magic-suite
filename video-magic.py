#!/usr/bin/env python3
"""Crop, enhance and publish MP4 exports without replacing existing files."""

import argparse
import csv
import json
import math
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path

FORMATS = {
    'youtube': ('YT1080p', 1920, 1080),
    'tiktok': ('TT1080x1920', 1080, 1920),
    'instagram': ('IG1080x1080', 1080, 1080),
    'reels': ('REELS1080x1350', 1080, 1350),
    'cinematic': ('CIN3840x1600', 3840, 1600),
}
PRESETS = {'quality': ('slow', 18), 'balanced': ('medium', 20), 'fast': ('fast', 23)}
QUALITY = {'excellent': 15, 'near-lossless': 10, 'lossless': 0}


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('input', type=Path)
    parser.add_argument('-o', '--output-dir', '--output', type=Path)
    parser.add_argument('-c', '--crop', type=int, default=8, help='percent per side (0–49)')
    parser.add_argument('-p', '--preset', choices=PRESETS, default='quality')
    parser.add_argument('--fps', type=int, default=60, help='constant output rate (default 60)')
    for name, (_, width, height) in FORMATS.items():
        parser.add_argument('--' + name, action='store_true', help=f'{width}x{height}')
    parser.add_argument('--all-formats', action='store_true', help='export all five sizes')
    parser.add_argument('--all', action='store_true', help='all sizes (first three via Bash)')
    parser.add_argument('--bash-compat', action='store_true', help=argparse.SUPPRESS)
    profiles = parser.add_mutually_exclusive_group()
    profiles.add_argument('--max', action='store_true', help='deinterlace, interpolate and encode losslessly')
    profiles.add_argument('--ultra', action='store_true', help='stronger sharpening and performance log')
    parser.add_argument('--quality', choices=QUALITY, help='select Ultra video quality')
    parser.add_argument('--interpolate', action='store_true', help='motion-compensated FPS conversion')
    parser.add_argument('--metrics', action='store_true', help='write a performance log')
    encoders = parser.add_mutually_exclusive_group()
    encoders.add_argument('--no-gpu', action='store_true', help='use libx264 (default)')
    encoders.add_argument('--encoder', choices=['x264', 'nvenc', 'qsv', 'amf'])
    parser.add_argument('--watermark', type=Path, help='PNG at bottom right')
    parser.add_argument('--subtitles', type=Path, help='burn in SRT captions')
    for kind in ('sfx', 'music'):
        parser.add_argument(f'--{kind}-csv', type=Path, help='CSV with file,start,volume')
    parser.add_argument('--parallel', type=int, default=2, help='concurrent exports')
    parser.add_argument('--keep-temp', action='store_true', help='retain staging directory')
    parser.add_argument('--dry-run', action='store_true', help='print commands without writing files')
    parser.add_argument('-v', '--version', action='version', version='VideoMagic 2.0')
    args = parser.parse_args()
    if not 0 <= args.crop < 50 or args.fps <= 0 or args.parallel <= 0:
        parser.error('crop must be 0–49 and fps and parallel must be positive')
    if args.max and args.quality:
        parser.error('--max uses lossless quality')
    if args.quality:
        args.ultra = True
    if args.ultra and not args.quality:
        args.quality = 'near-lossless'
    if (args.max or args.quality == 'lossless') and args.encoder not in (None, 'x264'):
        parser.error('lossless video requires x264')
    return args


def media(path):
    info = json.loads(subprocess.check_output([
        'ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', path
    ]))
    video = next((s for s in info['streams'] if s['codec_type'] == 'video'
                  and not s['disposition']['attached_pic']), None)
    if not video:
        raise ValueError(f'No video in {path}')
    duration = float(info['format'].get('duration', video.get('duration', 0)))
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError(f'Unknown video duration in {path}')
    return duration, video, sum(s['codec_type'] == 'audio' for s in info['streams'])


def mixes(args):
    for path in (args.sfx_csv, args.music_csv):
        if not path:
            continue
        with path.open(encoding='utf-8-sig', newline='') as handle:
            reader = csv.DictReader(handle, strict=True)
            if reader.fieldnames != ['file', 'start', 'volume']:
                raise ValueError(f'{path} requires file,start,volume')
            for row in reader:
                start, volume = float(row['start'] or ''), float(row['volume'] or '')
                if not (0 <= start < math.inf and 0 <= volume < math.inf):
                    raise ValueError(f'Invalid timing or volume on line {reader.line_num}')
                if not row['file'] or None in row:
                    raise ValueError(f'Invalid CSV row on line {reader.line_num}')
                source = path.parent / row['file']
                if not source.is_file():
                    raise ValueError(f'Missing audio file {source}')
                yield source.absolute(), start, volume
            if reader.line_num == 1:
                raise ValueError(f'Empty mix in {path}')


def targets(args):
    selected = [key for i, key in enumerate(FORMATS) if getattr(args, key)
                or args.all_formats or (args.all and (not args.bash_compat or i < 3))]
    tag = '_MAX' if args.max else f'_ULTRA_{args.quality.upper()}' if args.ultra else ''
    if not selected and tag:
        selected = ['youtube']
    for key in selected or [None]:
        suffix, width, height = FORMATS[key] if key else ('ENHANCED', None, 1080)
        yield f'{args.input.stem}{tag}_{suffix}.mp4', width, height


def video_filters(args, width, height, duration):
    filters = []
    if args.max:
        filters.append('yadif=deint=interlaced')
    if args.crop:
        filters.append(f'crop=trunc(iw*{100-2*args.crop}/200)*2:ih')
    if width:
        # Center crop in display space, including non-square input pixels.
        ratio = f'{width}/{height}'
        filters.append(f"crop='min(iw,ih*{ratio}/sar)':'min(ih,iw*sar/({ratio}))'")
        scale = f'scale={width}:{height}:flags=lanczos'
    else:
        scale = "scale='round(540*dar)*2':1080:flags=lanczos"
    if args.interpolate or args.max:
        # minterpolate needs future frames to emit the tail of the clip.
        filters.extend(['tpad=stop=4:stop_mode=clone', f'minterpolate=fps={args.fps}',
                        f'trim=duration={duration}'])
    else:
        filters.append(f'fps={args.fps}')
    filters.append(scale)
    sharpen = '5:5:0.8:3:3:0.4' if args.max or args.ultra else '5:5:0.5:5:5:0.2'
    filters.extend(['setsar=1', 'format=yuv420p', 'unsharp=' + sharpen])
    if args.subtitles:
        filters.append('subtitles=caption.srt')
    return ','.join(filters)


def encoding(args):
    speed, quality = PRESETS[args.preset]
    if args.max:
        quality = 0
    elif args.ultra:
        quality = QUALITY[args.quality]
    if args.encoder == 'nvenc':
        preset = {'quality': 'p7', 'balanced': 'p5', 'fast': 'p3'}[args.preset]
        return ['-c:v', 'h264_nvenc', '-preset', preset, '-rc', 'constqp', '-qp', str(quality)]
    if args.encoder == 'qsv':
        return ['-c:v', 'h264_qsv', '-preset', speed, '-global_quality', str(quality)]
    if args.encoder == 'amf':
        return ['-c:v', 'h264_amf', '-rc', 'cqp', '-qp_i', str(quality), '-qp_p', str(quality)]
    return ['-c:v', 'libx264', '-preset', speed, '-crf', str(quality)]


def command(args, target, duration, tracks, extras):
    name, width, height = target
    cmd = ['ffmpeg', '-nostdin', '-n', '-v', 'error', '-xerror', '-i', str(args.input.absolute())]
    graph = ['[0:V:0]' + video_filters(args, width, height, duration) + '[picture]']
    video = '[picture]'
    if args.watermark:
        cmd.extend(['-i', str(args.watermark.absolute())])
        graph.append('[picture][1:v:0]overlay=W-w-16:H-h-16[marked]')
        video = '[marked]'

    audio = []
    if extras:
        labels = ['[0:a:0]'] if tracks else ['[bed]']
        if not tracks:
            graph.append(f'anullsrc=r=48000:cl=stereo:d={duration}[bed]')
        for i, (source, start, volume) in enumerate(extras, 2 if args.watermark else 1):
            cmd.extend(['-i', str(source)])
            labels.append(f'[sound{i}]')
            graph.append(f'[{i}:a:0]volume={volume},adelay={round(start*1000)}:all=1{labels[-1]}')
        graph.append(''.join(labels) + f'amix=inputs={len(labels)}:duration=longest:normalize=0[mix]')
        audio.append('[mix]')
    audio.extend(f'[0:a:{i}]' for i in range(int(bool(extras)), tracks))
    maps = ['-map', video]
    for i, source in enumerate(audio):
        graph.append(f'{source}atrim=duration={duration},loudnorm=I=-16:TP=-1.5:LRA=11[a{i}]')
        maps.extend(['-map', f'[a{i}]'])
    cmd.extend(['-filter_complex', ';'.join(graph), *maps, *encoding(args), '-pix_fmt', 'yuv420p'])
    if audio:
        bitrate = '320k' if args.max or args.ultra else '192k'
        cmd.extend(['-c:a', 'aac', '-b:a', bitrate, '-ar', '48000'])
    return cmd + ['-movflags', '+faststart', './' + name]


def export(args):
    for path in (args.input, args.watermark, args.subtitles):
        if path and not path.is_file():
            raise ValueError(f'File not found: {path}')
    duration, _, tracks = media(args.input.absolute())
    extras = list(mixes(args))
    destination = (args.output_dir or args.input.parent).absolute()
    jobs = list(targets(args))
    commands = [command(args, job, duration, tracks, extras) for job in jobs]
    if args.dry_run:
        print(f'Stage in a private directory under {destination}')
        if args.subtitles:
            print(f'Copy {args.subtitles} to caption.srt')
        for cmd in commands:
            print(shlex.join(cmd))
        return

    destination.mkdir(parents=True, exist_ok=True)
    names = [name for name, _, _ in jobs]
    for name in names:
        if os.path.lexists(destination / name):
            raise FileExistsError(f'Refusing to replace {destination / name}')

    stage = Path(tempfile.mkdtemp(dir=destination, prefix='.videomagic-'))
    try:
        if args.subtitles:
            shutil.copyfile(args.subtitles, stage / 'caption.srt')
        start = time.monotonic()
        with ThreadPoolExecutor(max_workers=args.parallel) as pool:
            futures = [pool.submit(subprocess.run, cmd, cwd=stage, check=True) for cmd in commands]
            for future in futures:
                future.result()
        elapsed = time.monotonic() - start
        for name, width, height in jobs:
            length, video, count = media(stage / name)
            if count != max(tracks, int(bool(extras))):
                raise ValueError(f'Unexpected audio count in {name}')
            if abs(length - duration) > 1 / args.fps + .025:
                raise ValueError(f'Unexpected duration in {name}: {length}s (wanted {duration}s)')
            if (video['height'] != height or (width and video['width'] != width)
                    or video.get('sample_aspect_ratio') != '1:1'
                    or Fraction(video['avg_frame_rate']) != args.fps):
                raise ValueError(f'Unexpected dimensions, pixel aspect or frame rate in {name}')
        if args.metrics or args.ultra:
            log = f'perf_log_{time.time_ns()}.txt'
            size = sum((stage / name).stat().st_size for name in names)
            level = 'lossless' if args.max else args.quality or args.preset
            (stage / log).write_text(
                f'Encoder: {encoding(args)[1]}\nQuality: {level}\n'
                f'Duration: {duration:.3f}s\nProcessing time: {elapsed:.3f}s\n'
                f'Speed: {duration/elapsed:.2f}x\nInput bytes: {args.input.stat().st_size}\n'
                f'Output bytes: {size}\n', encoding='utf-8')
            names.append(log)
        for name in names:
            # Atomic create without replacement, even if another job finished meanwhile.
            os.link(stage / name, destination / name)
            print(destination / name)
    finally:
        if args.keep_temp:
            print(f'Staging directory: {stage}')
        else:
            shutil.rmtree(stage)


if __name__ == '__main__':
    try:
        export(parse_args())
    except (OSError, ValueError, csv.Error, subprocess.CalledProcessError) as exc:
        sys.exit(f'VideoMagic failed: {exc}')
