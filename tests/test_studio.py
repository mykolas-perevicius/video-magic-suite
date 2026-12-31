import http.client
import json
import struct
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import quote

from fixtures import generate, focus_clips, probe
from posting import RULES, inspect_post, limits
from studio import Studio, engine
from test_exports import CliTests, MAIN


class Boundaries(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.server = Studio(self.root / 'out', self.root)
        self.addCleanup(self.server.server_close)
        thread = threading.Thread(target=self.server.serve_forever, args=(.02,), daemon=True)
        thread.start()
        self.addCleanup(self.server.shutdown)

    def request(self, path, method='POST', body=b'{}', **headers):
        host = self.server.host
        conn = http.client.HTTPConnection(host, timeout=15)
        defaults = {'Origin': 'http://'+host, 'Authorization': 'Bearer '+self.server.key}
        conn.request(method, path, body, {**defaults, **headers})
        response = conn.getresponse()
        data = response.read()
        conn.close()
        self.assertNotIn(self.server.key.encode(), data)
        self.assertIsNone(response.getheader('Access-Control-Allow-Origin'))
        return response.status, data

    def test_only_our_page(self):
        self.assertEqual(self.server.server_address[0], '127.0.0.1')
        self.assertEqual(self.request('/config')[0], 200)
        for headers in [{'Origin': 'https://unrelated.invalid'}, {'Origin': 'null'},
                        {'Origin': ''}, {'Host': 'unrelated.invalid'}, {'Authorization': ''},
                        {'Authorization': 'Bearer incorrect'}, {'Sec-Fetch-Site': 'cross-site'}]:
            self.assertEqual(self.request('/config', **headers)[0], 403)
        self.assertEqual(self.request('/clip', 'OPTIONS')[0], 501)
        self.assertEqual(self.request('/', 'GET')[0], 200)
        for url in ('/../studio.py', '/%2e%2e/platforms.json', '/app.js?x=foo', '/status'):
            self.assertEqual(self.request(url, 'GET')[0], 404)

    def test_paths_never_resolve_from_requests(self):
        for name in ['../out.mp4', '/out.mp4', r'C:\out.mp4', r'..\out.mp4',
                     'movie\n.mp4', 'movie.mp4:alternate', 'bad\0.mp4', 'file.m3u8']:
            self.assertEqual(self.request('/clip', **{'X-Filename': quote(name)})[0], 400)
        for route in ['/frame', '/export']:
            self.assertEqual(self.request(route, body=b'{"id":"../../outside.mp4"}')[0], 400)
        self.assertEqual(self.request('/clip', body=b'#EXTM3U\nhttp://invalid.example/',
                                      **{'X-Filename': 'playlist.mp4'})[0], 400)
        self.assertFalse(list(self.root.iterdir()))

    def test_names_are_only_labels(self):
        name = """- odd "quotes" <img onerror=bad> %26 ' ; [x] 🎞.mp4"""
        generate(self.root)
        video = (self.root/'silent.mp4').read_bytes()
        code, data = self.request('/clip', body=video, **{'X-Filename': quote(name)})
        self.assertEqual(code, 200)
        item = json.loads(data)
        self.assertEqual(item['name'], name)
        path = self.server.clips[item['id']]['path']
        self.assertEqual(path.name, 'clip.mp4')
        self.assertEqual(path.read_bytes(), video)
        data = dict(id=item['id'], sites=['youtube'], fps=15, preset='fast', crop=0,
                    focus=50, caption='../outside.srt')
        self.assertEqual(self.request('/export', body=json.dumps(data).encode())[0], 400)
        self.assertFalse((self.root/'out').exists())


class Delivery(CliTests):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        generate(cls.root)
        focus_clips(cls.root)
        (cls.root/'words.vtt').write_text('WEBVTT\n\n00:00.000 --> 00:00.390\nWelcome home\n')
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                        'color=black:s=320x180:d=1:r=15', '-c:v', 'libx264',
                        cls.root/'black.mp4'], check=True)

    def test_tracks(self):
        for source in ['words.vtt', 'caption.srt']:
            self.cli(MAIN, 'dual.mp4', '--captions', source, '--caption-mode', 'track',
                     '--tiktok', '--fps', '15', '--preset', 'fast', '-o', source+'.out')
            path, = (self.root/(source+'.out')).glob('*.mp4')
            self.assertEqual([s['codec_name'] for s in probe(path)['streams']],
                             ['h264', 'aac', 'aac', 'mov_text'])
            data = path.read_bytes()
            start = data.index(b'tx3g') + 22
            top, left, bottom, right = struct.unpack('>4H', data[start:start+8])
            self.assertGreaterEqual(left, 172)
            self.assertLessEqual(bottom, 1460)
            self.assertLess(top, bottom)
            self.assertLess(left, right)
            text = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', path, '-map',
                                            '0:s:0', '-f', 'srt', '-'])
            self.assertIn(b'Welcome home' if source.endswith('vtt') else b'Hello', text)

    def test_burn_safe_areas(self):
        self.cli(MAIN, 'black.mp4', '--captions', 'words.vtt', '--all-formats',
                 '--fps', '5', '--preset', 'fast', '--parallel', '1', '-o', 'burned')
        for site, (suffix, w, h) in engine['FORMATS'].items():
            path = self.root/'burned'/f'black_{suffix}.mp4'
            frame = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', path,
                                             '-frames:v', '1', '-pix_fmt', 'gray', '-f', 'rawvideo', '-'])
            bright = [divmod(i, w) for i, pixel in enumerate(frame) if pixel > 80]
            self.assertTrue(bright, site)
            x, y = RULES[site]['safe_percent']
            self.assertTrue(all(w*x/100-3 <= col <= w*(1-x/100)+3
                                and h*.1 <= row <= h*(1-y/100)+3 for row, col in bright), site)
        self.cli(MAIN, 'silent.mp4', '--captions', 'mix.csv', fail=True)

    def test_focus_at(self):
        self.cli(MAIN, 'still.mp4', '--crop', '0', '--focus-at', '0', 'left',
                 '--focus-at', '.4', 'right', '--tiktok', '--fps', '10', '--preset', 'fast')
        out = self.root / 'still_TT1080x1920.mp4'
        pixels = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', out, '-vf',
                                          'scale=8:8', '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-'])
        for index, channel in [(0, 0), (2, 1), (4, 2)]:
            offset = (index*64+4)*3
            rgb = pixels[offset:offset+3]
            self.assertEqual(rgb.index(max(rgb)), channel)
        self.cli(MAIN, 'still.mp4', '--focus-at', '.3', '5', '--focus-at', '.1', '6', fail=True)

    def test_checks(self):
        self.assertIn('Too large', ' '.join(limits('youtube', 44000, 300000000000, {})))
        self.assertIn('Too long', ' '.join(limits('youtube', 44000, 0, {})))
        for name, volume, expected in [('low', '0.005', 'quiet'), ('high', '5', 'loud')]:
            path = self.root/(name+'.mp4')
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                            'color=white:s=320x120:d=1:r=15,pad=320:180:0:30',
                            '-f', 'lavfi', '-i', 'sine=f=500:d=1', '-af', 'volume='+volume,
                            '-c:v', 'libx264', '-c:a', 'aac', path], check=True)
            report = inspect_post(path, 'reels', engine['media'](path))
            warnings = ' '.join(report['messages'])
            for term in ['black bars', expected, 'Too short', 'Frame rate']:
                self.assertIn(term, warnings)
        result = self.cli(MAIN, 'silent.mp4', '--check', '--tiktok', '--fps', '10', '--preset', 'fast')
        self.assertIn('No audio', result)
        self.assertIn('could not be confirmed', result)
