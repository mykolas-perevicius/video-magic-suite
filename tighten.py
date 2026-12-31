"""Find quiet intervals and express explicitly accepted edits on one timeline."""
import math
import re
import subprocess


def intersection(left, right):
    """Intersect two sorted, non-overlapping lists of time ranges."""
    i = j = 0
    while i < len(left) and j < len(right):
        a, b = left[i]
        c, d = right[j]
        if max(a, c) < min(b, d):
            yield max(a, c), min(b, d)
        if b < d:
            i += 1
        else:
            j += 1


def proposals(inputs, tracks, duration, fps):
    if not tracks:
        raise ValueError('Tighten needs a decodable audio track.')
    quiet = [(0, duration)]
    for track in tracks:
        cmd = [*inputs, '-v', 'info', '-nostats', '-map', f'0:a:{track}',
               '-af', 'silencedetect=noise=-38dB:d=1', '-f', 'null', '-']
        result = subprocess.run(cmd, capture_output=True, check=True)
        spans = []
        start = None
        for key, value in re.findall(r'silence_(start|end): ([-+.\deE]+)',
                                     result.stderr.decode(errors='replace')):
            if key == 'start':
                start = float(value)
            elif start is not None:
                spans.append((start, float(value)))
                start = None
        quiet = list(intersection(quiet, spans))
        if not quiet:
            return []
    # Leave breathing room at both ends. Show exactly the cuts we will apply.
    return [(round((a+.15)*fps)/fps, round((b-.15)*fps)/fps)
            for a, b in quiet if b-a >= 1 and not (a <= .01 and b >= duration-.01)]


class Timeline:
    """Input seconds are relative to the trim. Snap once to whole video frames."""
    def __init__(self, duration, fps, cuts):
        self.fps = fps
        self.frames = []
        count = math.floor(duration*fps + .5)
        for a, b in cuts or ():
            first, limit = round(a*fps), round(b*fps)
            if not 0 <= a < b <= duration or first >= limit:
                raise ValueError('A cut must remove at least one frame inside the trim.')
            if self.frames and first < self.frames[-1][1]:
                raise ValueError('Cuts must be ordered and must not overlap.')
            self.frames.append((first, limit))
        removed = sum(b-a for a, b in self.frames)
        if removed and removed >= count:
            raise ValueError('Keep at least one frame.')
        self.duration = duration - removed/fps
        self.cuts = [(a/fps, b/fps) for a, b in self.frames]

    def output_ms(self, stamp):
        t = stamp/1000
        return stamp - round(1000*sum(max(0, min(t, b)-a) for a, b in self.cuts))

    def video(self):
        drop = '+'.join(f'between(n,{a},{b-1})' for a, b in self.frames)
        return f"select='not({drop})',setpts=N/({self.fps}*TB)"

    def audio(self):
        # Use millisecond blocks so the join cannot drift by an AAC packet per
        # cut. Round absolute boundaries, not the length of each kept span.
        if not self.frames:
            return ''
        drop = '+'.join(f'between(n,{round(1000*a)},{round(1000*b)-1})' for a, b in self.cuts)
        return ("aresample=48000:async=1:first_pts=0,asetnsamples=n=48:p=0,"
                f"aselect='not({drop})',asetpts=N/SR/TB,")


def preview(inputs, track, start, end, duration):
    """Audition one second on each side of a proposed join, without encoding a post."""
    import io
    import wave

    output = io.BytesIO()
    with wave.open(output, 'wb') as wav:
        wav.setparams((1, 2, 24000, 0, 'NONE', 'PCM'))
        for left, right in ((max(0, start-1), start), (end, min(duration, end+1))):
            if right <= left:
                continue
            samples = subprocess.check_output([
                *inputs, '-map', f'0:a:{track}', '-af', f'atrim=start={left}:end={right}',
                '-ac', '1', '-ar', '24000', '-f', 's16le', '-'])
            wav.writeframes(samples)
    return output.getvalue()
