import errno
import os
from contextlib import contextmanager

from . import config


class ResourceBusy(RuntimeError):
    pass


def _lock_file(handle):
    handle.seek(0)
    if os.name == "nt":
        import msvcrt
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock_file(handle):
    try:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass


@contextmanager
def resource_lock(name):
    """Hold an OS-backed exclusive lock for a named Hub resource."""
    lock_dir = config.DATA_DIR / "locks"
    lock_dir.mkdir(parents=True, exist_ok=True)
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in name)
    path = lock_dir / f"{safe}.lock"
    handle = None
    try:
        handle = open(path, "a+b")
        if path.stat().st_size == 0:
            handle.write(b"\0")
            handle.flush()
        _lock_file(handle)
    except OSError as exc:
        if handle is not None:
            handle.close()
        # Windows can reject the file open/initial flush itself while another
        # process owns the byte-range lock. Treat the sharing violations and
        # the normal non-blocking lock errors uniformly as resource contention.
        if exc.errno in (errno.EACCES, errno.EAGAIN) or getattr(exc, "winerror", None) in (32, 33):
            raise ResourceBusy(f"Hub resource is already busy: {name}") from exc
        raise
    try:
        # The byte-range lock is the authority. Rewriting metadata in the same
        # file requires a truncate, which Windows can reject while other
        # processes have opened the file to make non-blocking status probes.
        yield
    finally:
        _unlock_file(handle)
        handle.close()


def resource_is_locked(name):
    try:
        with resource_lock(name):
            return False
    except ResourceBusy:
        return True
