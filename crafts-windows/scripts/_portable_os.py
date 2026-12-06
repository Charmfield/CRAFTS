"""Windows edition: fcntl-style locks, file replacement and stdin waiting that also work on Windows.

On macOS and Linux the locks go straight to fcntl.flock and os.replace.
Windows has no fcntl. There a lock is one byte far past the end of the lock file,
taken with msvcrt.locking, and Windows has no shared lock, so LOCK_SH waits like
LOCK_EX. Windows also refuses to replace a file that another process has open for a
moment, so replace() retries briefly on PermissionError. Windows select() accepts
sockets only, so StdinSelector waits for stdin lines through a reader thread.
"""
import os
import queue
import threading
import time

LOCK_SH, LOCK_EX, LOCK_NB, LOCK_UN = 1, 2, 4, 8
_OFFSET = 1 << 30          # past any real content of a lock file
_POLL_SECONDS = 0.05
_REPLACE_ATTEMPTS = 100    # about five seconds


def _fd(target):
    return target if isinstance(target, int) else target.fileno()


def _windows_flock(fd, operation, msvcrt):
    position = os.lseek(fd, 0, os.SEEK_CUR)
    try:
        os.lseek(fd, _OFFSET, os.SEEK_SET)
        if operation & LOCK_UN:
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            return
        while True:
            try:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                return
            except OSError:
                if operation & LOCK_NB:
                    raise BlockingIOError("lock is held by another process") from None
                time.sleep(_POLL_SECONDS)
                os.lseek(fd, _OFFSET, os.SEEK_SET)
    finally:
        os.lseek(fd, position, os.SEEK_SET)


def flock(target, operation):
    if os.name != "nt":
        import fcntl
        posix = {LOCK_SH: fcntl.LOCK_SH, LOCK_EX: fcntl.LOCK_EX, LOCK_UN: fcntl.LOCK_UN}
        return fcntl.flock(_fd(target), posix[operation & ~LOCK_NB] | (fcntl.LOCK_NB if operation & LOCK_NB else 0))
    import msvcrt
    return _windows_flock(_fd(target), operation, msvcrt)


def open_directory_lock(directory):
    """A descriptor to lock a directory: the directory itself, or on Windows a lock file inside it."""
    if os.name != "nt":
        return os.open(directory, os.O_RDONLY)
    return os.open(os.path.join(directory, ".su3-database.lock"), os.O_RDWR | os.O_CREAT, 0o666)


def replace(source, destination):
    if os.name != "nt":
        return os.replace(source, destination)
    for attempt in range(_REPLACE_ATTEMPTS):
        try:
            return os.replace(source, destination)
        except PermissionError:
            if attempt == _REPLACE_ATTEMPTS - 1:
                raise
            time.sleep(_POLL_SECONDS)


class StdinSelector:
    """The selectors calls the worker programs use on stdin, through a reader thread.

    select(timeout) reports a waiting line (or end of input) without consuming it;
    readline() returns it, '' at end of input, as sys.stdin.readline() does.
    """

    def __init__(self):
        self._lines = queue.Queue()
        self._held = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def register(self, stream, _events=None):
        def pump():
            while True:
                line = stream.readline()
                self._lines.put(line)
                if not line:
                    return
        threading.Thread(target=pump, name="stdin-lines", daemon=True).start()

    def select(self, timeout=None):
        if self._held is None:
            try:
                self._held = self._lines.get(timeout=timeout)
            except queue.Empty:
                return []
        return [(None, 1)]

    def readline(self):
        line = self._held if self._held is not None else self._lines.get()
        self._held = None
        return line
