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
