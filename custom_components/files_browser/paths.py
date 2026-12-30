"""Everything that touches the filesystem, and the only place that does.

Security model: the browser never sends a filesystem path, only a path *relative to the
configured folder*, written with "/" whatever the operating system. Every request goes
through `resolve()`, which:

1. refuses anything that is not a plain relative path made of ordinary names: absolute
   paths, drive letters, "..", ".", empty segments, backslashes, colons (Windows drives and
   NTFS streams), control characters, hidden names (".git", ".env", ".ssh"...);
2. resolves symbolic links (`realpath`) and checks that the result is still inside the
   real path of the configured folder. A link that points outside is refused, a link that
   stays inside is followed.

`open_media()` then opens the result without following a last-minute link (O_NOFOLLOW),
refuses anything that is not a regular file (FIFO, device: a read would block or never
end), and — on Linux and macOS — asks the kernel which file was really opened and checks it
again. That closes the window between the check and the open, should someone be able to
swap a folder for a link in the meantime. Finally the first bytes of the file must match
its type: a script or a web page renamed "photo.jpg" is refused.

Only the image and video types of `const.MEDIA_TYPES` are ever opened for display. Other
files are listed by name, size and date; their content is only ever read for a download
(`open_download`), sent as an attachment and never interpreted. Error messages never
contain an absolute path.

All functions here are blocking: call them from an executor job.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
import re
import stat
import sys
from typing import Any

from .const import IMAGE_TYPES, MAX_DIR_ENTRIES, MAX_RELATIVE_PATH_LENGTH, VIDEO_TYPES


class PathRefused(Exception):
    """The relative path is not acceptable (malformed, hidden, or outside the folder)."""


class FileMissing(Exception):
    """Nothing readable at this path."""


class FileTooLarge(Exception):
    """The file is larger than the limit for its type."""


class RootInvalid(Exception):
    """The configured folder cannot be used. `reason` is a translation key."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


_FORBIDDEN_CHARS = re.compile(r'[\x00-\x1f\x7f\\:*?"<>|]')
_MAX_NAME = 255


def is_acceptable_name(name: str) -> bool:
    return (
        bool(name)
        and name not in (".", "..")
        and not name.startswith(".")
        and len(name) <= _MAX_NAME
        and _FORBIDDEN_CHARS.search(name) is None
    )


def split_relative(rel: str) -> list[str]:
    """Check a relative path sent by the browser and return its segments ("" = the folder)."""
    if not isinstance(rel, str) or len(rel) > MAX_RELATIVE_PATH_LENGTH:
        raise PathRefused
    if rel == "":
        return []
    parts = rel.split("/")
    if not all(is_acceptable_name(part) for part in parts):
        raise PathRefused
    return parts


def _norm(path: str) -> str:
    return os.path.normcase(path)


def is_within(root: str, path: str) -> bool:
    """True if `path` is `root` or below it. Both must be real (resolved) absolute paths."""
    try:
        return _norm(os.path.commonpath([root, path])) == _norm(root)
    except ValueError:  # different drives on Windows, or relative/absolute mix
        return False


def is_reachable(root: str, real: str) -> bool:
    """True if a real path is inside `root` and made of ordinary names only, once resolved.

    The names asked for are checked by `split_relative`; this checks where they really lead:
    a link "notes.txt" towards ".env" or ".git/config" inside the folder is refused too.
    """
    if not is_within(root, real):
        return False
    if _norm(real) == _norm(root):
        return True
    return all(is_acceptable_name(part) for part in os.path.relpath(real, root).split(os.sep))


def resolve(root: str, rel: str) -> str:
    """Real absolute path for `rel`, guaranteed inside `root` (which must already be real)."""
    parts = split_relative(rel)
    real = os.path.realpath(os.path.join(root, *parts))
    if not is_reachable(root, real):
        raise PathRefused
    return real


def extension(name: str) -> str:
    return os.path.splitext(name)[1].lower()


