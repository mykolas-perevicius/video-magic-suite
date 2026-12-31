"""Run after installing Playwright browsers. No internet access required during tests."""
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlsplit
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

expect.set_options(timeout=15000)

from fixtures import generate, pauses, probe

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from studio import Studio


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(engine, folder, source):
    work = folder / 'uploads'
    work.mkdir()
    output = folder/'posts'
    with Studio(output, work) as server, engine.launch() as browser:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        page = browser.new_page(viewport={'width': 1440, 'height': 1000})
        errors, outside = [], []
        page.on('pageerror', lambda exc: errors.append(str(exc)))
        page.on('request', lambda req: outside.append(urlsplit(req.url).hostname)
                if urlsplit(req.url).scheme not in ('blob', 'data') and urlsplit(req.url).netloc != server.host else None)
        try:
            page.goto(server.url)
            expect(page.locator('.card')).to_have_count(5)
            expect(page.locator('#notice')).to_be_hidden()
            page.locator('#files').set_input_files(source/'with spaces.mp4')
            expect(page.locator('#frame')).to_have_attribute('src', re.compile('blob:'))
            page.locator('#all').click()
            page.locator('#instagram').check()
            page.locator('#fps').select_option('15')
            page.locator('#preset').select_option('fast')
            page.locator('#focus').select_option('100')
            page.locator('#start').fill('0.05')
            page.locator('#end').fill('0.35')
            page.locator('#captions').set_input_files(source/'caption.srt')
            page.locator('#mode').select_option('track')
            page.locator('#export').click()
            expect(page.locator('#status')).to_contain_text('Saved in', timeout=90000)
            expect(page.locator('#reports article')).to_have_count(1)
            path, = output.rglob('*.mp4')
            assert digest(path) == digest(source/'cli'/'with spaces_IG1080x1080.mp4')
            page.locator('#back').click()
            page.locator('#clear').click()
            bounds = page.locator('#overlay').bounding_box()
            y = bounds['y']+bounds['height']/2
            page.mouse.move(bounds['x']+bounds['width']/2, y)
            page.mouse.down()
            page.mouse.move(bounds['x']+bounds['width']*.35, y, steps=5)
            page.mouse.up()
            assert 15 < float(page.locator('#position').input_value()) < 50
            page.locator('#point').click()
            page.locator('#seek').press('ArrowRight')
            page.locator('#position').press('ArrowRight')
            expect(page.locator('#points button')).to_have_count(2)
            page.locator('#start').fill('0.39')
            page.locator('#export').click()
            expect(page.locator('#notice')).to_contain_text('Trim')
            page.locator('#start').fill('0')
            page.locator('#all').click()
            page.locator('#fps').select_option('60')
            page.locator('#export').click()
            expect(page.locator('#busy')).to_be_visible()
            page.locator('#cancel').click()
            expect(page.locator('#status')).to_contain_text('cancelled', timeout=30000)
            assert list(output.rglob('*.mp4')) == [path]
            page.locator('#focus').select_option('auto')
            expect(page.locator('#points')).to_contain_text(re.compile('motion', re.I))
            inbox = folder/'inbox'
            inbox.mkdir()
            for name in ['one.mp4', 'two.mp4']:
                (inbox/name).write_bytes((source/'silent.mp4').read_bytes())
            page.locator('#directory').set_input_files(inbox)
            expect(page.locator('#queue option')).to_have_count(3)
            expect(page.locator('#export')).to_contain_text('3 clips')
            page.locator('#preset').select_option('saved:limit')
            size = page.locator('#size').input_value()
            page.locator('#start').fill('0.06')
            page.locator('#end').fill('0.32')
            page.locator('#point').click()
            page.locator('#queue').select_option(index=1)
            page.locator('#start').fill('0.1')
            page.locator('#queue').select_option(index=0)
            restored = (page.locator('#start').input_value(), page.locator('#end').input_value(),
                        page.locator('#points button').count())
            print(engine.name, 'saved MB', repr(size), 'restored trim/points', restored, flush=True)
            assert size == '25', size
            assert restored == ('0.06', '0.32', 1), restored
            # A fresh queue, two suggested gaps, one accepted. Preview creates no post.
            page.reload()
            page.locator('#files').set_input_files(source/'pauses.mp4')
            expect(page.locator('#export')).to_be_enabled()
            page.locator('#all').click()
            page.locator('#instagram').check()
            page.locator('#preset').select_option('fast')
            page.locator('#captions').set_input_files(source/'pauses.vtt')
            page.locator('#mode').select_option('track')
            page.locator('#scan').click()
            expect(page.get_by_role('button', name='Accept cut')).to_have_count(2)
            page.get_by_role('button', name='Preview join').first.click()
            expect(page.locator('#listen')).to_have_attribute('src', re.compile('blob:'))
            expect(page.locator('#cutNote')).to_contain_text('0.00 s accepted')
            assert list(output.rglob('*.mp4')) == [path]
            page.get_by_role('button', name='Accept cut').first.click()
            page.get_by_role('button', name='Undo cut').click()
            page.get_by_role('button', name='Accept cut').first.click()
            page.locator('#export').click()
            expect(page.locator('#status')).to_contain_text('Saved in', timeout=90000)
            shortened, = set(output.rglob('*.mp4')) - {path}
            assert abs(float(probe(shortened)['format']['duration'])-4.7) < .06
            assert not errors and not outside, (errors, outside)
            print(engine.name, 'PASS: offline, captions, trim, SHA-256, drag, keyframes, error, cancel, auto focus, folder and Tighten', flush=True)
        except Exception:
            print('Browser errors', errors, 'notice', page.locator('#notice').text_content(),
                  'status', page.locator('#status').text_content(), flush=True)
            raise
        finally:
            server.shutdown()


