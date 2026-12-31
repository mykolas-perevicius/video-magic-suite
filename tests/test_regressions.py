import contextlib
import io
import os
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import captions
from fixtures import generate, probe
from studio import Studio, engine


class Regressions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        generate(cls.root)

    def setUp(self):
        self.out = Path(tempfile.mkdtemp(dir=self.root))

    def args(self, *flags, name='silent.mp4'):
        return engine['parse_args']([str(self.root/name), '-o', str(self.out), *flags])

    def test_vtt_space_in_cue(self):
        source, target = self.out/'caption.vtt', self.out/'caption.srt'
        source.write_text('WEBVTT\n\n00:00.000 --> 00:01.000\nFirst\n \nlast\n\n'
                          '00:01.000 --> 00:02.000\nNext\n')
        captions.normalize(source, target, 2)
        self.assertIn('First last', target.read_text())
        self.assertIn('Next', target.read_text())

    def test_unknown_second_audio(self):
        data = (self.root/'dual.mp4').read_bytes()
        # Keep the audio handler but replace the second sample entry with
        # an unknown FourCC. The first AAC track remains playable.
        for tag, new in ((b'mp4a', b'zzzz'), (b'esds', b'free')):
            offset = data.rindex(tag)
            data = data[:offset]+new+data[offset+4:]
        source = self.root/'unsupported.mp4'
        source.write_bytes(data)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            engine['export'](self.args('--instagram', '--fps', '10', name=source.name))
        self.assertIn('Skipping audio track 2', err.getvalue())
        output, = self.out.glob('*.mp4')
        self.assertEqual([s['codec_name'] for s in probe(output)['streams']], ['h264', 'aac'])

    def test_queue_stops_on_error_or_interrupt(self):
        for error in (ValueError('encode failed'), KeyboardInterrupt()):
            called = []

            def fail(*args):
                called.append(args)
                raise error

            with self.subTest(error=type(error)), patch.dict(engine['export'].__globals__, encode=fail):
                with self.assertRaises(type(error)):
                    engine['export'](self.args('--all-formats', '--parallel', '1'))
                self.assertEqual(len(called), 1)
                self.assertFalse(list(self.out.iterdir()))

    def test_preset_retry(self):
        flags = ['--settings-dir', str(self.out), '--save-preset', 'repeat', '--preview', '--instagram']
        with self.assertRaises(ValueError):
            engine['main'](self.args(*flags, name='typo.mp4'))
        self.assertFalse((self.out/'repeat.json').exists())
        engine['main'](self.args(*flags))
        self.assertTrue((self.out/'repeat.json').exists())

    def test_probe_before_encode(self):
        with patch.object(os, 'link', side_effect=OSError('unsupported')), \
                patch.dict(engine['export'].__globals__, encode=lambda *a: self.fail('started encoding')):
            with self.assertRaisesRegex(OSError, 'hard link'):
                engine['export'](self.args())
        self.assertFalse(list(self.out.iterdir()))

    def test_idle_socket_shutdown(self):
        server = Studio(self.out, self.root)
        running = threading.Thread(target=server.serve_forever, args=(.01,))
        running.start()
        with socket.create_connection(server.server_address, timeout=3) as client:
            client.sendall(b'GET / HTTP/1.1\r\n')
            # Wait until a request thread is actually waiting for headers.
            deadline = time.monotonic()+2
            while not server._threads and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertTrue(server._threads)
            server.shutdown()
            closing = threading.Thread(target=server.server_close)
            closing.start()
            closing.join(3)
            self.assertFalse(closing.is_alive())
        running.join()
