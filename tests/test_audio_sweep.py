"""Exercise the real export graph and muxer at both posting rates."""
import array
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fixtures import probe
from studio import engine


class AudioSweep(unittest.TestCase):
    def test_tail(self):
        version = subprocess.check_output(['ffmpeg', '-version'], text=True).splitlines()[0]
        print(version)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 100 Hz timestamps and PCM keep the input lengths exact to .01s.
            for length in (3.53, 4.02, 4.03, 7.51, 10.03, 3.0, 4.0, 5.05, 7.5, 10.0):
                clip = root / f'{length}.mov'
                subprocess.run([
                    'ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                    f'color=s=160x90:r=100:d={length}', '-f', 'lavfi', '-i',
                    f'sine=f=880:d={length}:r=48000', '-c:v', 'libx264', '-preset',
                    'ultrafast', '-c:a', 'pcm_s16le', clip], check=True)
                for fps in (30, 60):
                    with self.subTest(seconds=length, fps=fps):
                        out = root / str(fps)
                        args = engine['parse_args']([str(clip), '--fps', str(fps),
                                                    '--instagram', '--preset', 'fast', '-o', str(out)])
                        # Small square keeps this 5,730-frame regression cheap in CI.
                        with patch.dict(engine['FORMATS'], instagram=('square', 160, 160)):
                            engine['export'](args)
                        path = out / (clip.stem + '_square.mp4')
                        video, audio = probe(path)['streams']
                        self.assertEqual(int(video['nb_frames']), int(length*fps + .5))
                        error = float(audio['duration']) - length
                        packets = json.loads(subprocess.check_output([
                            'ffprobe', '-v', 'error', '-select_streams', 'a:0',
                            '-show_entries', 'packet=pts', '-of', 'json', path]))['packets']
                        pts = [int(p['pts']) for p in packets]
                        step = max(b-a for a, b in zip(pts, pts[1:]))
                        pcm = array.array('h', subprocess.check_output([
                            'ffmpeg', '-v', 'error', '-i', path, '-map', '0:a:0', '-f', 's16le', '-']))
                        # Check actual samples near the original end, not the end of a shortened file.
                        stop = round(length*48000)
                        tail = pcm[stop-960:stop-48]
                        print(f'sweep {length:.2f}s {fps}fps audio_error={1000*error:.3f}ms '
                              f'max_step={step} tail_samples={len(tail)}', flush=True)
                        self.assertLessEqual(abs(error), .023)
                        self.assertLessEqual(step, 1025)
                        self.assertEqual(len(tail), 912)
                        self.assertGreater(max(map(abs, tail)), 500)
