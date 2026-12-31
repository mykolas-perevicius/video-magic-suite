"""Offline delivery checks. Service rules and editing advice are separate."""
import json
import re
import subprocess
from fractions import Fraction
from pathlib import Path

RULES = json.loads(Path(__file__).with_name('platforms.json').read_text(encoding='utf-8'))


def limits(site, duration, size, video):
    rules = RULES[site]
    messages = []
    if not rules['seconds'] or not rules['bytes']:
        messages.append('Length and file size limits could not be confirmed. Check the upload screen.')
    if rules.get('minimum', 0) > duration:
        messages.append(f"Too short. Use at least {rules['minimum']} seconds.")
    if rules['seconds'] and duration > rules['seconds']:
        messages.append(f"Too long. Trim to {rules['seconds'] // 60} minutes or less.")
    if rules['bytes'] and size > rules['bytes']:
        messages.append(f"Too large. Use --max-size {rules['bytes']//1000000}MB.")
    if 'verification_after' in rules and duration > rules['verification_after']:
        messages.append('This length requires a verified account.')
    if 'fps' in rules:
        low, high = rules['fps']
        if not low <= Fraction(video['avg_frame_rate']) <= high:
            messages.append(f'Frame rate is outside the supported {low}–{high} fps range.')
    if 'preferred_ratio' in rules:
        x, y = rules['preferred_ratio']
        if video['width'] * y != video['height'] * x:
            messages.append(f'The app may crop this frame. It recommends {x} by {y}.')
    return messages


def inspect_post(path, site, info, run=subprocess.run):
    duration, video, tracks = info
    rules = RULES[site]
    guide = RULES['guidance']
    size = path.stat().st_size
    messages = limits(site, duration, size, video)
    cmd = ['ffmpeg', '-nostdin', '-hide_banner', '-nostats', '-t', str(guide['sample_seconds']),
           '-i', str(path.absolute()), '-map', '0:V:0', '-vf', 'cropdetect=limit=24:round=2']
    if tracks:
        cmd += ['-map', '0:a:0', '-af', 'ebur128=framelog=verbose']
    else:
        messages.append('No audio track. Check that silence is intentional.')
    result = run(cmd + ['-f', 'null', '-'], capture_output=True, check=True)
    log = result.stderr.decode(errors='replace')
    crops = re.findall(r'crop=(\d+):(\d+):', log)
    if crops:
        w, h = map(int, crops[-1])
        ratio = min(w/video['width'], h/video['height'])
        if 0 < ratio < 1 - guide['bar_fraction']:
            messages.append('Possible black bars. Check framing before posting.')
    else:
        messages.append('Could not confirm whether there are black bars.')
    levels = re.findall(r'I:\s+(-?[\d.]+) LUFS', log)
    loudness = ''
    if tracks:
        if levels and duration >= .4:
            value = float(levels[-1])
            loudness = f' · {value:g} LUFS'
            if value < guide['quiet_lufs']:
                messages.append('Audio may sound too quiet. Listen before posting.')
            if value > guide['loud_lufs']:
                messages.append('Audio is very loud. Turn it down to avoid harsh playback.')
        else:
            messages.append('Could not confirm loudness on this sample.')
    return {'site': site, 'scope': rules['scope'], 'date': rules['checked'],
            'source': rules['source'], 'messages': messages,
            'summary': f'{duration:.2f} s · {size/1e6:.2f} MB{loudness}'}
