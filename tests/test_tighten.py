import array
import subprocess
import tempfile
from pathlib import Path

from fixtures import pauses, probe
from test_exports import CliTests, MAIN


class Tighten(CliTests):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = pauses(self.root)
        self.original = self.source.read_bytes()

    def tearDown(self):
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_proposals_only_and_other_audio(self):
        before = set(self.root.iterdir())
        summary = self.cli(MAIN, self.source, '--tighten', '--fps', '20')
        self.assertIn('--cut 1.150 2.450', summary)
        self.assertIn('--cut 3.750 5.050', summary)
        self.assertEqual(set(self.root.iterdir()), before)
        both = self.root/'both.mp4'
        subprocess.run([
            'ffmpeg', '-v', 'error', '-i', self.source, '-f', 'lavfi', '-i',
            "aevalsrc='if(lt(t,3),0.4*sin(880*t),0)':s=48000:d=6", '-map', '0',
            '-map', '1:a', '-c', 'copy', '-c:a:1', 'aac', both], check=True)
        summary = self.cli(MAIN, both, '--tighten', '--fps', '20')
        self.assertEqual(summary.count('--cut '), 1)
        self.assertIn('--cut 3.750 5.050', summary)

    def test_accept_and_retime(self):
        self.cli(MAIN, self.source, '--cut', '1.15', '2.45', '--cut', '3.75', '5.05',
                 '--captions', 'pauses.vtt', '--caption-mode', 'track', '--fps', '20',
                 '--instagram', '--preset', 'fast', '--max-size', '400KB')
        path = self.root/'pauses_IG1080x1080.mp4'
        video, audio, track = probe(path)['streams']
        for stream in (video, audio):
            self.assertAlmostEqual(float(stream['duration']), 3.4, delta=.023)
        self.assertEqual(track['codec_name'], 'mov_text')
        decode = ['ffmpeg', '-v', 'error', '-i', path]
        text = subprocess.check_output(decode + ['-map', '0:s', '-f', 'srt', '-']).decode()
        self.assertIn('00:00:00,500 --> 00:00:01,150', text)
        self.assertNotIn('Inside gap', text)
        self.assertIn('00:00:01,400 --> 00:00:02,200', text)
        self.assertIn('00:00:02,600 --> 00:00:03,300', text)
        grey = subprocess.check_output(decode + ['-vf', 'scale=2:2', '-pix_fmt', 'gray',
                                                  '-f', 'rawvideo', '-'])[::4]
        pcm = array.array('h', subprocess.check_output(decode + ['-f', 's16le', '-']))
        flash = next(i for i, v in enumerate(grey) if v > 200)/20
        sound = next(i for i, v in enumerate(pcm) if i > 2.5*48000 and abs(v) > 500)/48000
        self.assertAlmostEqual(flash, 2.6, delta=.05)
        self.assertAlmostEqual(sound, 2.6, delta=.025)

    def test_reject_unsafe_ranges(self):
        for flags in [('--cut', '0', '6'), ('--cut', '3', '7'), ('--cut', '2', '1'),
                      ('--cut', '1', '3', '--cut', '2', '4'), ('--cut', '1', '2', '--tighten')]:
            self.cli(MAIN, self.source, *flags, fail=True)
