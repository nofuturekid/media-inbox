import subprocess
from pathlib import Path

import pytest

from media_inbox.config import Config, PackageSource
from media_inbox.db import Database
from media_inbox.packages import PackageManager, check_source_url
from media_inbox.sites import Context, SiteRegistry, read_with_ytdlp

MODULE = """
from media_inbox.sites import Item

def inspect(context, url):
    return Item(title="{title}", images=[url + context.settings["suffix"]])
"""


def write_package(folder: Path, title: str = "One", api: int = 1, name: str = "demo") -> None:
    site = folder / "sites" / "photos"
    site.mkdir(parents=True, exist_ok=True)
    (folder / "package.toml").write_text(f'id = "{name}"\nversion = "{title}"\napi = {api}\n')
    (site / "site.toml").write_text(
        'name = "Photos"\nurls = ["photos.example"]\nkinds = ["images"]\n'
        '[settings]\nsuffix = "/1.jpg"\n'
    )
    (site / "module.py").write_text(MODULE.format(title=title))


def commit(folder: Path) -> None:
    git = ["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@t.example"]
    if not (folder / ".git").exists():
        subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-qm", "x"], check=True)


@pytest.fixture
def registry() -> SiteRegistry:
    return SiteRegistry()


@pytest.fixture
def packages(db: Database, config: Config, registry: SiteRegistry) -> PackageManager:
    return PackageManager(db, registry, config.config_dir)


def title(registry: SiteRegistry) -> str:
    url = "https://photos.example/a"
    return registry.find(url).inspect(Context(False, lambda _, **__: {}), url).title


def test_the_app_knows_no_site_by_itself(registry: SiteRegistry) -> None:
    assert registry.all() == []
    # Pictures need a package, everything else works for any link.
    assert registry.find("https://clips.example/1").kinds == ("video", "audio")


def test_packages_of_the_first_interface_keep_loading(
    packages: PackageManager, registry: SiteRegistry
) -> None:
    write_package(packages.local / "demo")
    site = packages.local / "demo/sites/photos/site.toml"
    # Folders decide on these now. Not even a wrong value may break a package.
    old = 'folder = "../up"\nnfo = "maybe"\ndetailed_names = true\n'
    site.write_text(old + site.read_text().replace("photos.example", "photos.example/albums/"))
    packages.reload()
    entry = packages.all()[0]
    assert entry["error"] == "" and entry["sites"] == ["Photos"]
    # The settings show what a package can read.
    assert entry["hosts"] == ["photos.example"]
    found = registry.find("https://photos.example/albums/1")
    assert (found.id, found.kinds) == ("demo/photos", ("images",))
    assert (found.folder, found.nfo, found.detailed_names) == ("", False, False)


def test_local_package(packages: PackageManager, registry: SiteRegistry) -> None:
    write_package(packages.local / "demo")
    packages.reload()
    assert title(registry) == "One"
    packages.set_enabled("demo", False)
    assert registry.find("https://photos.example/a").id == "generic"


def test_sites_without_a_package_keep_a_readable_name(
    packages: PackageManager, registry: SiteRegistry
) -> None:
    write_package(packages.local / "demo")
    packages.reload()
    assert registry.name("demo/photos") == registry.get("demo/photos").name != ""
    # The history and the statistics outlive packages.
    assert registry.name("gone/site", "https://www.clips.example/1") == "clips.example"
    assert registry.name("gone/site") == "gone/site"
    assert registry.name("generic") == ""


def test_incompatible_and_broken_packages_are_only_reported(
    packages: PackageManager, registry: SiteRegistry
) -> None:
    write_package(packages.local / "good", name="good")
    write_package(packages.local / "new", api=99, name="new")
    write_package(packages.local / "broken", name="broken")
    (packages.local / "broken/sites/photos/module.py").write_text("import does_not_exist")
    packages.reload()
    errors = {entry["id"]: entry["error"] for entry in packages.all()}
    assert errors["good"] == ""
    assert "interface 99" in errors["new"]
    assert "does_not_exist" in errors["broken"]
    assert title(registry) == "One"


def test_git_package_update_and_rollback(
    packages: PackageManager, registry: SiteRegistry, tmp_path: Path
) -> None:
    repository = tmp_path / "repository"
    write_package(repository)
    commit(repository)
    source = PackageSource(f"file://{repository}", token="secret")
    assert packages.install(source) == "demo"
    assert title(registry) == "One"
    write_package(repository, "Two")
    commit(repository)
    packages.check()
    assert packages.all()[0]["update_available"]
    assert title(registry) == "One"
    packages.update("demo")
    assert title(registry) == "Two"
    packages.roll_back("demo")
    assert title(registry) == "One"
    assert "secret" not in str(packages.all())
    # A broken update leaves the working version in place.
    write_package(repository, "Three", api=99)
    commit(repository)
    with pytest.raises(ValueError):
        packages.update("demo")
    assert title(registry) == "One"
    packages.remove("demo")
    assert registry.find("https://photos.example/a").id == "generic"


def test_source_addresses() -> None:
    for bad in ("ext::sh -c id", "file:///x", "http://git.example/x", "https://a:b@git.example/x"):
        with pytest.raises(ValueError):
            check_source_url(bad)


def test_ytdlp_metadata() -> None:
    audio = Context(
        False, lambda _, **__: {"title": "T", "id": "1", "formats": [{"vcodec": "none"}]}
    )
    assert read_with_ytdlp(audio, "x").kinds == ["audio"]
    entries = [{"url": "https://a.example/1", "title": "A"}, None]
    playlist = Context(False, lambda _, **__: {"_type": "playlist", "entries": entries})
    assert [entry.title for entry in read_with_ytdlp(playlist, "x").entries] == ["A"]


def test_settings_reach_the_module(packages: PackageManager, registry: SiteRegistry) -> None:
    write_package(packages.local / "demo")
    packages.reload()
    url = "https://photos.example/a"
    item = registry.find(url).inspect(Context(False, lambda _, **__: {}), url)
    assert item.images == ["https://photos.example/a/1.jpg"]


def test_failed_update_check_is_shown_until_one_succeeds(
    packages: PackageManager, registry: SiteRegistry, tmp_path: Path
) -> None:
    repository, moved = tmp_path / "repository", tmp_path / "moved"
    write_package(repository)
    commit(repository)
    packages.install(PackageSource(f"file://{repository}", token="secret"))
    repository.rename(moved)
    packages.check()
    entry = packages.all()[0]
    assert "cannot be loaded" in entry["check_error"] and "secret" not in str(entry)
    # The package keeps working, and the problem survives a restart.
    assert entry["error"] == "" and title(registry) == "One"
    packages.reload()
    assert packages.all()[0]["check_error"]
    moved.rename(repository)
    packages.check()
    assert packages.all()[0]["check_error"] == ""
    # A branch that was deleted is a problem as well.
    packages.db.run("UPDATE packages SET ref = 'gone'")
    packages.check()
    assert "does not exist" in packages.all()[0]["check_error"]
    packages.install(PackageSource(f"file://{repository}"))
    assert packages.all()[0]["check_error"] == ""
