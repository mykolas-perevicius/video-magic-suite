#!/usr/bin/env python3
"""Run the local editor with python3 studio.py."""
import argparse
import json
import math
import re
import runpy
import secrets
import shutil
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

import tighten
from encoders import Processes
from posting import RULES
from settings import byte_limit

ROOT = Path(__file__).resolve().parent
engine = runpy.run_path(str(ROOT / 'video-magic.py'))
FORMATS = engine['FORMATS']
VIDEO = {'.mp4', '.m4v', '.mov', '.webm', '.mkv', '.avi'}
ASSETS = {'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript'),
          '/style.css': ('style.css', 'text/css')}


def valid_name(name, extensions):
    # User names are labels only. Every disk path is generated locally.
    if (len(name.encode()) > 240 or re.search(r'[\x00-\x1f\x7f/\\:\u202a-\u202e\u2066-\u2069]', name)
            or name.startswith('.') or Path(name).suffix.lower() not in extensions):
        raise ValueError('Unsupported file name or format. Select a local video or SRT/VTT caption file.')
    return name


def number(value, low, high):
    if type(value) not in (float, int) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f'Enter a number between {low} and {high}.')
    return value


def options(payload, clip, captions, saved=None):
    sites = payload['sites']
    if not isinstance(sites, list) or not sites or any(site not in FORMATS for site in sites):
        raise ValueError('Choose at least one supported format.')
    if payload['preset'] not in engine['PRESETS']:
        raise ValueError('Unknown preset.')
    fps = number(payload['fps'], 1, 120)
    crop = number(payload['crop'], 0, 49)
    flags = ['--preset', payload['preset'], '--fps', str(fps), '--crop', str(crop),
             *['--' + site for site in sites]]
    if saved:
        for switch in ('max', 'ultra', 'metrics', 'interpolate'):
            if saved.get(switch) is True:
                flags.append('--' + switch)
        for field in ('quality', 'encoder', 'parallel'):
            if field in saved:
                flags.append(f'--{field}={saved[field]}')
    focus = payload['focus']
    flags += ['--focus', 'auto' if focus == 'auto' else str(number(focus, 0, 100))]
    if payload.get('trim'):
        start, end = payload['trim']
        flags += ['--trim', str(number(start, 0, clip['duration'])), str(number(end, 0, clip['duration']))]
    points = payload.get('points', [])
    if len(points) > 500:
        raise ValueError('Use at most 500 focus points.')
    for t, x in points:
        flags += ['--focus-at', str(number(t, 0, clip['duration'])), str(number(x, 0, 100))]
    for a, b in payload.get('cuts', []):
        flags += ['--cut', str(number(a, 0, clip['duration'])), str(number(b, 0, clip['duration']))]
    if payload.get('size'):
        flags += ['--max-size', str(number(payload['size'], .01, 100000)) + 'MB']
    if payload.get('caption'):
        mode = payload['mode']
        if mode not in ('burn', 'track'):
            raise ValueError('Unknown caption mode.')
        flags += ['--captions', str(captions[payload['caption']]), '--caption-mode', mode]
    if payload.get('check'):
        flags.append('--check')
    try:
        args = engine['parse_args']([str(clip['path']), *flags])
    except SystemExit as exc:
        raise ValueError('Check your trim, format and focus times.') from exc
    args.local_only = True
    return args


