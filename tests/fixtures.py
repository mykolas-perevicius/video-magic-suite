import json
import subprocess
from pathlib import Path


def probe(path):
    return json.loads(subprocess.check_output([
        'ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', path
    ]))


def generate(root):
    for name, size, tracks in [
        ('landscape', '320x180', 1), ('portrait', '180x320', 1),
        ('silent', '320x180', 0), ('dual', '320x180', 2),
        ('variable', '320x180', 1), ('with spaces', '320x180', 1),
    ]:
        cmd = ['ffmpeg', '-v', 'error', '-n', '-f', 'lavfi', '-i',
               f'testsrc2=size={size}:rate=30:duration=0.4']
        for i in range(tracks):
            cmd += ['-f', 'lavfi', '-i', f'sine=f={440 + i*220}:d=0.4:r=48000']
        cmd += ['-map', '0:v']
        for i in range(tracks):
            cmd += ['-map', f'{i+1}:a']
        if name == 'variable':
            cmd += ['-vf', "select='lt(n,5)+mod(n,2)'", '-fps_mode', 'vfr']
        subprocess.run(cmd + ['-c:v', 'libx264', '-c:a', 'aac', root / f'{name}.mp4'], check=True)
    subprocess.run(['ffmpeg', '-v', 'error', '-n', '-f', 'lavfi', '-i',
                    'color=red:s=48x48', '-frames:v', '1', root / 'mark.png'], check=True)
    subprocess.run(['ffmpeg', '-v', 'error', '-n', '-f', 'lavfi', '-i',
                    'sine=f=880:d=0.2', root / 'tone.wav'], check=True)
    (root / 'mix.csv').write_text('file,start,volume\ntone.wav,0.05,0.5\n')
    (root / 'caption.srt').write_text('1\n00:00:00,000 --> 00:00:00,390\nHello\n')


def phone_clips(root):
    for transfer in ('smpte2084', 'arib-std-b67'):
        convert = ('zscale=matrixin=709:primariesin=709:transferin=709:rangein=limited:'
                   f'matrix=2020_ncl:primaries=2020:transfer={transfer}:npl=100,format=yuv420p10le')
        subprocess.run([
            'ffmpeg', '-v', 'error', '-n', '-f', 'lavfi', '-i',
            'smptebars=size=320x180:rate=20:duration=0.4', '-vf', convert,
            '-c:v', 'ffv1', '-color_trc', transfer, '-colorspace', 'bt2020nc',
            '-color_primaries', 'bt2020', root / (transfer + '.mkv')], check=True)

    # White flashes and audio bursts start together at .5s and 1.5s.
    subprocess.run([
        'ffmpeg', '-v', 'error', '-n', '-f', 'lavfi', '-i',
        'color=black:s=320x180:r=30:d=2', '-f', 'lavfi', '-i',
        "aevalsrc='if(between(mod(t,1),0.5,0.65),0.3*sin(2764*t),0)':s=48000:d=2",
        '-vf', "drawbox=color=white:t=fill:enable='between(mod(t,1),0.5,0.65)',"
               "select='not(mod(n,3))+gte(n,30)'", '-fps_mode', 'vfr',
        '-c:v', 'libx264', '-c:a', 'aac', root / 'flashes.mov'], check=True)


def focus_clips(root):
    for name, source in [
        ('runner', 'color=black:s=480x270:d=2:r=24[bg];color=white:s=42x56:d=2:r=24[box];'
                   "[bg][box]overlay=x='45+155*t':y=100"),
        ('still', 'color=black:s=480x270:d=0.5:r=20,'
                  'drawbox=x=0:y=0:w=160:h=270:color=red:t=fill,'
                  'drawbox=x=160:y=0:w=160:h=270:color=green:t=fill,'
                  'drawbox=x=320:y=0:w=160:h=270:color=blue:t=fill'),
    ]:
        subprocess.run(['ffmpeg', '-v', 'error', '-n', '-f', 'lavfi', '-i', source,
                        '-c:v', 'libx264', root / (name + '.mp4')], check=True)


def pauses(root):
    """Two gaps, with optional commentary during only the first gap."""
    source = root / 'pauses.mp4'
    signal = "if(between(t,1,2.6)+between(t,3.6,5.2),0,0.4*sin(2764*t))"
    subprocess.run([
        'ffmpeg', '-v', 'error', '-n', '-f', 'lavfi', '-i',
        "color=black:s=160x90:r=20:d=6,drawbox=color=white:t=fill:enable='gte(t,5.2)'",
        '-f', 'lavfi', '-i', f"aevalsrc='{signal}':s=48000:d=6",
        '-c:v', 'libx264', '-c:a', 'aac', source], check=True)
    (root / 'pauses.vtt').write_text(
        'WEBVTT\n\n00:00.500 --> 00:01.500\nFirst\n\n'
        '00:01.600 --> 00:02.200\nInside gap\n\n'
        '00:02.700 --> 00:03.500\nMiddle\n\n'
        '00:05.200 --> 00:05.900\nLast\n')
    return source