def screenshots(engine, folder):
    target = Path(os.environ.get('STUDIO_SCREENSHOTS', '.'))
    with Studio(folder/'exports', folder) as server, engine.launch() as browser:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            page = browser.new_page(viewport={'width': 1440, 'height': 990})
            page.goto(server.url)
            page.locator('#files').set_input_files(os.environ['STUDIO_SAMPLE'])
            expect(page.locator('#export')).to_be_enabled()
            page.locator('#point').click()
            page.locator('#seek').press('Home')
            page.locator('#position').press('ArrowLeft')
            page.locator('#seek').press('End')
            page.locator('#position').press('ArrowRight')
            page.wait_for_timeout(600)
            page.locator('#name').click()
            page.screenshot(path=target/'studio.png', full_page=True)
            page.locator('#export').click()
            expect(page.locator('#status')).to_contain_text('Saved in', timeout=180000)
            page.locator('#result').scroll_into_view_if_needed()
            page.locator('#result').screenshot(path=target/'post-check.png')
        finally:
            server.shutdown()


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        source = Path(tmp)
        if os.getenv('STUDIO_SAMPLE'):
            screenshots(pw.chromium, source)
        else:
            generate(source)
            pauses(source)
            subprocess.run([sys.executable, ROOT/'video-magic.py', source/'with spaces.mp4',
                            '--preset', 'fast', '--fps', '15', '--crop', '0', '--focus', 'right',
                            '--trim', '.05', '.35', '--instagram', '--captions', source/'caption.srt',
                            '--caption-mode', 'track', '-o', source/'cli'], check=True)
            for name in sys.argv[1:] or ('chromium', 'webkit', 'firefox'):
                folder = source / name
                folder.mkdir()
                with patch.object(Path, 'home', return_value=folder):
                    (folder/'.videomagic').mkdir()
                    (folder/'.videomagic'/'limit.json').write_text('{"max_size":"25000000B"}')
                    check(getattr(pw, name), folder, source)
