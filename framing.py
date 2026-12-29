"""Horizontal framing and contact sheets shared by all export profiles."""
import io
import subprocess
import sys
from statistics import median

RATE = 6
WIDTH = 96
HEIGHT = 54


def focus_value(text):
    names = {'left': 0, 'centre': .5, 'center': .5, 'right': 1, 'auto': 'auto'}
    if text in names:
        return names[text]
    value = float(text.removesuffix('%'))
    if not 0 <= value <= 100:
        raise ValueError('focus must be between 0 and 100 percent')
    return value / 100


def motion_position(previous, current):
    # Reject near-static shots, global changes and widely separated movers.
    columns = [0] * WIDTH
    for i, (a, b) in enumerate(zip(previous, current)):
        if abs(a - b) > 22:
            columns[i % WIDTH] += 1
    count = sum(columns)
    if count < 9 or count > WIDTH * HEIGHT * .35:
        return None
    centre = sum(i * n for i, n in enumerate(columns)) / count
    spread = sum((i-centre)**2 * n for i, n in enumerate(columns)) / count
    return None if spread > (WIDTH * .19)**2 else (centre + .5) / WIDTH


def smooth(samples):
    # Bridge gaps by holding the last reliable subject. A symmetric median
    # removes isolated spikes without introducing a persistent tracking lag.
    position = next((x for x in samples if x is not None), .5)
    held = []
    for sample in samples:
        if sample is not None:
            position = sample
        held.append(position)
    result = []
    for i in range(len(held)):
        target = median(held[max(0, i-1):i+2])
        if not result:
            position = target
        elif abs(target-position) > .015:
            position += max(-.065, min(.065, (target-position)*.68))
        result.append(position)
    return result


def track(inputs, crop, stage, monitor=None):
    filters = f'crop=trunc(iw*{100-2*crop}/200)*2:ih,fps={RATE},scale={WIDTH}:{HEIGHT},format=gray'
    cmd = [*inputs, '-map', '0:V:0', '-vf', filters, '-f', 'rawvideo', '-']
    samples = []
    previous = None
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
        while True:
            if monitor and monitor.cancelled.is_set():
                proc.kill()
                raise ValueError('Cancelled')
            frame = proc.stdout.read(WIDTH * HEIGHT)
            if not frame:
                break
            if previous:
                samples.append(motion_position(previous, frame))
            previous = frame
        if proc.wait():
            raise ValueError('Auto focus analysis failed')
    uncertain = samples.count(None)
    if not samples or uncertain:
        reason = 'holding position' if uncertain < len(samples) else 'using centre'
        print(f'Auto focus unsure: {uncertain}/{len(samples)} usable intervals lacked '
              f'local motion, {reason}. Check --preview.', file=sys.stderr)
    positions = smooth(samples) or [.5]
    # sendcmd avoids command-line length limits. Crop evaluates x per frame,
    # interpolating continuously between the six measurements per second.
    with (stage / 'motion.txt').open('w', encoding='ascii') as handle:
        for i, start in enumerate(positions):
            end = positions[min(i+1, len(positions)-1)]
            t = i / RATE
            x = f'({start:.7f}+({end-start:.7f})*clip((t-{t:.7f})*{RATE},0,1))'
            handle.write(f"{t:.7f} crop@focus x 'clip(iw*{x}-ow/2,0,iw-ow)';\n")
    return {'positions': positions, 'rate': RATE, 'uncertain': not samples or bool(uncertain)}


def framing(focus, width, height):
    ratio = f'{width}/{height}'
    auto = focus == 'auto'
    prefix = 'sendcmd=f=motion.txt,' if auto else ''
    x = '(iw-ow)*0.5' if auto else f'(iw-ow)*{focus}'
    return (prefix + f"crop@focus='min(iw,ih*{ratio}/sar)':'min(ih,iw*sar/({ratio}))'"
            f":x='{x}':y=(ih-oh)/2")


def contact_sheet(stage, name, frames):
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError as exc:
        raise ValueError('Preview needs Pillow 10.1+ (python -m pip install Pillow)') from exc
    canvas = Image.new('RGB', (32 + 230*len(frames), 418), '#101721')
    draw = ImageDraw.Draw(canvas)
    title = ImageFont.load_default(size=21)
    label = ImageFont.load_default(size=16)
    small = ImageFont.load_default(size=14)
    draw.text((25, 20), 'Crop preview', font=title, fill='#f8fafc')
    draw.line((26, 60, canvas.width-26, 60), fill='#354150')
    for index, (site, width, height, command) in enumerate(frames):
        data = subprocess.check_output(command, cwd=stage)
        if not data:
            raise ValueError('No preview frame available')
        image = Image.open(io.BytesIO(data))
        image.thumbnail((210, 260), Image.Resampling.LANCZOS)
        x = 131 + index * 230
        canvas.paste(image, (x-image.width//2, 201-image.height//2))
        draw.text((x, 356), site, font=label, anchor='mm', fill='#f8fafc')
        draw.text((x, 382), f'{width} x {height}', font=small, anchor='mm', fill='#7adfd1')
    canvas.save(stage / name)


def keyframes(points, stage):
    """Use the same crop travel percentages as --focus, interpolated in time."""
    if points[0][0] > 0:
        points = [(0, points[0][1]), *points]
    with (stage / 'motion.txt').open('w', encoding='ascii') as handle:
        for i, (time, start) in enumerate(points):
            end_time, end = points[i+1] if i+1 < len(points) else (time+1, start)
            expression = f'{start}+({end-start})*clip((t-{time})/{end_time-time},0,1)'
            handle.write(f"{time:.8f} crop@focus x '(iw-ow)*({expression})';\n")
