#!/usr/bin/env python3
"""Crop, enhance and publish MP4 exports without replacing existing files."""

import argparse
import copy
import csv
import hashlib
import json
import math
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from encoders import Processes, run_formats
from fractions import Fraction
from pathlib import Path

import captions
import tighten
from posting import inspect_post
from framing import contact_sheet, focus_value, framing, keyframes, track
from settings import byte_limit, parse_with_presets, preset_path, save_preset, seconds

FORMATS = {
    'youtube': ('YT1080p', 1920, 1080),
    'tiktok': ('TT1080x1920', 1080, 1920),
    'instagram': ('IG1080x1080', 1080, 1080),
    'reels': ('REELS1080x1350', 1080, 1350),
    'cinematic': ('CIN3840x1600', 3840, 1600),
}
PRESETS = {'quality': ('slow', 18), 'balanced': ('medium', 20), 'fast': ('fast', 23)}
QUALITY = {'excellent': 15, 'near-lossless': 10, 'lossless': 0}


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('input', type=Path, help='clip or folder of clips')
    parser.add_argument('--focus', type=focus_value, default='centre',
                        help='left, centre, right, 0–100%% or auto')
    parser.add_argument('--preview', action='store_true', help='only create a PNG crop sheet')
    parser.add_argument('--trim', nargs=2, type=seconds, metavar=('START', 'END'))
    edit = parser.add_mutually_exclusive_group()
    edit.add_argument('--tighten', action='store_true', help='list suggested silence cuts without exporting')
    edit.add_argument('--cut', type=seconds, nargs=2, action='append', metavar=('START', 'END'),
                      help='accept a cut in seconds relative to the trim (repeatable)')
    parser.add_argument('--max-size', type=byte_limit, help='two-pass file cap, e.g. 25MB')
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
    parser.add_argument('--subtitles', '--captions', type=Path, help='UTF-8 SRT or WebVTT')
    parser.add_argument('--caption-mode', choices=['burn', 'track'], default='burn')
    parser.add_argument('--focus-at', nargs=2, action='append', metavar=('SECONDS', 'PERCENT'))
    parser.add_argument('--check', action='store_true', help='check each finished export before posting')
    for kind in ('sfx', 'music'):
        parser.add_argument(f'--{kind}-csv', type=Path, help='CSV with file,start,volume')
    parser.add_argument('--parallel', type=int, default=2, help='concurrent exports')
    parser.add_argument('--keep-temp', action='store_true', help='retain staging directory')
    parser.add_argument('--dry-run', action='store_true', help='print commands without writing files')
    parser.add_argument('-v', '--version', action='version', version='VideoMagic 2.0')
    args = parse_with_presets(parser, FORMATS, argv)
    if args.caption_mode == 'track' and not args.subtitles:
        parser.error('--caption-mode track requires --captions')
    if args.focus_at:
        args.focus_at = [(seconds(t), focus_value(x)) for t, x in args.focus_at]
        if (args.focus == 'auto' or any(x == 'auto' for _, x in args.focus_at)
                or any(a[0] >= b[0] for a, b in zip(args.focus_at, args.focus_at[1:]))):
            parser.error('Use increasing focus times and manual percentages')
    if args.trim and args.trim[0] >= args.trim[1]:
        parser.error('trim end must be after start')
    if args.max_size is not None and (args.max_size < 4096 or args.max or
            args.quality == 'lossless' or args.encoder not in (None, 'x264')):
        parser.error('--max-size needs lossy x264 and at least 4096 bytes')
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


