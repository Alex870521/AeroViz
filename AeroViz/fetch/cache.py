"""A small on-disk cache for data responses, so re-running a script does not fetch the same data again.

Each entry is one response body, gzipped, in a file named by a hash of the request (site, endpoint and
parameters; never the API key). An entry is used for a week and then fetched again, so data
re-imported or re-checked on the website reaches the script within a week (at once after
``client.clear_cache()``). The client only caches requests that end more than a week ago:
recent data is still arriving.

Nothing here raises on a disk problem: a cache that cannot be read or written is a miss.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import logging
import os
import time
from pathlib import Path

log = logging.getLogger(__name__)

TTL = 7 * 24 * 3600     # seconds an entry is used: a week
_VERSION = 1        # bump when what is stored changes, so old entries are ignored


def default_dir() -> Path:
    """``AEROVIZ_CACHE_DIR``, else ``$XDG_CACHE_HOME/aeroviz/fetch``, else ``~/.cache/aeroviz/fetch``."""
    explicit = os.environ.get('AEROVIZ_CACHE_DIR', '').strip()
    if explicit:
        return Path(explicit).expanduser()
    base = os.environ.get('XDG_CACHE_HOME', '').strip() or Path.home() / '.cache'
    return Path(base) / 'aeroviz' / 'fetch'


class DiskCache:
    def __init__(self, root: str | os.PathLike, ttl: float = TTL) -> None:
        self.root = Path(root).expanduser()
        self.ttl = ttl
        self._pruned = False

    def __repr__(self) -> str:
        return f'DiskCache({str(self.root)!r})'

    @staticmethod
    def key(base_url: str, endpoint: str, params: dict) -> str:
        text = json.dumps([_VERSION, base_url, endpoint, sorted(params.items())], ensure_ascii=False)
        return hashlib.sha256(text.encode()).hexdigest()

    def _path(self, key: str) -> Path:
        return self.root / f'{key}.gz'

    def read(self, key: str) -> str | None:
        path = self._path(key)
        try:
            if time.time() - path.stat().st_mtime > self.ttl:
                path.unlink(missing_ok=True)
                return None
            with gzip.open(path, 'rt', encoding='utf-8') as f:
                return f.read()
        except FileNotFoundError:
            return None
        except (OSError, EOFError, UnicodeDecodeError) as e:     # corrupt or unreadable: fetch again
            log.debug('cache entry %s unreadable: %s', path.name, e)
            path.unlink(missing_ok=True)
            return None

    def write(self, key: str, text: str) -> None:
        path = self._path(key)
        tmp = path.with_name(f'{path.name}.{os.getpid()}.tmp')
        try:
            self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
            if not self._pruned:
                self._pruned = True
                self.prune()
            with gzip.open(tmp, 'wt', encoding='utf-8') as f:
                f.write(text)
            os.replace(tmp, path)      # readers never see half a file
        except OSError as e:
            log.debug('cannot write cache entry %s: %s', path.name, e)
            tmp.unlink(missing_ok=True)

    def prune(self) -> int:
        """Delete expired entries and stray temporary files; return how many."""
        return self._delete(lambda age: age > self.ttl)

    def clear(self) -> int:
        """Delete every entry; return how many."""
        return self._delete(lambda age: True)

    def _delete(self, expired) -> int:
        if not self.root.is_dir():
            return 0
        now, removed = time.time(), 0
        for path in [*self.root.glob('*.gz'), *self.root.glob('*.gz.*.tmp')]:
            try:
                if path.name.endswith('.tmp') or expired(now - path.stat().st_mtime):
                    path.unlink()
                    removed += 1
            except OSError:
                pass
        return removed
