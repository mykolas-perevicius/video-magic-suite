"""Normalize plain UTF-8 SRT and WebVTT, ignoring author positioning and markup."""
import html
import re
import textwrap

from posting import RULES

STAMP = r'(?:(?:\d+):)?\d{2}:\d{2}[.,]\d{3}'


def timestamp(text):
    minutes, seconds, ms = text.replace('.', ',').replace(',', ':').split(':')[-3:]
    hours = int(text.split(':')[0]) if text.count(':') == 2 else 0
    if int(minutes) >= 60 or int(seconds) >= 60:
        raise ValueError('Invalid caption timestamp')
    return ((hours*60 + int(minutes))*60 + int(seconds))*1000 + int(ms)


def display(ms):
    seconds, ms = divmod(ms, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f'{hours:02}:{minutes:02}:{seconds:02},{ms:03}'


def normalize(source, target, duration, timeline=None):
    if source.suffix.lower() not in ('.srt', '.vtt') or source.stat().st_size > 4_000_000:
        raise ValueError('Choose an SRT or VTT file under 4 MB.')
    # A whitespace-only WebVTT payload line is not an empty line.
    separator = r'\n{2,}' if source.suffix.lower() == '.vtt' else r'\n[ \t]*\n+'
    blocks = re.split(separator, source.read_text(encoding='utf-8-sig').strip())
    cues = []
    for block in blocks:
        lines = block.splitlines()
        if not lines or lines[0].startswith(('WEBVTT', 'NOTE', 'STYLE', 'REGION')):
            continue
        if '-->' not in lines[0]:
            lines.pop(0)
        match = lines and re.fullmatch(f'({STAMP}) +--> +({STAMP})(?: .*|)', lines[0].strip())
        if not match:
            raise ValueError('Invalid SRT or VTT cue. Check the timestamps.')
        start, end = map(timestamp, match.groups())
        if end <= start:
            raise ValueError('Caption end must follow its start.')
        text = html.unescape(re.sub('<[^>]*>', '', ' '.join(lines[1:])))
        text = ' '.join(text.split()).translate(str.maketrans({'{': '(', '}': ')', '\\': '/', '<': '‹', '>': '›'}))
        end = min(end, round(duration*1000))
        if timeline:
            start, end = timeline.output_ms(start), timeline.output_ms(end)
        if end <= start or not text:
            continue
        # Split long cues into successive two-line pages on the same timeline.
        rows = textwrap.wrap(text, 28)
        pages = ['\n'.join(rows[i:i+2]) for i in range(0, len(rows), 2)]
        if end-start < len(pages):
            raise ValueError('Caption is too long for its duration.')
        for i, page in enumerate(pages):
            left = start + (end-start)*i//len(pages)
            right = start + (end-start)*(i+1)//len(pages)
            cues.append(f'{len(cues)+1}\n{display(left)} --> {display(right)}\n{page}\n')
    if not cues:
        raise ValueError('No readable captions fall inside the trimmed clip.')
    target.write_text('\n'.join(cues), encoding='utf-8')


def burn_filter(site):
    # libass uses a 384 x 288 script canvas for converted SRT.
    side, bottom = RULES[site]['safe_percent']
    x, y = round(384*side/100), round(288*bottom/100)
    size = {'tiktok': 8, 'reels': 10, 'instagram': 12}.get(site, 15)
    return ("subtitles=caption.srt:force_style='Alignment=2,Outline=1,Shadow=0,"
            f"FontSize={size},MarginV={y},MarginL={x},MarginR={x}'")


def position_track(path, site, width, height):
    """Set the ISO timed-text default box in our own staged FFmpeg MP4.

    Modify fixed-size fields only, leaving chunk offsets and samples intact.
    Some players override these defaults with viewer preferences.
    """
    import struct

    def boxes(start, end, kind):
        while start + 8 <= end:
            stream.seek(start)
            size, tag = struct.unpack('>I4s', stream.read(8))
            header = 8
            if size == 1:
                size, = struct.unpack('>Q', stream.read(8))
                header = 16
            if size < header or start + size > end:
                raise ValueError('Invalid MP4 box in staged output')
            if tag == kind:
                yield start + header, start + size
            start += size

    def children(box, tag):
        return boxes(*box, tag)

    side, bottom = RULES[site]['safe_percent']
    x = round(width * side / 100)
    y = height - round(height * bottom / 100)
    with path.open('r+b') as stream:
        for movie in boxes(0, path.stat().st_size, b'moov'):
            for track in children(movie, b'trak'):
                parents = [track]
                for tag in (b'mdia', b'minf', b'stbl', b'stsd'):
                    parents = [child for p in parents for child in children(p, tag)]
                for start, end in parents:
                    for entry, stop in boxes(start+8, end, b'tx3g'):
                        if stop-entry < 38:
                            raise ValueError('Incomplete timed text entry')
                        _, header_end = next(children(track, b'tkhd'))
                        stream.seek(header_end - 8)
                        stream.write(struct.pack('>II', width << 16, height << 16))
                        stream.seek(entry + 18)
                        stream.write(struct.pack('>4H', y-height//5, x, y, width-x))
                        stream.seek(entry + 33)
                        stream.write(bytes([min(255, round(min(width, height)*.042))]))
                        return
    raise ValueError('No selectable caption track was written')
