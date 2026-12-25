"""Single-instance OS lockfile to prevent split-brain dual bot execution per account."""

from __future__ import annotations

import os
from pathlib import Path
from typing import IO, Self


class SingleInstanceError(RuntimeError):
    """Raised when another worker process already holds the lock for this account."""


class AccountProcessLock:
    """Advisory/mandatory OS file lock isolating 1 Python worker per account_id."""

    def __init__(self, lock_dir: Path, account_key: str) -> None:
        self.lock_dir = lock_dir
        safe_key = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in account_key)
        self.lock_path = lock_dir / f"lock_{safe_key}.lock"
        self._fp: IO[str] | None = None

    def acquire(self) -> None:
        self.lock_dir.mkdir(parents=True, exist_ok=True)
        fp = open(self.lock_path, "a+", encoding="utf-8")  # noqa: SIM115
        try:
            if os.name == "nt":
                import msvcrt

                fp.seek(0)
                msvcrt.locking(fp.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            fp.seek(0)
            fp.truncate()
            fp.write(str(os.getpid()))
            fp.flush()
            self._fp = fp
        except OSError as exc:
            fp.close()
            raise SingleInstanceError(
                f"Another TradeFX bot instance is already running for lock {self.lock_path}"
            ) from exc

    def release(self) -> None:
        if self._fp is None:
            return
        try:
            if os.name == "nt":
                import msvcrt

                self._fp.seek(0)
                msvcrt.locking(self._fp.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._fp.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            self._fp.close()
            self._fp = None

    def __enter__(self) -> Self:
        self.acquire()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.release()
