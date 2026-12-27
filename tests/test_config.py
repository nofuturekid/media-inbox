from pathlib import Path

import pytest

from media_inbox.config import check_folders, load_config


def test_file_and_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "config.toml").write_text(f'download_dir = "{tmp_path}/a"\nport = 1\n')
    monkeypatch.setenv("MEDIA_INBOX_PORT", "2")
    config = load_config(tmp_path)
    assert (config.port, config.download_dir) == (2, tmp_path / "a")
    assert config.work_dir == tmp_path / "a/.media-inbox"
    monkeypatch.setenv("MEDIA_INBOX_WORK_DIR", str(tmp_path / "work"))
    assert load_config(tmp_path).work_dir == tmp_path / "work/.media-inbox"


def test_unknown_setting(tmp_path: Path) -> None:
    (tmp_path / "config.toml").write_text("prot = 1")
    with pytest.raises(ValueError, match="prot"):
        load_config(tmp_path)


def test_unusable_folder_is_named(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "file").write_text("")
    monkeypatch.setenv("MEDIA_INBOX_DOWNLOAD_DIR", str(tmp_path / "file"))
    with pytest.raises(SystemExit, match="file is not writable"):
        check_folders(load_config(tmp_path))
