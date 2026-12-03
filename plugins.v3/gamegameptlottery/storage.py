"""Durable per-instance quota, prize totals and outstanding draw intent."""

from __future__ import annotations

import json
import os
import re
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

from .site import SiteError, amount, prize_name


class StorageError(Exception):
    """The stored state could not be read or committed."""


def empty_day() -> dict:
    return {"attempted": 0, "prizes": {}, "verified": 0, "spent": "0"}


def load(path: Path) -> dict:
    """Keep invalid data visible and stop rather than recreating the draw quota."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if (not isinstance(data, dict) or data.get("version") != 1
                or not isinstance(data.get("days"), dict)
                or not all(key in data for key in ("pending", "snapshot", "last"))):
            raise ValueError
        for key, day in data["days"].items():
            if not re.fullmatch(r"[1-9][0-9]{0,15}:[0-9]{4}-[0-9]{2}-[0-9]{2}", key):
                raise ValueError
            prizes = day["prizes"]
            for label, count in prizes.items():
                if prize_name(label) != label or type(count) is not int or count < 1:
                    raise ValueError
            attempted, verified = day["attempted"], day["verified"]
            if (type(attempted) is not int or type(verified) is not int
                    or not 0 <= verified <= sum(prizes.values()) <= attempted):
                raise ValueError
            amount(day["spent"])
        pending = data["pending"]
        if pending is not None:
            day = data["days"][pending["key"]]
            if day["attempted"] <= sum(day["prizes"].values()) or not isinstance(pending["time"], str):
                raise ValueError
        if any(data[key] is not None and not isinstance(data[key], dict) for key in ("snapshot", "last")):
            raise ValueError
    except FileNotFoundError:
        return {"version": 1, "pending": None, "days": {}, "snapshot": None, "last": None}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, SiteError) as exc:
        raise StorageError("抽奖记录无法读取，请检查插件数据目录。") from exc
    return data


def write(path: Path, data: dict) -> None:
    """Sync the intent before the POST and atomically replace prior state."""
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(data, stream, ensure_ascii=False, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
        temporary = None
        if os.name != "nt":
            directory = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
    except (OSError, ValueError, TypeError) as exc:
        raise StorageError("保存插件数据失败，请检查数据目录权限和磁盘空间。") from exc
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


@contextmanager
def exclusive(path: Path):
    """Serialize jobs that share the same MP instance, even across hot reloads."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        try:
            if os.name == "nt":
                import msvcrt

                if stream.tell() == 0:
                    stream.write(b"0")
                    stream.flush()
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        # Closing the handle releases the lock, including on exception.
        yield True
