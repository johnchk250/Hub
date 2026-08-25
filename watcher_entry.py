import time

from hubcore.watcher import run_loop

if __name__ == "__main__":
    # A normal stop exits immediately. Unexpected crashes receive a bounded
    # restart with backoff; a duplicate launch never becomes a standby watcher.
    rc = 1
    for attempt in range(5):
        rc = run_loop()
        if rc != 1:
            break
        time.sleep(min(30, 2 ** attempt))
    raise SystemExit(rc)
