"""Bound Gunicorn's Python parser for HTTP chunk metadata lines."""

from __future__ import annotations

import gunicorn
from gunicorn.http.body import ChunkedReader
from gunicorn.http.errors import InvalidChunkSize

SUPPORTED_GUNICORN_VERSION = "27.0.1"
MAX_CHUNK_METADATA_SIZE = 8192


_gunicorn_parse_chunk_size = ChunkedReader.parse_chunk_size


class _ChunkLinePrefetcher:
    """Read one bounded chunk-size line before delegating parsing to Gunicorn."""

    def __init__(self, unreader: object, limit: int, data: bytes | None) -> None:
        self._unreader = unreader
        self._limit = limit
        self.initial_data = self._read_line(data or b"")

    def _raise_line_too_large(self) -> None:
        raise InvalidChunkSize(f"chunk size line exceeds {self._limit} bytes".encode())

    def _read_line(self, data: bytes) -> bytes:
        """Return the complete line and any read-ahead for Gunicorn to parse."""
        line_end = data.find(b"\r\n")
        if line_end >= 0:
            if line_end > self._limit:
                self._raise_line_too_large()
            return data

        metadata = bytearray(data)
        pending_cr = metadata.endswith(b"\r")
        metadata_size = len(metadata) - int(pending_cr)
        if metadata_size > self._limit:
            self._raise_line_too_large()

        while True:
            incoming = self._unreader.read()  # type: ignore[attr-defined]
            if not incoming:
                if len(metadata) >= self._limit:
                    self._raise_line_too_large()
                return bytes(metadata)

            if pending_cr and incoming.startswith(b"\n"):
                line_size = len(metadata) - 1
                if line_size > self._limit:
                    self._raise_line_too_large()
                return bytes(metadata) + incoming

            line_end = incoming.find(b"\r\n")
            if line_end >= 0:
                line_size = len(metadata) + line_end
                if line_size > self._limit:
                    self._raise_line_too_large()
                return bytes(metadata) + incoming

            metadata_size = len(metadata) + len(incoming)
            pending_cr = incoming.endswith(b"\r")
            if metadata_size - int(pending_cr) > self._limit:
                self._raise_line_too_large()
            metadata.extend(incoming)


def _parse_chunk_size(self: ChunkedReader, unreader: object, data: bytes | None = None) -> tuple[int, bytes | None]:
    limit = min(getattr(self, "limit_chunk_size_line", MAX_CHUNK_METADATA_SIZE), MAX_CHUNK_METADATA_SIZE)
    self.limit_chunk_size_line = limit
    prefetcher = _ChunkLinePrefetcher(unreader, limit, data)
    return _gunicorn_parse_chunk_size(self, unreader, data=prefetcher.initial_data)


def install() -> None:
    """Install the bounded wrapper around the supported Gunicorn parser.

    Raises:
        RuntimeError: if the installed Gunicorn version is unsupported.
    """
    if gunicorn.__version__ != SUPPORTED_GUNICORN_VERSION:
        raise RuntimeError(
            f"Unsupported Gunicorn version: {gunicorn.__version__}; expected {SUPPORTED_GUNICORN_VERSION}"
        )
    ChunkedReader.parse_chunk_size = _parse_chunk_size


def configure(config: object) -> object:
    """Install the guard for Gunicorn's statically configured Python parser."""
    install()
    return config
