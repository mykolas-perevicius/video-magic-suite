import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from fractions import Fraction
from pathlib import Path

from fixtures import generate, probe

ROOT = Path(__file__).resolve().parents[1]
MAIN = 'video-magic.py'
BASH = 'video-magic.sh'
MAX = 'video-magic-max.py'
ULTRA = 'video-magic-ultra.py'
YT = (1920, 1080)
TT = (1080, 1920)
IG = (1080, 1080)
ALL = [YT, TT, IG, (1080, 1350), (3840, 1600)]


class CliTests(unittest.TestCase):
    def cli(self, script, *args, fail=False):
        bash = r'C:\Program Files\Git\bin\bash.exe' if os.name == 'nt' else 'bash'
        runner = {BASH: [bash], 'VideoMagic.ps1': ['pwsh', '-NoProfile', '-File']}
        script_path = (ROOT / script).as_posix()
        result = subprocess.run(
            [*runner.get(script, [sys.executable]), script_path, *args],
            cwd=self.root, capture_output=True, text=True, timeout=180)
        self.assertEqual(result.returncode == 0, not fail, result.stdout + result.stderr)
        if fail:
            self.assertTrue(result.stderr)
        return result.stdout


class Exports(CliTests):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="video's tests ")
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        generate(cls.root)
        cls.originals = {p: p.read_bytes() for p in cls.root.iterdir()}

    def tearDown(self):
        for path, data in self.originals.items():
            self.assertEqual(path.read_bytes(), data, path)

    def check_media(self, path, fps, tracks):
        data = probe(path)
        self.assertEqual(int(data['format']['size']), path.stat().st_size)
        self.assertGreater(path.stat().st_size, 0)
        video, *audio = data['streams']
        self.assertEqual(video['codec_name'], 'h264')
        self.assertEqual(video['sample_aspect_ratio'], '1:1')
        width, height = video['width'], video['height']
        self.assertEqual(Fraction(video['display_aspect_ratio'].replace(':', '/')),
                         Fraction(width, height))
        for key in ('avg_frame_rate', 'r_frame_rate'):
            self.assertEqual(Fraction(video[key]), fps)
        self.assertAlmostEqual(float(data['format']['duration']), .4, delta=max(.025, 1/fps))
        self.assertAlmostEqual(float(video['duration']), .4, delta=1/fps)
        if fps == 15:
            self.assertEqual(int(video['nb_frames']), 6)
        self.assertEqual(len(audio), tracks)
        for stream in audio:
            self.assertEqual(stream['codec_name'], 'aac')
            self.assertEqual(stream['sample_rate'], '48000')
            self.assertAlmostEqual(float(stream['duration']), .4, delta=.025)
        return width, height

    def export(self, script, clip, args, sizes, fps=60, tracks=None, output='-o'):
        directory = Path(tempfile.mkdtemp(dir=self.root))
        self.cli(script, clip + '.mp4', output, directory, *args)
        if tracks is None:
            tracks = {'dual': 2, 'silent': 0}.get(clip, 1)
        files = list(directory.glob('*.mp4'))
        self.assertCountEqual([self.check_media(f, fps, tracks) for f in files], sizes)
        return directory

    def test_help(self):
        for script in (MAIN, BASH, MAX, ULTRA):
            for flag in ('-h', '--help', '-v', '--version'):
                self.assertTrue(self.cli(script, flag))

    def test_variable_input_has_uneven_frame_spacing(self):
        pts = subprocess.check_output([
            'ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
            'packet=pts', '-of', 'csv=p=0', self.root / 'variable.mp4'])
        times = sorted(map(int, pts.split()))
        self.assertGreater(len({b - a for a, b in zip(times, times[1:])}), 1)

    def test_formats(self):
        self.export(MAIN, 'portrait', ['--all-formats', '--parallel', '2', '--preset',
                    'fast', '--fps', '15', '--no-gpu'], ALL, 15, output='--output-dir')
        self.export(MAIN, 'variable', ['--youtube', '--tiktok', '--instagram', '--reels',
                    '--cinematic', '--fps', '24', '--preset', 'balanced', '--crop', '0',
                    '--parallel', '1'], ALL, 24)
        self.export(MAIN, 'dual', ['--youtube', '--preset', 'quality'], [YT])
        self.export(MAIN, 'landscape', [], [(1608, 1080)])

    def test_bash(self):
        self.export(BASH, 'with spaces', ['-c', '10', '-p', 'fast', '--all'], [YT, TT, IG])
        self.export(BASH, 'silent', ['--crop', '0', '--preset', 'balanced', '--youtube',
                    '--instagram', '--tiktok'], [YT, IG, TT], output='--output')
        self.export(BASH, 'portrait', ['--preset', 'quality'], [(506, 1080)])

    def test_profiles(self):
        self.export(MAX, 'silent', ['--crop', '0', '--youtube', '--no-gpu'], [YT])
        self.export(MAX, 'variable', [], [YT], output='--output-dir')
        for level in ('excellent', 'near-lossless', 'lossless'):
            with self.subTest(quality=level):
                directory = self.export(ULTRA, 'dual', ['--quality', level, '--crop', '5'],
                                        [YT], output='--output-dir')
                self.assertEqual(len(list(directory.glob('perf_log_*.txt'))), 1)
        self.export(ULTRA, 'portrait', [], [YT])

    def test_effects(self):
        effects = ['--watermark', 'mark.png', '--subtitles', 'caption.srt',
                   '--sfx-csv', 'mix.csv', '--music-csv', 'mix.csv']
        directory = self.export(MAIN, 'silent', [*effects, '--keep-temp', '--instagram'],
                                [IG], tracks=1)
        self.assertTrue(list(directory.glob('*/caption.srt')))
        output = next(directory.glob('*.mp4'))
        decode = ['ffmpeg', '-v', 'error', '-i', output]
        pixel = subprocess.check_output(decode + [
            '-vf', 'crop=8:8:1036:1036,scale=1:1', '-frames:v', '1',
            '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-'])
        red, green, blue = pixel
        self.assertGreater(red, 200)
        self.assertLess(max(green, blue), 40)
        samples = subprocess.check_output(decode + ['-f', 's16le', '-'])
        self.assertTrue(any(samples))
        self.export(MAIN, 'dual', effects + ['--youtube'], [YT])

    def test_dry_run(self):
        plan = self.cli(MAIN, 'with spaces.mp4', '--dry-run', '--all-formats', '-o', 'absent')
        self.assertIn('ffmpeg', plan)
        self.assertFalse((self.root / 'absent').exists())

    def test_failures(self):
        for flags in (['--crop', '50'], ['--crop', '-1'], ['--fps', '0'], ['--parallel', '0'],
                      ['--watermark', 'missing.png'], ['--music-csv', 'caption.srt']):
            self.cli(MAIN, 'silent.mp4', *flags, fail=True)
        self.cli(MAIN, 'tone.wav', fail=True)
        self.cli(BASH, 'missing.mp4', fail=True)
        self.cli(MAIN, 'dual.mp4', '--youtube', '--instagram', '--watermark', 'mix.csv',
                 '-o', 'failed', fail=True)
        self.assertFalse(list((self.root / 'failed').glob('*')))

    def test_no_clobber(self):
        folder = Path(tempfile.mkdtemp(dir=self.root))
        source = folder / 'base.mp4'
        shutil.copyfile(self.root / 'silent.mp4', source)
        target = folder / 'base_YT1080p.mp4'
        for create in (lambda: target.write_bytes(b'keep'), lambda: os.link(source, target),
                       lambda: target.symlink_to(source)):
            try:
                create()
            except OSError as exc:
                if getattr(exc, 'winerror', None) == 1314:
                    continue  # No Windows symlink privilege on this runner.
                raise
            before = target.read_bytes()
            self.cli(MAIN, source, '--youtube', fail=True)
            self.assertEqual(target.read_bytes(), before)
            target.unlink()
        self.cli(MAIN, source)
        self.assertEqual(source.read_bytes(), self.originals[self.root / 'silent.mp4'])
        self.assertEqual(self.check_media(folder / 'base_ENHANCED.mp4', 60, 0), (1608, 1080))

    @unittest.skipUnless(shutil.which('pwsh'), 'PowerShell unavailable')
    def test_powershell(self):
        self.export('VideoMagic.ps1', 'with spaces', ['-YouTube', '-NoOpen', '-Preset',
                    'fast', '-TargetFPS', '15', '-EncoderPreference', 'x264'], [YT],
                    fps=15, output='-OutputDir')

    def test_each_clip_through_each_entry_point(self):
        for clip in ('landscape', 'portrait', 'silent', 'dual', 'variable', 'with spaces'):
            for script, flags, sizes in [
                (MAIN, ['--all', '--metrics'], ALL),
                (BASH, ['--all'], [YT, TT, IG]),
                (MAX, ['--no-gpu'], [YT]),
                (ULTRA, ['--quality', 'excellent'], [YT]),
            ]:
                with self.subTest(clip=clip, script=script):
                    self.export(script, clip, [*flags, '--preset', 'fast', '--fps', '15'],
                                sizes, fps=15)

    def test_main_profile_flags(self):
        for option in ('--max', '--ultra', '--quality excellent', '--interpolate --youtube'):
            with self.subTest(option=option):
                self.export(MAIN, 'variable', [*option.split(), '--fps', '30', '--encoder',
                            'x264', '--preset', 'fast'], [YT], fps=30)

    def test_late_failure(self):
        # One real encoder succeeds while another fails. Neither should publish.
        folder = Path(tempfile.mkdtemp(dir=self.root))
        module = runpy.run_path(str(ROOT / MAIN))
        real_popen = subprocess.Popen

        def fail_square(cmd, **kwargs):
            if cmd[0] == 'ffmpeg' and 'IG1080x1080' in cmd[-1]:
                raise subprocess.CalledProcessError(7, cmd)
            return real_popen(cmd, **kwargs)

        argv = [MAIN, str(self.root/'silent.mp4'), '--youtube', '--instagram',
                '--fps', '15', '-o', str(folder)]
        with patch.object(sys, 'argv', argv), patch.object(subprocess, 'Popen', fail_square):
            with self.assertRaises(subprocess.CalledProcessError):
                module['main'](module['parse_args']())
        self.assertEqual(list(folder.iterdir()), [])