def media_kind(name: str, real: str | None = None) -> str:
    """'image', 'video' or 'file'. With a link, the name *and* its target must agree."""
    ext = extension(name)
    if real is not None and extension(real) != ext:
        return "file"
    if ext in IMAGE_TYPES:
        return "image"
    if ext in VIDEO_TYPES:
        return "video"
    return "file"


def validate_root(raw: str, config_dir: str) -> str:
    """Check the folder typed in the config flow and return its real path."""
    if not isinstance(raw, str) or not raw.strip() or "\x00" in raw:
        raise RootInvalid("not_absolute")
    path = os.path.expanduser(raw.strip())
    if not os.path.isabs(path):
        raise RootInvalid("not_absolute")
    real = os.path.realpath(path)
    if not os.path.exists(real):
        raise RootInvalid("not_found")
    if not os.path.isdir(real):
        raise RootInvalid("not_directory")
    if not os.access(real, os.R_OK | os.X_OK):
        raise RootInvalid("not_readable")
    # The whole disk, or the Home Assistant configuration (or a folder that contains it):
    # far too broad, whatever is inside. A subfolder of the configuration is accepted.
    if os.path.dirname(real) == real:
        raise RootInvalid("forbidden")
    config_real = os.path.realpath(config_dir)
    if is_within(real, config_real):
        raise RootInvalid("forbidden")
    return real


# --- File signatures --------------------------------------------------------------------------

