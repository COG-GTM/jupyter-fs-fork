# *****************************************************************************
#
# Copyright (c) 2019, the jupyter-fs authors.
#
# This file is part of the jupyter-fs library, distributed under the terms of
# the Apache License 2.0.  The full license can be found in the LICENSE file.

import os

import pytest

from jupyterfs.manager import FSSpecManager


class TestFSSpecManager:
    def test_dir_listing_reuses_ls_info(self, tmp_path, monkeypatch):
        sub = tmp_path / "data"
        sub.mkdir()
        (sub / "a.txt").write_text("hello")
        (sub / "b.ipynb").write_text("{}")
        (sub / "nested").mkdir()
        (sub / ".secret").write_text("hidden")

        mgr = FSSpecManager(f"file://{tmp_path}")
        orig_info = mgr._fs.info
        info_calls = []

        def counting_info(path, **kwargs):
            info_calls.append(path)
            return orig_info(path, **kwargs)

        monkeypatch.setattr(mgr._fs, "info", counting_info)

        model = mgr.get("data", content=True)

        # No child path is re-queried via info() after ls(detail=True)
        child_str_calls = [p for p in info_calls if isinstance(p, str) and p != str(sub)]
        assert child_str_calls == []
        assert model["type"] == "directory"
        assert model["format"] == "json"
        assert "size" not in model

        by_name = {item["name"]: item for item in model["content"]}
        assert set(by_name) == {"a.txt", "b.ipynb", "nested"}
        assert by_name["a.txt"]["type"] == "file"
        assert by_name["a.txt"]["size"] == 5
        assert by_name["b.ipynb"]["type"] == "notebook"
        assert by_name["nested"]["type"] == "directory"
        assert "size" not in by_name["nested"]

    def test_dir_listing_single_info_call_with_remote_style_ls(self, tmp_path, monkeypatch):
        sub = tmp_path / "remote_dir"
        sub.mkdir()
        mgr = FSSpecManager(f"file://{tmp_path}")

        dir_path = str(sub)
        fake_entries = [
            {"name": f"{dir_path}/file_{i}.txt", "type": "file", "size": i, "mtime": 1700000000.0, "created": 1700000000.0} for i in range(50)
        ]

        info_calls = []
        orig_info = mgr._fs.info

        def counting_info(path, **kwargs):
            info_calls.append(path)
            return orig_info(path, **kwargs)

        monkeypatch.setattr(mgr._fs, "info", counting_info)
        monkeypatch.setattr(mgr._fs, "ls", lambda path, detail=True, refresh=True: fake_entries)

        model = mgr.get("remote_dir", content=True)
        # Only the directory itself is queried via info() (no per-child info() calls)
        assert all(p == dir_path for p in info_calls)
        assert len(model["content"]) == 50

    def test_dir_listing_follows_symlinks(self, tmp_path):
        sub = tmp_path / "links"
        sub.mkdir()
        target_file = tmp_path / "target.txt"
        target_file.write_text("symlink target")
        target_dir = tmp_path / "target_dir"
        target_dir.mkdir()

        os.symlink(target_file, sub / "link_to_file.txt")
        os.symlink(target_dir, sub / "link_to_dir")

        mgr = FSSpecManager(f"file://{tmp_path}")
        model = mgr.get("links", content=True)
        by_name = {item["name"]: item for item in model["content"]}

        assert by_name["link_to_file.txt"]["type"] == "file"
        assert by_name["link_to_file.txt"]["size"] == len("symlink target")
        assert by_name["link_to_dir"]["type"] == "directory"
        assert "size" not in by_name["link_to_dir"]

    def test_dir_listing_resolves_none_file_size_via_info(self, tmp_path, monkeypatch):
        sub = tmp_path / "refs"
        sub.mkdir()
        target = sub / "ref.txt"
        target.write_text("0123456789")
        mgr = FSSpecManager(f"file://{tmp_path}")

        monkeypatch.setattr(
            mgr._fs,
            "ls",
            lambda path, detail=True, refresh=True: [{"name": str(target), "type": "file", "size": None}],
        )

        model = mgr.get("refs", content=True)
        assert model["content"][0]["size"] == 10

    def test_dir_listing_strips_s3_owner_metadata(self, tmp_path, monkeypatch):
        sub = tmp_path / "s3dir"
        sub.mkdir()
        mgr = FSSpecManager(f"file://{tmp_path}")

        monkeypatch.setattr(
            mgr._fs,
            "ls",
            lambda path, detail=True, refresh=True: [
                {
                    "name": f"{sub}/obj.txt",
                    "type": "file",
                    "size": 42,
                    "Owner": {"DisplayName": "acct", "ID": "aws-canonical-id-123"},
                }
            ],
        )

        model = mgr.get("s3dir", content=True)
        assert "Owner" not in model["content"][0]

    def test_file_get_returns_content(self, tmp_path):
        (tmp_path / "sample.txt").write_text("content")
        mgr = FSSpecManager(f"file://{tmp_path}")
        model = mgr.get("sample.txt", content=True)
        assert model["type"] == "file"
        assert model["content"] == "content"
        assert model["format"] == "text"

    @pytest.mark.parametrize(
        "path,expected",
        [
            ("", False),
            (".", False),
            ("a/b/c.txt", False),
            ("a/./b.txt", False),
            (".hidden", True),
            ("a/.hidden/b.txt", True),
            ("a/b/.hidden", True),
            ("a/../b.txt", True),
        ],
    )
    def test_is_hidden(self, tmp_path, path, expected):
        mgr = FSSpecManager(f"file://{tmp_path}")
        assert mgr.is_hidden(path) is expected