def media(path, local_only=False):
    info = json.loads(subprocess.check_output([
        'ffprobe', '-v', 'error', *(LOCAL_INPUT if local_only else []), '-show_streams', '-show_format', '-of', 'json', path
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


LOCAL_INPUT = ['-protocol_whitelist', 'file', '-format_whitelist', 'mov,matroska,webm,avi']


def site_for(width, height):
    return next((site for site, (_, w, h) in FORMATS.items()
                 if (width, height) == (w, h)), 'cinematic')


def inputs(args, preview_time=None):
    cmd = ['ffmpeg', '-nostdin', '-n', '-v', 'error', '-xerror']
    if preview_time is not None:
        cmd += ['-ss', str((args.trim or [0])[0] + preview_time)]
    elif args.trim:
        start, end = args.trim
        cmd += ['-ss', str(start), '-t', str(end-start)]
    if getattr(args, 'local_only', False):
        cmd.extend(LOCAL_INPUT)
    return cmd + ['-i', str(args.input.absolute())]


def targets(args):
    selected = [key for i, key in enumerate(FORMATS) if getattr(args, key)
                or args.all_formats or (args.all and (not args.bash_compat or i < 3))]
    tag = '_MAX' if args.max else f'_ULTRA_{args.quality.upper()}' if args.ultra else ''
    if not selected and args.preview and not tag:
        selected = list(FORMATS)
    if not selected and tag:
        selected = ['youtube']
    for key in selected or [None]:
        suffix, width, height = FORMATS[key] if key else ('ENHANCED', None, 1080)
        yield f'{args.input.stem}{tag}_{suffix}.mp4', width, height


HDR_FILTERS = ['zscale=transfer=linear:npl=100', 'format=gbrpf32le',
                        'zscale=primaries=bt709', 'tonemap=mobius:desat=2:peak=10',
                        'zscale=transfer=bt709:matrix=bt709:range=limited',
                        'format=yuv420p']


def video_filters(args, width, height, duration):
    filters = []
    if args.hdr:
        filters.extend(HDR_FILTERS)
    if args.max:
        filters.append('yadif=deint=interlaced')
    if args.crop:
        filters.append(f'crop=trunc(iw*{100-2*args.crop}/200)*2:ih')
    if width:
        filters.append(framing('auto' if args.focus_at else args.focus, width, height))
        scale = f'scale={width}:{height}:flags=lanczos'
    else:
        scale = "scale='round(540*dar)*2':1080:flags=lanczos"
    if args.preview and not args.cut:
        if args.focus == 'auto' or args.focus_at or args.subtitles:
            filters.append(f'trim=start={max(0, duration/2 - .04)}')
    elif args.interpolate or args.max:
        # minterpolate needs future frames to emit the tail of the clip.
        filters.extend(['tpad=stop=4:stop_mode=clone', f'minterpolate=fps={args.fps}',
                        f'trim=duration={duration}'])
    else:
        # FFmpeg 8+ can round a final VFR packet beyond the container end.
        # Bound the CFR timeline without changing the input presentation times.
        frames = max(1, math.floor(duration * args.fps + .5))
        filters.extend([f'fps={args.fps}', f'trim=end_frame={frames}'])
    if args.cut:
        filters.append(args.timeline.video())
        if args.preview:
            filters.append(f'trim=start={max(0, args.timeline.duration/2 - .04)}')
    filters.append(scale)
    sharpen = '5:5:0.8:3:3:0.4' if args.max or args.ultra else '5:5:0.5:5:5:0.2'
    filters.extend(['setsar=1', 'format=yuv420p', 'unsharp=' + sharpen])
    if args.subtitles and args.caption_mode == 'burn':
        filters.append(captions.burn_filter(site_for(width, height)))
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


def audio_tracks(args, count):
    """Keep original audio ordinals, including when an earlier decoder is missing."""
    usable = []
    for index in range(count):
        cmd = inputs(args) + ['-map', f'0:a:{index}', '-frames:a', '1', '-f', 's16le', '-']
        result = subprocess.run(cmd, capture_output=True)
        if not result.returncode and result.stdout:
            usable.append(index)
            continue
        message = f'Skipping audio track {index+1} (0:a:{index}): FFmpeg could not decode it.'
        print(message, file=sys.stderr)
        if getattr(args, 'monitor', None):
            args.monitor.warn(message)
    return usable


def command(args, target, duration, tracks, extras):
    name, width, height = target
    seek = None
    if args.preview and not args.cut and args.focus != 'auto' and not args.focus_at and not args.subtitles:
        # Seek once per size instead of decoding half of a long clip repeatedly.
        seek = max(0, duration/2 - .04)
    cmd = inputs(args, seek)
    graph = ['[0:V:0]' + video_filters(args, width, height, duration) + '[picture]']
    video = '[picture]'
    if args.watermark:
        cmd.extend(['-i', str(args.watermark.absolute())])
        graph.append('[picture][1:v:0]overlay=W-w-16:H-h-16[marked]')
        video = '[marked]'

    if args.preview:
        return cmd + ['-filter_complex', ';'.join(graph), '-map', video, '-frames:v', '1',
                      '-c:v', 'png', '-f', 'image2pipe', '-']
    audio = []
    if extras:
        labels = [f'[0:a:{tracks[0]}]'] if tracks else ['[bed]']
        if not tracks:
            graph.append(f'anullsrc=r=48000:cl=stereo:d={duration}[bed]')
        for i, (source, start, volume) in enumerate(extras, 2 if args.watermark else 1):
            cmd.extend(['-i', str(source)])
            labels.append(f'[sound{i}]')
            graph.append(f'[{i}:a:0]volume={volume},adelay={round(start*1000)}:all=1{labels[-1]}')
        graph.append(''.join(labels) + f'amix=inputs={len(labels)}:duration=longest:normalize=0[mix]')
        audio.append('[mix]')
    audio.extend(f'[0:a:{i}]' for i in tracks[int(bool(extras)):])
    maps = ['-map', video]
    for i, source in enumerate(audio):
        # loudnorm can leave a gap before its final output buffer. Re-clock
        # from actual sample counts, preserving both start offset and tail.
        graph.append(f'{source}atrim=duration={duration},{args.timeline.audio()}loudnorm=I=-16:TP=-1.5:LRA=11,'
                     f'asetpts=N/SR/TB+STARTPTS[a{i}]')
        maps.extend(['-map', f'[a{i}]'])
    if args.subtitles and args.caption_mode == 'track':
        stream = 1 + int(bool(args.watermark)) + len(extras)
        cmd.extend(['-f', 'srt', '-i', 'caption.srt'])
        maps.extend(['-map', f'{stream}:s:0', '-c:s', 'mov_text', '-metadata:s:s:0', 'title=Captions'])
    cmd.extend(['-filter_complex', ';'.join(graph), *maps, *encoding(args), '-pix_fmt', 'yuv420p'])
    if args.cut:
        # select can lose the nominal rate (7.x) or retain the original
        # EOF timestamp (8.0). Declare the edited timeline to the muxer.
        cmd.extend(['-r:v', str(args.fps), '-t', str(args.timeline.duration)])
    if args.hdr:
        cmd.extend(['-colorspace', 'bt709', '-color_primaries', 'bt709',
                    '-color_trc', 'bt709', '-color_range', 'tv'])
    if audio:
        bitrate = '320k' if args.max or args.ultra else '192k'
        cmd.extend(['-c:a', 'aac', '-b:a', bitrate, '-ar', '48000'])
    return cmd + ['-movflags', '+faststart', './' + name]


def passes(cmd, bitrate, attempt):
    # Use separate logs for concurrent targets and new paths on each retry.
    index = cmd.index('-crf')
    common = cmd[:index] + ['-b:v', str(bitrate)] + cmd[index+2:-1]
    key = hashlib.sha256(cmd[-1].encode()).hexdigest()[:12]
    common += ['-passlogfile', f'pass-{attempt}-{key}']
    yield common + ['-pass', '1', '-f', 'null', '-']
    yield common + ['-pass', '2', cmd[-1]]


def encode(args, stage, cmd, duration, tracks):
    def run(command_line):
        if args.dry_run:
            print(shlex.join(command_line))
        elif getattr(args, 'monitor', None):
            args.monitor.encode(command_line, stage, duration, cmd[-1])
        else:
            args.processes.check(command_line, stage)

    if not args.max_size or args.preview:
        run(cmd)
        return
    # Allow for MP4 boxes, audio packets and imperfect rate control.
    audio = tracks * (320000 if args.ultra else 192000)
    bitrate = int((args.max_size * .96 - 3072) * 8 / duration - audio)
    for attempt in range(4):
        if bitrate < 16000:
            break
        for step in passes(cmd, bitrate, attempt):
            run(step)
        if args.dry_run:
            return
        output = stage / cmd[-1]
        actual = output.stat().st_size
        if actual < args.max_size:
            return
        output.unlink()
        bitrate = int(bitrate * .9 * args.max_size / actual)
    raise ValueError(f'Cannot fit {cmd[-1]} under {args.max_size} bytes. '
                     'Shorten the trim or increase --max-size.')


def verify(path, job, args, duration, tracks):
    name, width, height = job
    length, video, count = media(path)
    if count != tracks:
        raise ValueError(f'Unexpected audio count in {name}')
    if abs(length - duration) > 1 / args.fps + .025:
        raise ValueError(f'Unexpected duration in {name}: {length}s (wanted {duration}s)')
    if (video['height'] != height or (width and video['width'] != width)
            or video.get('sample_aspect_ratio') != '1:1'
            or Fraction(video['avg_frame_rate']) != args.fps):
        raise ValueError(f'Unexpected dimensions, pixel aspect or frame rate in {name}')
    if args.max_size and path.stat().st_size >= args.max_size:
        raise ValueError(f'{name} exceeds the byte limit')
    if args.hdr and any(video.get(key) != 'bt709' for key in
                        ('color_space', 'color_transfer', 'color_primaries')):
        raise ValueError(f'Unexpected SDR colour tags in {name}')


def export(args, batch=False, monitor=None):
    args.monitor = monitor
    for path in (args.input, args.watermark, args.subtitles):
        if path and not path.is_file():
            raise ValueError(f'File not found: {path}')
    duration, video, tracks = media(args.input.absolute(), getattr(args, 'local_only', False))
    args.hdr = video.get('color_transfer') in ('smpte2084', 'arib-std-b67')
    if args.hdr:
        print('Tone mapping HDR to limited-range BT.709 SDR', file=sys.stderr)
    if args.trim:
        start, end = args.trim
        if end > duration + .001:
            raise ValueError(f'Trim exceeds clip duration ({duration}s)')
        duration = end - start
    if args.focus_at and args.focus_at[-1][0] > duration + .001:
        raise ValueError('Focus point falls after the end of the trim.')
    if args.tighten:
        intervals = tighten.proposals(inputs(args), audio_tracks(args, tracks), duration, args.fps)
        print(f'{args.input.name}: {len(intervals)} suggested cuts. No edits applied.')
        for a, b in intervals:
            print(f'  --cut {a:.3f} {b:.3f}')
        return True
    args.timeline = tighten.Timeline(duration, args.fps, args.cut)
    extras = list(mixes(args))
    tracks = list(range(tracks)) if args.preview or args.dry_run else audio_tracks(args, tracks)
    expected = max(len(tracks), int(bool(extras)))
    destination = (args.output_dir or args.input.parent).absolute()
    jobs = list(targets(args))
    commands = [command(args, job, duration, tracks, extras) for job in jobs]
    source_duration = duration
    duration = args.timeline.duration
    if args.dry_run:
        print(f'Stage in a private directory under {destination}')
        if args.subtitles:
            print(f'Copy {args.subtitles} to caption.srt')
        for cmd in commands:
            encode(args, None, cmd, duration, expected)
        return True

    destination.mkdir(parents=True, exist_ok=True)
    names = [name for name, _, _ in jobs]
    if args.preview:
        names = [f'{args.input.stem}_preview.png']
    if batch:
        # Match both the source and the recipe. A changed file or settings
        # mismatch is a conflict, never permission to replace an old post.
        files = [args.input, args.watermark, args.subtitles, *(e[0] for e in extras)]
        stamps = [(p.stat().st_size, p.stat().st_mtime_ns) for p in files if p]
        recipe = json.dumps([commands, stamps, args.max_size, args.focus, args.focus_at])
        key = hashlib.sha256(recipe.encode()).hexdigest()[:24]
        marker = f'.finished-{key}.json'
        receipt = destination / marker
        if receipt.is_file() and all((destination / n).is_file() for n in names):
            sizes = {n: (destination / n).stat().st_size for n in names}
            if json.loads(receipt.read_text()) == sizes:
                return False
    for name in names:
        if os.path.lexists(destination / name):
            raise FileExistsError(f'Refusing to replace {destination / name}')

    stage = Path(tempfile.mkdtemp(dir=destination, prefix='.videomagic-'))
    try:
        # Exercise the publication primitive with private disposable files.
        test = stage / 'link-source'
        test.touch()
        try:
            os.link(test, stage / 'link-target')
        except OSError as exc:
            raise OSError(f'Cannot create hard links in {destination}. Choose a different '
                          f'output drive with -o before encoding. {exc}') from exc
        (stage / 'link-target').unlink()
        test.unlink()
        if args.subtitles:
            captions.normalize(args.subtitles, stage / 'caption.srt', source_duration, args.timeline)
        start = time.monotonic()
        if args.focus_at:
            keyframes(args.focus_at, stage)
        if args.focus == 'auto':
            track(inputs(args), args.crop, stage, monitor)
        if args.preview:
            labels = {'youtube': 'YouTube', 'tiktok': 'TikTok', 'instagram': 'Instagram',
                      'reels': 'Reels', 'cinematic': 'Cinematic'}
            sites = {(w, h): labels[key] for key, (_, w, h) in FORMATS.items()}
            frames = [(sites[w, h], w, h, cmd) for (_, w, h), cmd in zip(jobs, commands)]
            contact_sheet(stage, names[0], frames)
        else:
            args.processes = monitor.processes if monitor else Processes()
            run_formats(commands, args.parallel, args.processes,
                        lambda cmd: encode(args, stage, cmd, duration, expected))
            for job in jobs:
                path = stage / job[0]
                if args.caption_mode == 'track':
                    width = job[1] or media(path)[1]['width']
                    captions.position_track(path, site_for(*job[1:]), width, job[2])
                verify(path, job, args, duration, expected)
                if args.check:
                    report = inspect_post(path, site_for(*job[1:]), media(path),
                                          monitor.analyze if monitor else subprocess.run)
                    if monitor:
                        monitor.report(report)
                    else:
                        print(report['scope'], report['summary'], report['date'], report['source'])
                        for message in report['messages']:
                            print(' -', message)
        elapsed = time.monotonic() - start
        if batch:
            sizes = {n: (stage / n).stat().st_size for n in names}
            (stage / marker).write_text(json.dumps(sizes))
        if (args.metrics or args.ultra) and not args.preview:
            log = f'perf_log_{time.time_ns()}.txt'
            size = sum((stage / name).stat().st_size for name in names)
            level = 'lossless' if args.max else args.quality or args.preset
            (stage / log).write_text(
                f'Encoder: {encoding(args)[1]}\nQuality: {level}\n'
                f'Duration: {duration:.3f}s\nProcessing time: {elapsed:.3f}s\n'
                f'Speed: {duration/elapsed:.2f}x\nInput bytes: {args.input.stat().st_size}\n'
                f'Output bytes: {size}\n', encoding='utf-8')
            names.append(log)
        if monitor:
            monitor.publishing()
        for name in names:
            # Atomic create without replacement, even if another job finished meanwhile.
            os.link(stage / name, destination / name)
            print(destination / name)
        if batch and not receipt.exists():
            os.link(stage / marker, receipt)
        return True
    finally:
        if args.keep_temp:
            print(f'Staging directory: {stage}')
        else:
            shutil.rmtree(stage)


ERRORS = (OSError, ValueError, csv.Error, subprocess.CalledProcessError)


def main(args):
    if args.save_preset and not args.dry_run and not args.tighten:
        path = preset_path(args.settings_dir, args.save_preset)
        if os.path.lexists(path):
            raise FileExistsError(f'Preset already exists: {path}')
    if not args.input.is_dir():
        export(args)
        if args.save_preset and not args.dry_run and not args.tighten:
            save_preset(args)
        return
    root = args.output_dir or args.input / 'exports'
    suffixes = {'.mp4', '.mov', '.avi', '.mkv', '.webm', '.m4v', '.mts', '.m2ts'}
    done = skipped = failed = 0
    for path in sorted(args.input.iterdir()):
        if not path.is_file() or path.suffix.lower() not in suffixes:
            continue
        clip = copy.copy(args)
        clip.input = path
        clip.output_dir = root / path.name
        try:
            if export(clip, batch=True):
                done += 1
            else:
                skipped += 1
                print(f'Skipped {path.name}')
        except ERRORS as exc:
            print(f'Failed {path.name}: {exc}', file=sys.stderr)
            failed += 1
    action = 'analyzed' if args.tighten else 'planned' if args.dry_run else 'finished'
    print(f'{done} {action}, {skipped} skipped, {failed} failed')
    if failed:
        sys.exit(1)
    if (done or skipped) and args.save_preset and not args.dry_run and not args.tighten:
        save_preset(args)


if __name__ == '__main__':
    try:
        main(parse_args())
    except KeyboardInterrupt:
        print('Export cancelled.', file=sys.stderr)
        sys.exit(130)
    except ERRORS as exc:
        sys.exit(f'VideoMagic failed: {exc}')