_FTYP = (4, b"ftyp")
_QUICKTIME_ATOMS = (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip", b"pnot")
_EBML = b"\x1a\x45\xdf\xa3"


def _starts(head: bytes, offset: int, magic: bytes) -> bool:
    return head[offset : offset + len(magic)] == magic


def signature_matches(ext: str, head: bytes) -> bool:
    """True if the first bytes of a file are those of its type (`ext`, lowercase)."""
    match ext:
        case ".jpg" | ".jpeg":
            return _starts(head, 0, b"\xff\xd8\xff")
        case ".png":
            return _starts(head, 0, b"\x89PNG\r\n\x1a\n")
        case ".gif":
            return _starts(head, 0, b"GIF87a") or _starts(head, 0, b"GIF89a")
        case ".webp":
            return _starts(head, 0, b"RIFF") and _starts(head, 8, b"WEBP")
        case ".bmp":
            return _starts(head, 0, b"BM")
        case ".avif" | ".mp4" | ".m4v":
            return _starts(head, *_FTYP)
        case ".mov":
            return any(_starts(head, 4, atom) for atom in _QUICKTIME_ATOMS)
        case ".webm" | ".mkv":
            return _starts(head, 0, _EBML)
        case ".ogv":
            return _starts(head, 0, b"OggS")
    return False


# --- Opening ----------------------------------------------------------------------------------

_OPEN_FLAGS = (
    os.O_RDONLY
    | getattr(os, "O_NOFOLLOW", 0)
    | getattr(os, "O_NONBLOCK", 0)
    | getattr(os, "O_BINARY", 0)
    | getattr(os, "O_CLOEXEC", 0)
)


def _opened_path(fd: int) -> str | None:
    """Path of the file the kernel actually opened, when the OS can tell."""
    if sys.platform.startswith("linux"):
        try:
            return os.readlink(f"/proc/self/fd/{fd}")
        except OSError:
            return None
    if sys.platform == "darwin":
        import fcntl

        try:
            raw = fcntl.fcntl(fd, fcntl.F_GETPATH, bytes(1024))  # type: ignore[attr-defined]
        except (OSError, AttributeError):
            return None
        return os.fsdecode(raw.split(b"\0", 1)[0])
    return None


@dataclass(frozen=True)
class OpenedFile:
    """A media file opened read-only, checked. The caller must close `fd`."""

    fd: int
    ext: str
    size: int
    mtime_ns: int
    real: str


def _open_regular(root: str, real: str) -> tuple[int, os.stat_result]:
    """Open a resolved path read-only: regular file only, checked again once opened."""
    try:
        fd = os.open(real, _OPEN_FLAGS)
    except OSError as err:  # missing, ELOOP (swapped for a link), EACCES, EISDIR...
        raise FileMissing from err
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise FileMissing
        opened = _opened_path(fd)
        if opened is not None and not is_reachable(root, os.path.realpath(opened)):
            raise PathRefused
        if hasattr(os, "set_blocking"):
            os.set_blocking(fd, True)
    except BaseException:
        os.close(fd)
        raise
    return fd, info


def open_media(
    root: str, rel: str, types: dict[str, str], max_bytes: int | None = None
) -> OpenedFile:
    """Open a file of one of the allowed types below the folder, with every check above."""
    parts = split_relative(rel)
    if not parts or extension(parts[-1]) not in types:
        raise PathRefused
    real = resolve(root, rel)
    # A link inside the folder named "a.jpg" towards "script.sh": refused, the real name counts.
    ext = extension(real)
    if ext != extension(parts[-1]):
        raise PathRefused
    fd, info = _open_regular(root, real)
    try:
        if max_bytes is not None and info.st_size > max_bytes:
            raise FileTooLarge
        if not signature_matches(ext, read_at(fd, 0, 16)):
            raise PathRefused
    except BaseException:
        os.close(fd)
        raise
    return OpenedFile(fd=fd, ext=ext, size=info.st_size, mtime_ns=info.st_mtime_ns, real=real)


def check_downloadable(root: str, rel: str) -> None:
    """Raise unless `rel` is a regular file of the folder that may be downloaded."""
    os.close(open_download(root, rel).fd)


def open_download(root: str, rel: str) -> OpenedFile:
    """Open any regular file of the folder for a download, with every check above.

    Its content is never interpreted: the view sends it as an attachment of unknown type.
    """
    parts = split_relative(rel)
    if not parts:
        raise PathRefused
    real = resolve(root, rel)
    fd, info = _open_regular(root, real)
    return OpenedFile(
        fd=fd, ext=extension(real), size=info.st_size, mtime_ns=info.st_mtime_ns, real=real
    )


def read_at(fd: int, offset: int, length: int) -> bytes:
    """Up to `length` bytes at `offset` (shorter only at the end of the file)."""
    if hasattr(os, "pread"):
        return os.pread(fd, length, offset)
    os.lseek(fd, offset, os.SEEK_SET)  # Windows
    return os.read(fd, length)


# --- Listing ----------------------------------------------------------------------------------

_DIGITS = re.compile(r"(\d+)")


def natural_key(name: str) -> list[Any]:
    return [int(p) if p.isdigit() else p.casefold() for p in _DIGITS.split(name)]


def list_dir(root: str, rel: str, *, dirs_only: bool = False) -> dict[str, Any]:
    """Content of one folder: subfolders and files, with their kind, size and date.

    Hidden names and links leading outside the folder are left out. Files are never opened.
    """
    real_dir = resolve(root, rel)
    if not os.path.isdir(real_dir):
        raise FileMissing
    try:
        with os.scandir(real_dir) as iterator:
            raw = sorted(iterator, key=lambda e: natural_key(e.name))
    except OSError as err:
        raise FileMissing from err

    entries: list[dict[str, Any]] = []
    truncated = False
    for entry in raw:
        if not is_acceptable_name(entry.name):
            continue
        if len(entries) >= MAX_DIR_ENTRIES:
            truncated = True
            break
        try:
            real = os.path.realpath(entry.path) if entry.is_symlink() else None
            if real is not None and not is_reachable(root, real):
                continue
            if entry.is_dir(follow_symlinks=True):
                if real is not None and _norm(real) == _norm(root):
                    continue  # a link back to the top: a loop
                item: dict[str, Any] = {"name": entry.name, "type": "dir"}
                if not dirs_only:
                    item["mtime"] = int(entry.stat(follow_symlinks=True).st_mtime)
                entries.append(item)
            elif not dirs_only and entry.is_file(follow_symlinks=True):
                info = entry.stat(follow_symlinks=True)
                entries.append(
                    {
                        "name": entry.name,
                        "type": media_kind(entry.name, real),
                        "size": info.st_size,
                        "mtime": int(info.st_mtime),
                    }
                )
        except OSError:
            continue
    return {"path": rel, "entries": entries, "truncated": truncated}
