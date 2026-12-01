# *****************************************************************************
#
# Copyright (c) 2019, the jupyter-fs authors.
#
# This file is part of the jupyter-fs library, distributed under the terms of
# the Apache License 2.0.  The full license can be found in the LICENSE file.
#
import os
import stat

import pytest

from jupyterfs.manager import FSManager


def _spy_scandir(manager, calls):
    fs_instance = manager._pyfilesystem_instance
    real_scandir = fs_instance.scandir

    def scandir(path, namespaces=None, page=None):
        calls.append(tuple(namespaces or ()))
        return real_scandir(path, namespaces=namespaces, page=page)

    fs_instance.scandir = scandir


def test_osfs_listing_skips_access_namespace(tmp_path):
    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "rw.txt").write_text("x")
    ro = tmp_path / "d" / "ro.txt"
    ro.write_text("x")
    os.chmod(ro, stat.S_IRUSR)
    (tmp_path / "d" / ".hidden").write_text("x")

    manager = FSManager.create(f"osfs://{tmp_path}")
    calls = []
    _spy_scandir(manager, calls)
    try:
        model = manager.get("d")
    finally:
        os.chmod(ro, stat.S_IRUSR | stat.S_IWUSR)

    assert calls and all("access" not in ns for ns in calls)
    entries = {e["name"]: e for e in model["content"]}
    assert set(entries) == {"rw.txt", "ro.txt"}
    if getattr(os, "geteuid", lambda: 1)() != 0:
        assert entries["ro.txt"]["writable"] is False
    assert entries["rw.txt"]["writable"] is True


def test_memfs_listing_keeps_access_namespace():
    manager = FSManager.create("mem://")
    fs_instance = manager._pyfilesystem_instance
    fs_instance.makedir("d")
    fs_instance.writetext("d/a.txt", "x")

    calls = []
    _spy_scandir(manager, calls)
    model = manager.get("d")

    assert calls and all("access" in ns for ns in calls)
    (entry,) = model["content"]
    assert entry["name"] == "a.txt"
    # MemoryFS reports no access info, so the default applies
    assert entry["writable"] is manager._default_writable


def test_multifs_listing_keeps_access_namespace(tmp_path):
    from fs.multifs import MultiFS
    from fs.osfs import OSFS

    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "a.txt").write_text("x")
    manager = FSManager.create(f"osfs://{tmp_path}")
    multi = MultiFS()
    multi.add_fs("local", OSFS(str(tmp_path)))
    manager._pyfilesystem_instance = multi
    calls = []
    _spy_scandir(manager, calls)
    model = manager.get("d")

    assert calls and all("access" in ns for ns in calls)
    assert [e["name"] for e in model["content"]] == ["a.txt"]


@pytest.mark.parametrize(
    "path,hidden",
    [("", False), ("d", False), ("d/a.txt", False), (".d/a.txt", True), ("d/.a.txt", True)],
)
def test_is_hidden(tmp_path, path, hidden):
    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "a.txt").write_text("x")
    manager = FSManager.create(f"osfs://{tmp_path}")
    assert manager.is_hidden(path) is hidden
