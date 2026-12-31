"""Bound concurrent FFmpeg launches and reap every child before removing staging."""
import subprocess
import threading
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait


class Processes:
    def __init__(self):
        self.lock = threading.Lock()
        self.active = set()
        self.stopped = False

    def stop(self):
        with self.lock:
            self.stopped = True
            for child in self.active:
                if child.poll() is None:
                    child.kill()

    def run(self, cmd, callback, **kwargs):
        with self.lock:
            if self.stopped:
                raise ValueError('Export stopped')
            child = subprocess.Popen(cmd, **kwargs)
            self.active.add(child)
        try:
            with child:
                return callback(child)
        finally:
            with self.lock:
                self.active.discard(child)

    def check(self, cmd, cwd):
        def finish(proc):
            if proc.wait():
                raise subprocess.CalledProcessError(proc.returncode, cmd)
        self.run(cmd, finish, cwd=cwd)


def run_formats(commands, parallel, processes, encode):
    # Only submit more work once every completed future has succeeded. On
    # interrupt kill running processes *before* the executor joins its threads.
    queue = iter(commands)
    pending = set()
    with ThreadPoolExecutor(max_workers=parallel) as pool:
        try:
            while True:
                while len(pending) < parallel:
                    cmd = next(queue, None)
                    if cmd is None:
                        break
                    pending.add(pool.submit(encode, cmd))
                if not pending:
                    return
                done, pending = wait(pending, return_when=FIRST_COMPLETED)
                for future in done:
                    future.result()
        except BaseException:
            for future in pending:
                future.cancel()
            processes.stop()
            raise
