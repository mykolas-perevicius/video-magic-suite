import sys
import array
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

from fixtures import focus_clips, generate, phone_clips, probe
from test_exports import CliTests, MAIN


def pixels(path, size, fmt='rgb24'):
    return subprocess.check_output(['ffmpeg', '-v', 'error', '-i', path,
                                    '-vf', f'scale={size}', '-pix_fmt', fmt, '-f', 'rawvideo', '-'])


class Posts(CliTests):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix='posts ')
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        generate(cls.root)
        focus_clips(cls.root)
        phone_clips(cls.root)

    def setUp(self):
        self.out = Path(tempfile.mkdtemp(dir=self.root))

    def post(self, clip, *flags, fail=False):
        return self.cli(MAIN, clip, '-o', self.out, '--preset', 'fast', *flags, fail=fail)

    def test_focus(self):
        for setting, index in [('left', 0), ('centre', 1), ('right', 2), ('90%', 2)]:
            with self.subTest(setting=setting):
                self.post('still.mp4', '--tiktok', '--focus', setting, '--fps', '10', '--crop', '0')
                path = next(self.out.glob('*.mp4'))
                rgb = pixels(path, '6:6')[:3]
                self.assertEqual(rgb.index(max(rgb)), index)
                path.unlink()

    def test_tracking(self):
        self.post('runner.mp4', '--focus', 'auto', '--tiktok', '--crop', '0', '--fps', '12')
        frames = pixels(next(self.out.glob('*.mp4')), '54:96', 'gray')
        centres = []
        for i in range(0, len(frames), 54*96):
            frame = frames[i:i+54*96]
            self.assertGreater(sum(frame), 40000)
            centres.append(sum((j % 54) * v for j, v in enumerate(frame))/sum(frame))
        self.assertEqual(len(centres), 24)
        self.assertTrue(all(12 < x < 42 for x in centres), centres)
        self.assertLess(max(abs(a-b) for a, b in zip(centres, centres[1:])), 7)

    def test_preview(self):
        self.post('still.mp4', '--preview', '--focus', 'right', '--crop', '0')
        sheet, = self.out.iterdir()
        with Image.open(sheet) as image:
            self.assertEqual(image.format, 'PNG')
            self.assertEqual(image.size, (1182, 418))
            self.assertGreater(image.getpixel((361, 201))[2], 200)
        result = subprocess.run([sys.executable,
                                 str(Path(__file__).resolve().parents[1]/MAIN),
                                 'still.mp4', '--preview', '--focus', 'auto', '--tiktok'],
                                cwd=self.root, text=True, capture_output=True, check=True)
        self.assertIn('unsure', result.stderr)
        with Image.open(self.root / 'still_preview.png') as image:
            self.assertGreater(image.getpixel((131, 201))[1], 90)

    def test_batch(self):
        folder = self.root / 'inbox'
        folder.mkdir()
        for name in ('a.mp4', 'z.MOV'):
            shutil.copyfile(self.root / 'silent.mp4', folder / name)
        (folder / 'bad.mp4').write_bytes(b'bad clip')
        options = ['--instagram', '--fps', '10']
        self.assertIn('2 finished, 0 skipped, 1 failed', self.post(folder, *options, fail=True))
        files = {p: p.stat().st_mtime_ns for p in self.out.rglob('*.mp4') if p.is_file()}
        self.assertEqual(len(files), 2)
        (folder / 'bad.mp4').unlink()
        self.assertIn('0 finished, 2 skipped, 0 failed', self.post(folder, *options))
        self.assertEqual(files, {p: p.stat().st_mtime_ns for p in files})
        self.assertIn('2 failed', self.post(folder, *options, '--crop', '0', fail=True))

    def test_saved_preset(self):
        flags = ['--settings-dir', self.out, '--fps', '10']
        self.post('silent.mp4', *flags, '--save-preset', 'home', '--tiktok',
                  '--focus', 'right', '--preview')
        settings = json.loads((self.out / 'home.json').read_text())
        self.assertEqual(settings['focus'], '100%')
        self.post('still.mp4', '--settings-dir', self.out, '--use-preset', 'home', '--fps', '20')
        path = next(self.out.glob('*.mp4'))
        self.assertEqual(probe(path)['streams'][0]['avg_frame_rate'], '20/1')
        self.assertGreater(pixels(path, '8:8')[3*4 + 2], 200)
        self.post('silent.mp4', *flags, '--save-preset', '../outside', fail=True)

    def test_two_pass(self):
        options = ['--fps', '20', '--tiktok', '--instagram', '--max-size', '95KB',
                   '--keep-temp', '--trim', '0:00.05', '0.35']
        self.post('dual.mp4', *options)
        self.assertGreaterEqual(len(list(self.out.glob('*/pass-*.log'))), 2)
        outputs = list(self.out.glob('*.mp4'))
        self.assertEqual(len(outputs), 2)
        for path in outputs:
            data = probe(path)
            self.assertLess(int(data['format']['size']), 95000)
            self.assertEqual(len(data['streams']), 3)
            for stream in data['streams']:
                self.assertAlmostEqual(float(stream['duration']), .3, delta=.025)
        self.post('dual.mp4', '--max-size', '5KB', fail=True)
        self.assertFalse((self.out / 'dual_ENHANCED.mp4').exists())

    def test_hdr(self):
        for transfer in ('smpte2084', 'arib-std-b67'):
            self.post(transfer + '.mkv', '--youtube', '--crop', '0', '--fps', '20')
            path = self.out / (transfer + '_YT1080p.mp4')
            video = probe(path)['streams'][0]
            for key in ('color_space', 'color_transfer', 'color_primaries'):
                self.assertEqual(video[key], 'bt709')
            self.assertEqual(video['color_range'], 'tv')
            bars = pixels(path, '70:40')
            white = bars[15:18]
            self.assertLess(max(white)-min(white), 10)
            self.assertTrue(130 < min(white) < 235)
            for i, channel in [(5, 0), (3, 1), (6, 2)]:
                offset = 15 + 30*i
                rgb = bars[offset:offset+3]
                self.assertGreater(rgb[channel], 120)
                self.assertLess(sorted(rgb)[1], 65)

    def test_trim_vfr_sync(self):
        self.post('flashes.mov', '--trim', '0.2', '1.8', '--fps', '30', '--instagram')
        path = next(self.out.glob('*.mp4'))
        video, audio = probe(path)['streams']
        self.assertEqual(video['avg_frame_rate'], '30/1')
        for stream in (video, audio):
            self.assertAlmostEqual(float(stream['duration']), 1.6, delta=.034)
        grey = pixels(path, '2:2', 'gray')[::4]
        samples = array.array('h', subprocess.check_output([
            'ffmpeg', '-v', 'error', '-i', path, '-ac', '1', '-ar', '48000', '-f', 's16le', '-']))
        for second in (0, 1):
            flash = next(i for i, y in enumerate(grey) if i >= 30*second and y > 180)/30
            beep = next(i for i, y in enumerate(samples) if i >= 48000*second and abs(y) > 500)/48000
            self.assertAlmostEqual(flash, second+.3, delta=.034)
            self.assertAlmostEqual(flash, beep, delta=.034)
