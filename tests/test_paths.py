"""Filesystem access: confinement to the configured folder (no Home Assistant needed)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from custom_components.files_browser import paths
from custom_components.files_browser.const import IMAGE_TYPES, MEDIA_TYPES, VIDEO_TYPES

from .conftest import FAKE_MP4, image_bytes


@pytest.fixture
def root(folder: Path) -> str:
    return os.path.realpath(folder)


@pytest.mark.parametrize(
    "rel",
    [
        "/etc/passwd",
        "../secret.jpg",
        "Vacances 2026/../../secret.jpg",
        "Vacances 2026/./img9.jpg",
        "Vacances 2026//img9.jpg",
        "Vacances 2026/",
        "./photo.jpg",
        "..",
        ".",
        ".cache",
        ".hidden.jpg",
        "Vacances 2026\\img9.jpg",
        "..\\secret.jpg",
        "C:/Windows/win.ini",
        "C:",
        "photo.jpg:stream",
        "photo.jpg\x00.png",
        "Vacances 2026/\nimg9.jpg",
        "a" * 5000,
        "x/" + "a" * 300,
    ],
)
def test_malformed_relative_paths_are_refused(root: str, rel: str) -> None:
    with pytest.raises(paths.PathRefused):
        paths.resolve(root, rel)


def test_non_string_is_refused() -> None:
    with pytest.raises(paths.PathRefused):
        paths.split_relative(None)  # type: ignore[arg-type]


def test_resolve_inside(root: str) -> None:
    assert paths.resolve(root, "") == root
    # A link that stays inside is followed.
    assert paths.resolve(root, "alias/img9.jpg") == os.path.join(root, "Vacances 2026", "img9.jpg")


def test_symlinks_leading_outside_are_refused(root: str) -> None:
    for rel in ("outside.jpg", "outside-dir", "outside-dir/secrets.yaml"):
        with pytest.raises(paths.PathRefused):
            paths.resolve(root, rel)


def test_open_media(root: str) -> None:
    opened = paths.open_media(root, "photo.jpg", MEDIA_TYPES)
    try:
        assert opened.ext == ".jpg"
        assert paths.read_at(opened.fd, 0, 3) == b"\xff\xd8\xff"
    finally:
        os.close(opened.fd)
    opened = paths.open_media(root, "alias/img10.jpg", IMAGE_TYPES)
    os.close(opened.fd)
    opened = paths.open_media(root, "clip.mp4", VIDEO_TYPES)
    assert opened.size == len(FAKE_MP4)
    os.close(opened.fd)


@pytest.mark.parametrize(
    ("rel", "error"),
    [
        ("outside.jpg", paths.PathRefused),  # outside through a link
        ("script.jpg", paths.PathRefused),  # inside, link named .jpg towards a script
        ("fake.jpg", paths.PathRefused),  # a web page renamed .jpg
        ("script.sh", paths.PathRefused),  # not an allowed type
        ("page.html", paths.PathRefused),
        ("drawing.svg", paths.PathRefused),  # SVG can carry scripts: never served
        ("outside-dir/secrets.yaml", paths.PathRefused),
        ("", paths.PathRefused),
        ("Vacances 2026", paths.PathRefused),
        ("missing.jpg", paths.FileMissing),
    ],
)
def test_open_refusals(root: str, rel: str, error: type[Exception]) -> None:
    with pytest.raises(error):
        paths.open_media(root, rel, MEDIA_TYPES)


def test_video_is_not_an_image(root: str) -> None:
    with pytest.raises(paths.PathRefused):
        paths.open_media(root, "clip.mp4", IMAGE_TYPES)


def test_directory_named_like_an_image(root: str) -> None:
    os.mkdir(os.path.join(root, "folder.jpg"))
    with pytest.raises(paths.FileMissing):
        paths.open_media(root, "folder.jpg", MEDIA_TYPES)


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no FIFO on this OS")
def test_fifo_is_refused_without_blocking(root: str) -> None:
    os.mkfifo(os.path.join(root, "pipe.mp4"))
    with pytest.raises(paths.FileMissing):
        paths.open_media(root, "pipe.mp4", MEDIA_TYPES)


def test_size_limit(root: str) -> None:
    with pytest.raises(paths.FileTooLarge):
        paths.open_media(root, "photo.jpg", MEDIA_TYPES, 10)


def test_fd_closed_on_refusal(root: str) -> None:
    before = len(os.listdir("/proc/self/fd")) if os.path.isdir("/proc/self/fd") else None
    for _ in range(20):
        with pytest.raises(paths.PathRefused):
            paths.open_media(root, "fake.jpg", MEDIA_TYPES)
    if before is not None:
        assert len(os.listdir("/proc/self/fd")) == before


@pytest.mark.parametrize(
    ("ext", "head", "ok"),
    [
        (".jpg", b"\xff\xd8\xff\xe0", True),
        (".jpeg", b"<html>", False),
        (".png", b"\x89PNG\r\n\x1a\n", True),
        (".png", b"\x89PNX", False),
        (".gif", b"GIF89a", True),
        (".gif", b"GIF90a", False),
        (".webp", b"RIFF\0\0\0\0WEBP", True),
        (".webp", b"RIFF\0\0\0\0AVI ", False),
        (".bmp", b"BM\0\0", True),
        (".avif", b"\0\0\0\x1cftypavif", True),
        (".mp4", b"\0\0\0\x18ftypisom", True),
        (".mp4", b"#!/bin/sh\necho", False),
        (".m4v", b"\0\0\0\x18ftypM4V ", True),
        (".mov", b"\0\0\0\x14ftypqt  ", True),
        (".mov", b"\0\0\0\x08wide", True),
        (".mov", b"\0\0\0\x08evil", False),
        (".webm", b"\x1a\x45\xdf\xa3", True),
        (".mkv", b"\x1a\x45\xdf\xa3", True),
        (".mkv", b"PK\x03\x04", False),
        (".ogv", b"OggS", True),
        (".svg", b"<svg", False),
        (".jpg", b"", False),
    ],
)
def test_signature(ext: str, head: bytes, ok: bool) -> None:
    assert paths.signature_matches(ext, head) is ok


def test_media_kind() -> None:
    assert paths.media_kind("a.JPG") == "image"
    assert paths.media_kind("a.webm") == "video"
    assert paths.media_kind("a.svg") == "file"
    assert paths.media_kind("a.sh") == "file"
    assert paths.media_kind("noext") == "file"
    # Link named as an image towards something else.
    assert paths.media_kind("a.jpg", "/x/script.sh") == "file"
    assert paths.media_kind("a.jpg", "/x/real.jpg") == "image"


def test_list_dir(root: str) -> None:
    result = paths.list_dir(root, "")
    assert result["truncated"] is False
    by_name = {e["name"]: e for e in result["entries"]}
    # Hidden names and links to the outside are left out.
    # notes.txt and cache-link lead to hidden things inside the folder: left out too.
    assert set(by_name) == {
        "alias",
        "Documents",
        "Vacances 2026",
        "clip.mp4",
        "drawing.svg",
        "fake.jpg",
        "logo.png",
        "page.html",
        "photo.jpg",
        "script.jpg",
        "script.sh",
    }
    assert by_name["Vacances 2026"]["type"] == "dir"
    assert by_name["photo.jpg"]["type"] == "image"
    assert by_name["photo.jpg"]["size"] > 0
    assert isinstance(by_name["photo.jpg"]["mtime"], int)
    assert by_name["clip.mp4"]["type"] == "video"
    assert by_name["script.sh"]["type"] == "file"
    assert by_name["drawing.svg"]["type"] == "file"
    assert by_name["script.jpg"]["type"] == "file"  # its target is not an image
    assert by_name["fake.jpg"]["type"] == "image"  # by name; refused when opened


def test_list_dir_natural_order(root: str) -> None:
    names = [e["name"] for e in paths.list_dir(root, "Vacances 2026")["entries"]]
    assert names == ["img9.jpg", "img10.jpg", "Plage"]


def test_list_dir_dirs_only(root: str) -> None:
    result = paths.list_dir(root, "", dirs_only=True)
    assert [e["name"] for e in result["entries"]] == ["alias", "Documents", "Vacances 2026"]
    assert "mtime" not in result["entries"][0]


@pytest.mark.parametrize("rel", ["outside-dir", "../", "photo.jpg", "missing", ".cache"])
def test_list_dir_refusals(root: str, rel: str) -> None:
    with pytest.raises((paths.PathRefused, paths.FileMissing)):
        paths.list_dir(root, rel)


def test_list_dir_skips_link_to_root(root: str) -> None:
    os.symlink(root, os.path.join(root, "Vacances 2026", "loop"))
    names = [e["name"] for e in paths.list_dir(root, "Vacances 2026")["entries"]]
    assert "loop" not in names


def test_list_dir_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "MAX_DIR_ENTRIES", 3)
    for i in range(10):
        (tmp_path / f"f{i}.jpg").write_bytes(image_bytes("JPEG", (4, 4)))
    result = paths.list_dir(os.path.realpath(tmp_path), "")
    assert result["truncated"] is True
    assert len(result["entries"]) == 3


def test_validate_root(tmp_path: Path) -> None:
    config = tmp_path / "config"
    (config / "www").mkdir(parents=True)
    (tmp_path / "share").mkdir()
    (tmp_path / "file.jpg").write_text("x")
    assert paths.validate_root(str(tmp_path / "share"), str(config)) == os.path.realpath(
        tmp_path / "share"
    )
    # A subfolder of the configuration is fine...
    assert paths.validate_root(str(config / "www") + "/", str(config))
    # ...not the configuration itself, nor a folder that contains it, nor the disk.
    for raw, reason in (
        (str(config), "forbidden"),
        (str(tmp_path), "forbidden"),
        (os.path.abspath(os.sep), "forbidden"),
        ("relative/path", "not_absolute"),
        ("", "not_absolute"),
        ("   ", "not_absolute"),
        ("/x\x00y", "not_absolute"),
        (str(tmp_path / "missing"), "not_found"),
        (str(tmp_path / "file.jpg"), "not_directory"),
    ):
        with pytest.raises(paths.RootInvalid) as err:
            paths.validate_root(raw, str(config))
        assert err.value.reason == reason, raw


def test_links_to_hidden_things_are_refused(root: str) -> None:
    for rel in ("notes.txt", "cache-link", "cache-link/x.jpg"):
        with pytest.raises(paths.PathRefused):
            paths.resolve(root, rel)
    with pytest.raises((paths.PathRefused, paths.FileMissing)):
        paths.list_dir(root, "cache-link")


def test_open_download(root: str) -> None:
    opened = paths.open_download(root, "script.sh")
    try:
        assert paths.read_at(opened.fd, 0, 9) == b"#!/bin/sh"
        assert opened.size == len(b"#!/bin/sh\nrm -rf /\n")
    finally:
        os.close(opened.fd)
    # Any type, including a disguised one: it is only ever sent as an attachment.
    for rel in ("fake.jpg", "Documents/facture été.pdf", "alias/img9.jpg", "script.jpg"):
        os.close(paths.open_download(root, rel).fd)
    paths.check_downloadable(root, "page.html")


@pytest.mark.parametrize(
    ("rel", "error"),
    [
        ("notes.txt", paths.PathRefused),  # link towards .env
        (".env", paths.PathRefused),
        ("outside.jpg", paths.PathRefused),
        ("outside-dir/secrets.yaml", paths.PathRefused),
        ("../secrets.yaml", paths.PathRefused),
        ("", paths.PathRefused),
        ("Documents", paths.FileMissing),  # a folder
        ("missing.txt", paths.FileMissing),
    ],
)
def test_download_refusals(root: str, rel: str, error: type[Exception]) -> None:
    with pytest.raises(error):
        paths.open_download(root, rel)


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no FIFO on this OS")
def test_download_fifo_refused(root: str) -> None:
    os.mkfifo(os.path.join(root, "pipe.txt"))
    with pytest.raises(paths.FileMissing):
        paths.open_download(root, "pipe.txt")