class Job:
    """Read encoded timestamps from FFmpeg. Cancel all active target processes."""
    def __init__(self, args):
        self.args = args
        self.cancelled = threading.Event()
        self.lock = threading.Lock()
        self.processes = Processes()
        self.times = {}
        self.total = len(list(engine['targets'](args)))
        self.state = dict(status='running', percent=0, reports=[], warnings=[], message='Preparing clip')

    def cancel(self):
        with self.lock:
            if self.state['status'] != 'running':
                return
            self.cancelled.set()
            self.processes.stop()

    def warn(self, message):
        self.state['warnings'].append(message)

    def encode(self, cmd, stage, duration, name):
        step = int(cmd[cmd.index('-pass')+1]) if '-pass' in cmd else 1
        count = 2 if '-pass' in cmd else 1

        def read(proc):
            for line in proc.stdout:
                if line.startswith(b'out_time_us='):
                    value = line.strip().split(b'=')[1]
                    if value.isdigit():
                        part = min(1, int(value)/(duration*1e6))
                        with self.lock:
                            self.times[name] = (step-1+part)/count
                            self.state.update(percent=int(95*sum(self.times.values())/self.total),
                                              message=f'Encoding {self.total} format(s) · pass {step}/{count}')
            if proc.wait():
                errors.seek(0)
                reason = errors.read(500).decode(errors='replace').strip()
                raise ValueError(reason or 'FFmpeg failed. Check the source file.')

        with tempfile.TemporaryFile() as errors:
            self.processes.run([cmd[0], '-progress', 'pipe:1', '-stats_period', '0.15', *cmd[1:]],
                         read, cwd=stage, stdout=subprocess.PIPE, stderr=errors)

    def analyze(self, cmd, **kwargs):
        self.state.update(message='Checking finished files')

        def read(proc):
            out, err = proc.communicate()
            if proc.returncode:
                raise ValueError('Could not check audio and framing.')
            return subprocess.CompletedProcess(cmd, 0, out, err)

        return self.processes.run(cmd, read, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def report(self, report):
        self.state['reports'].append(report)

    def publishing(self):
        with self.lock:
            if self.cancelled.is_set():
                raise ValueError('Cancelled')
            self.state.update(status='publishing', message='Saving files')

    def run(self):
        try:
            engine['export'](self.args, monitor=self)
            self.state.update(status='done', percent=100, message=f'Saved in {self.args.output_dir}')
        except Exception as exc:
            if self.cancelled.is_set():
                self.state.update(status='cancelled', message='Export cancelled')
            else:
                self.state.update(status='failed', message=str(exc))
        finally:
            try:
                self.args.output_dir.rmdir()  # Only remove an empty job folder.
            except OSError:
                pass


class Studio(ThreadingHTTPServer):
    daemon_threads = False

    def __init__(self, destination, work, port=0):
        super().__init__(('127.0.0.1', port), Handler)
        self.host = f'127.0.0.1:{self.server_port}'
        self.key = secrets.token_urlsafe(32)
        self.url = f'http://{self.host}/#{self.key}'
        self.work = work
        self.destination = destination.absolute()
        self.clips = {}
        self.captions = {}
        self.job = None
        self.guard = threading.Lock()

    def server_close(self):
        if getattr(self, 'job', None):
            self.job.cancel()
            self.worker.join()
        super().server_close()

    def start(self, data):
        with self.guard:
            if self.job and self.job.state['status'] in ('running', 'publishing'):
                raise ValueError('An export is already running.')
            clip = self.clips[data['id']]
            saved = self.presets()[data['saved']] if data.get('saved') else None
            args = options(data, clip, self.captions, saved)
            self.destination.mkdir(parents=True, exist_ok=True)
            label = re.sub(r'[^\w -]', '_', Path(clip['name']).stem)[:45]
            args.output_dir = Path(tempfile.mkdtemp(prefix='post-'+label+'-', dir=self.destination))
            self.job = Job(args)
            self.worker = threading.Thread(target=self.job.run, daemon=False)
            self.worker.start()

    def presets(self):
        presets = {}
        for path in (Path.home()/'.videomagic').glob('*.json'):
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 16000:
                continue
            try:
                value = json.loads(path.read_text(encoding='utf-8'))
                keys = ['crop', 'focus', 'preset', 'fps', 'max_size', 'all_formats', *FORMATS,
                        'max', 'ultra', 'metrics', 'interpolate', 'quality', 'encoder', 'parallel']
                if isinstance(value, dict):
                    if 'max_size' in value:
                        value['max_size'] = byte_limit(str(value['max_size']))
                    presets[path.stem] = {k: value[k] for k in keys if k in value}
            except (OSError, ValueError):
                continue
        return presets


class Handler(BaseHTTPRequestHandler):
    # StreamRequestHandler applies this before even the first request line.
    # Uploads get a longer timeout only after authentication.
    timeout = 2

    def log_message(self, *args):
        pass

    def reply(self, body, mime='application/json', status=200):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header('Content-Type', mime + ('; charset=utf-8' if mime.startswith('text/') else ''))
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        self.send_header('Content-Security-Policy',
                         "default-src 'none'; script-src 'self'; style-src 'self'; "
                         "connect-src 'self'; media-src blob:; img-src 'self' blob: data:; frame-ancestors 'none'; "
                         "base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def valid_host(self):
        return self.headers.get_all('Host') == [self.server.host]

    def do_GET(self):
        if not self.valid_host() or self.path not in ASSETS:
            return self.reply({}, status=404)
        name, mime = ASSETS[self.path]
        self.reply((ROOT/'studio'/name).read_bytes(), mime)

    def do_POST(self):
        server = self.server
        auth = self.headers.get('Authorization', '')
        if (not self.valid_host() or self.headers.get_all('Origin') != ['http://' + server.host]
                or not secrets.compare_digest(auth.encode(), ('Bearer ' + server.key).encode())
                or self.headers.get('Sec-Fetch-Site', 'same-origin') != 'same-origin'):
            return self.reply({'error': 'Open the complete address printed by the studio.'}, status=403)
        try:
            self.connection.settimeout(120)
            if self.headers.get('Transfer-Encoding') or len(self.headers.get_all('Content-Length', [])) != 1:
                raise ValueError('Expected a fixed-length upload.')
            length = int(self.headers['Content-Length'])
            if self.path in ('/clip', '/caption'):
                return self.reply(self.upload(length))
            number(length, 0, 65536)
            data = json.loads(self.rfile.read(length) or b'{}')
            if not isinstance(data, dict):
                raise ValueError('Invalid request')
            if self.path == '/config':
                return self.reply({'presets': server.presets(), 'destination': str(server.destination),
                                   'formats': {k: [RULES[k]['label'], w, h] for k, (_, w, h) in FORMATS.items()}})
            if self.path == '/frame':
                clip = server.clips[data['id']]
                seek = number(data['time'], 0, clip['duration'])
                return self.reply(frame(clip, seek), 'image/jpeg')
            if self.path in ('/tighten', '/join'):
                clip = server.clips[data['id']]
                args = options(data, clip, server.captions)
                tracks = engine['audio_tracks'](args, clip['audio'])
                if not tracks:
                    raise ValueError('Tighten needs a decodable audio track.')
                duration = args.trim[1]-args.trim[0] if args.trim else clip['duration']
                inputs = engine['inputs'](args)
                if self.path == '/tighten':
                    return self.reply(tighten.proposals(inputs, tracks, duration, args.fps))
                a, b = data['join']
                a, b = number(a, 0, duration), number(b, 0, duration)
                if a >= b:
                    raise ValueError('Invalid join.')
                return self.reply(tighten.preview(inputs, tracks[0], a, b, duration), 'audio/wav')
            if self.path == '/motion':
                clip = server.clips[data['id']]
                args = options(data, clip, server.captions)
                args.local_only = True
                with tempfile.TemporaryDirectory(dir=server.work) as temp:
                    motion = engine['track'](engine['inputs'](args), args.crop, Path(temp))
                return self.reply(motion)
            if self.path == '/export':
                server.start(data)
            elif self.path == '/cancel' and server.job:
                server.job.cancel()
            elif self.path == '/status' and server.job:
                return self.reply(server.job.state)
            else:
                return self.reply({}, status=404)
            self.reply({'ok': True})
        except (BrokenPipeError, ConnectionResetError):
            return  # The browser discarded an obsolete preview.
        except (KeyError, TypeError, OverflowError, RecursionError):
            self.reply({'error': 'Invalid file reference or settings.'}, status=400)
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            self.reply({'error': str(exc)}, status=400)

    def upload(self, length):
        video = self.path == '/clip'
        number(length, 1, 256000000000 if video else 4000000)
        name = valid_name(unquote(self.headers['X-Filename'] or ''), VIDEO if video else {'.srt', '.vtt'})
        token = secrets.token_hex(16)
        path = self.server.work / token
        path.mkdir()
        file = path / ('clip' + Path(name).suffix.lower())
        try:
            with file.open('xb') as output:
                while length:
                    block = self.rfile.read(min(length, 1024*1024))
                    if not block:
                        raise ValueError('Incomplete upload')
                    output.write(block)
                    length -= len(block)
            record = {'name': name, 'id': token}
            if video:
                try:
                    duration, stream, tracks = engine['media'](file, True)
                except (ValueError, subprocess.SubprocessError) as exc:
                    raise ValueError('Could not read this video. Try a playable MP4, MOV, MKV or WebM.') from exc
                record.update(duration=duration, width=stream['width'], height=stream['height'], audio=tracks)
                self.server.clips[token] = dict(record, path=file, stream=stream)
            else:
                self.server.captions[token] = file
            return record
        except Exception:
            shutil.rmtree(path)
            raise


def frame(clip, time):
    filters = []
    if clip['stream'].get('color_transfer') in ('smpte2084', 'arib-std-b67'):
        filters.extend(engine['HDR_FILTERS'])
    filters += ['scale=960:540:force_original_aspect_ratio=decrease:force_divisible_by=2', 'setsar=1']
    cmd = ['ffmpeg', '-v', 'error', '-nostdin', *engine['LOCAL_INPUT'], '-ss',
           str(min(time, max(0, clip['duration']-.1))), '-i', str(clip['path']),
           '-map', '0:V:0', '-vf', ','.join(filters), '-frames:v', '1', '-c:v', 'mjpeg',
           '-q:v', '2', '-f', 'image2pipe', '-']
    image = subprocess.check_output(cmd, timeout=30)
    if not image:
        raise ValueError('No frame at this time. Try an earlier moment.')
    return image


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('-o', '--output-dir', type=Path, default=Path('exports'))
    config = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='videomagic-') as work:
        with Studio(config.output_dir, Path(work)) as server:
            print(f'Open {server.url}', flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
