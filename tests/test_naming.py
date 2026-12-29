"""The names of finished files. All names of people and sites are invented."""

import json
import re
import shutil
import subprocess
import threading
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from media_inbox import jobs as jobs_module
from media_inbox.config import Config
from media_inbox.db import Database
from media_inbox.events import EventHub
from media_inbox.jobs import JobQueue
from media_inbox.library import Library
from media_inbox.loaders import Task
from media_inbox.loaders.video import build_args
from media_inbox.naming import MAX_BYTES, split_title, video_height, video_name
from media_inbox.packages import PackageManager
from media_inbox.sites import Context, SiteRegistry
from media_inbox.users import Users

from .conftest import wait_for

ANN, BOB = "Ann Example", "Bob Sample"


def name(title: str, performers: list[str], height: int | None = 1080) -> str:
    return video_name(split_title(title, performers), performers, height)


@pytest.mark.parametrize(
    ("title", "performers", "expected"),
    [
        ("A Day Out", [ANN, BOB], "Ann_Example_and_Bob_Sample_-_A_Day_Out_[1080p]"),
        ("A Day Out", [], "A_Day_Out_[1080p]"),
        ("A Day Out", [ANN, "ann example", " "], "Ann_Example_-_A_Day_Out_[1080p]"),
        # The title already begins with the performer.
        ("Ann Example - A Day Out", [ANN], "Ann_Example_-_A_Day_Out_[1080p]"),
        ("ann example: A Day Out", [ANN], "Ann_Example_-_A_Day_Out_[1080p]"),
        ("Ann Example goes out", [ANN], "Ann_Example_goes_out_[1080p]"),
        ("Ann Example", [ANN], "Ann_Example_[1080p]"),
        ("Ann Example - A Day Out", [ANN, BOB], "Ann_Example_and_Bob_Sample_-_A_Day_Out_[1080p]"),
        ("Bob Sample & Ann Example - Out", [ANN, BOB], "Ann_Example_and_Bob_Sample_-_Out_[1080p]"),
        ("Ann Example and Bob Sample eat", [ANN, BOB], "Ann_Example_and_Bob_Sample_eat_[1080p]"),
        ("Ann Example goes out", [ANN, BOB], "Bob_Sample_-_Ann_Example_goes_out_[1080p]"),
        # Only whole names count.
        ("Annabel sings", ["Ann"], "Ann_-_Annabel_sings_[1080p]"),
        ("Out with Ann Example", [ANN], "Ann_Example_-_Out_with_Ann_Example_[1080p]"),
        # A resolution in the title is not repeated, and the file decides.
        ("A Day Out [720p]", [], "A_Day_Out_[1080p]"),
        ("What? A: Day/Out \U0001f525", ["Ann/Example"], "Ann_Example_-_What_A_Day_Out_[1080p]"),
        ("Ann Example, Bob Sample - Out", [ANN, BOB], "Ann_Example_and_Bob_Sample_-_Out_[1080p]"),
        ("Don't stop, (part 2) & more!", [], "Dont_stop_part_2_more_[1080p]"),
        ("", [ANN], "Ann_Example_[1080p]"),
        ("", [], "download_[1080p]"),
    ],
)  # fmt: skip
def test_video_names(title: str, performers: list[str], expected: str) -> None:
    assert name(title, performers) == expected


def test_unknown_height_has_no_brackets() -> None:
    assert name("A Day Out", [ANN], None) == "Ann_Example_-_A_Day_Out"


def test_long_titles_end_with_a_whole_word() -> None:
    words = [f"woerd{number}" for number in range(100)]
    result = name(" ".join(words).replace("oe", "ö"), [ANN, BOB])
    assert result.startswith("Ann_Example_and_Bob_Sample_-_woerd0_")
    assert result.endswith("_[1080p]")
    title = result.removeprefix("Ann_Example_and_Bob_Sample_-_").removesuffix("_[1080p]")
    assert title.split("_") == words[: len(title.split("_"))]
    assert 150 < len(title.encode()) <= 180
    assert len(result.encode()) <= MAX_BYTES


def test_many_performers_are_only_shortened_by_whole_names() -> None:
    people = [f"Performer Number {number}" for number in range(40)]
    result = name("A title that has to stay readable in any case, always", people)
    assert len(result.encode()) <= MAX_BYTES
    prefix, title = result.split("_-_")
    assert (
        prefix.split("_and_")
        == [person.replace(" ", "_") for person in people][: len(prefix.split("_and_"))]
    )
    assert title == "A_title_that_has_to_stay_readable_in_any_[1080p]" or title.startswith(
        "A_title"
    )
    # Text without spaces can only be cut between two characters.
    assert 170 < len(name("ü" * 200, []).encode()) <= MAX_BYTES


def test_no_info_json_is_requested(tmp_path: Path) -> None:
    task = Task(
        "https://a.example/", "video", {}, tmp_path, None, threading.Event(),
        lambda **_: None, lambda _: None,
    )  # fmt: skip
    assert not [arg for arg in build_args(task) if "info-json" in arg or "cookies" in arg]


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_height_comes_from_the_file(tmp_path: Path) -> None:
    video, audio, broken = tmp_path / "a.mp4", tmp_path / "a.mp3", tmp_path / "b.mp4"
    make = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i"]
    subprocess.run([*make, "testsrc2=s=320x234:d=0.2", str(video)], check=True)
    subprocess.run([*make, "sine=d=0.2", str(audio)], check=True)
    broken.write_text("not a video")
    assert video_height(video) == 234
    assert video_height(audio) is None
    assert video_height(broken) is None


# The same rules in the queue


class FakeLoader:
    def __init__(self) -> None:
        self.barrier: threading.Barrier | None = None

    def load(self, task: Task) -> list[Path]:
        task.report(title="Ignored" if task.item is None else task.item.title)
        if self.barrier:
            self.barrier.wait(5)
        ending = {"video": "mp4", "audio": "mp3", "images": "jpg"}[task.kind]
        path = task.work / ("001.jpg" if task.kind == "images" else f"media.{ending}")
        path.write_text(task.url)
        (task.work / "media.info.json").write_text("secret")
        return [path]


@pytest.fixture
def setup(
    db: Database, config: Config, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[JobQueue, FakeLoader, Library]]:
    package = config.config_dir / "packages/demo"
    for site, extra in (("clips", "detailed_names = true\nnfo = true\n"), ("plain", "")):
        folder = package / "sites" / site
        folder.mkdir(parents=True)
        (folder / "site.toml").write_text(
            f'name = "{site}"\nurls = ["{site}.example"]\nkinds = ["video", "audio", "images"]\n'
            f"title_remove = ['\\s+[-|] Clip Site$']\n{extra}"
        )
        (folder / "module.py").write_text(
            "from media_inbox.sites import Item\n"
            "def inspect(context, url):\n"
            "    return Item(title='Ann Example - A Day Out | Clip Site', id='id-4711',\n"
            "        performers=['Ann Example', 'Bob Sample'], tags=['Cy Tagged'])\n"
        )
    (package / "package.toml").write_text('id = "demo"\napi = 1\n')
    monkeypatch.setattr(jobs_module, "video_height", lambda _: 720)
    user, registry, loader = Users(db).main(), SiteRegistry(), FakeLoader()
    PackageManager(db, registry, config.config_dir)
    library = Library(db, registry)
    queue = JobQueue(
        db, config, registry, Context(False, lambda _: {}), EventHub(),
        dict.fromkeys(("video", "audio", "images"), loader), library.site_settings,
    )  # fmt: skip
    queue.start()
    assert user.id == 1
    yield queue, loader, library
    queue.close()


def finish(queue: JobQueue, *jobs: dict[str, Any]) -> list[list[str]]:
    for job in jobs:
        wait_for(lambda job=job: queue.get(job["id"])["status"] == "done")  # type: ignore[misc]
    return [queue.get(job["id"])["files"] for job in jobs]


def add(queue: JobQueue, site: str = "clips", kind: str = "video") -> dict[str, Any]:
    return queue.add(
        1,
        f"https://{site}.example/1",
        kind,
        {"height": "1080"} if kind == "video" else {},
        again=True,
    )


GOOD = "Ann_Example_and_Bob_Sample_-_A_Day_Out_[720p]"


def test_name_and_nfo(setup: Any, config: Config) -> None:
    queue, _, _ = setup
    files = finish(queue, add(queue))[0]
    # The height of the file counts, not the requested 1080.
    assert files == [f"{GOOD}.mp4", f"{GOOD}.nfo"]
    on_disk = sorted(path.name for path in config.download_dir.iterdir() if path.is_file())
    assert on_disk == files
    assert "4711" not in str(files)
    movie = ET.parse(config.download_dir / files[1]).getroot()
    assert movie.findtext("title") == "A Day Out"
    assert movie.findtext("uniqueid") == "id-4711"
    assert [actor.text for actor in movie.findall("actor/name")] == [ANN, BOB]
    # A name in the free tags is never treated as a performer.
    assert movie.findtext("tag") == "Cy Tagged"


def test_other_sites_and_kinds_do_not_change(setup: Any) -> None:
    queue, _, library = setup
    title = "Ann_Example_-_A_Day_Out"
    assert finish(queue, add(queue, "plain"))[0] == [f"{title}.mp4"]
    assert finish(queue, add(queue, "plain", "audio"))[0] == [f"{title}.mp3"]
    assert finish(queue, add(queue, kind="audio"))[0][0] == f"{title}_(2).mp3"
    assert finish(queue, add(queue, "plain", "images"))[0] == [f"{title}/001.jpg"]
    # The setting can be switched for a site.
    library.change_site(queue.registry.get("demo/clips"), detailed_names=False)
    # Number 2 is not free: its .nfo belongs to the audio file above.
    assert finish(queue, add(queue))[0][0] == f"{title}_(3).mp4"


def test_taken_names_get_a_number(setup: Any, config: Config) -> None:
    queue, _, _ = setup
    root = config.download_dir
    (root / f"{GOOD}.mp4").write_text("mine")
    (root / f"{GOOD}_(2).nfo").write_text("mine")
    (root / f"{GOOD}_(3).mkv").write_text("mine")
    files = finish(queue, add(queue))[0]
    assert files == [f"{GOOD}_(4).mp4", f"{GOOD}_(4).nfo"]
    assert [p.read_text() for p in root.glob("*") if p.is_file() and "_(4)" not in p.name] == [
        "mine"
    ] * 3


def test_same_name_at_the_same_moment(setup: Any, config: Config) -> None:
    queue, loader, _ = setup
    for _ in range(5):
        loader.barrier = threading.Barrier(3)
        for files in finish(queue, *(add(queue) for _ in range(3))):
            assert len({Path(file).stem for file in files}) == 1
    found = [path for path in config.download_dir.iterdir() if path.is_file()]
    assert len(found) == 30 and all(path.stat().st_size for path in found)


def test_name_taken_while_finishing(
    setup: Any, config: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another program creates the .nfo between planning and moving."""
    queue, _, _ = setup
    root, plan = config.download_dir, queue._plan_moves

    def planned(*args: Any) -> None:
        plan(*args)
        (root / f"{GOOD}.nfo").write_text("")

    monkeypatch.setattr(queue, "_plan_moves", planned)
    assert finish(queue, add(queue))[0] == [f"{GOOD}_(2).mp4", f"{GOOD}_(2).nfo"]
    assert not (root / f"{GOOD}.mp4").exists()
    assert (root / f"{GOOD}.nfo").read_text() == ""


@pytest.mark.parametrize("taken", [False, True])
def test_crash_between_video_and_nfo(setup: Any, config: Config, db: Database, taken: bool) -> None:
    queue, _, _ = setup
    job = add(queue)
    finish(queue, job)
    root = config.download_dir
    work = config.work_dir / db.one("SELECT work_id FROM jobs")["work_id"]  # type: ignore[index]
    work.mkdir()
    (root / f"{GOOD}.nfo").rename(work / "media.nfo")
    if taken:
        (root / f"{GOOD}.nfo").write_text("mine")
    db.run("UPDATE jobs SET status = 'finishing'")
    queue._guard_finish(job["id"], 0)
    stem = f"{GOOD}_(2)" if taken else GOOD
    assert finish(queue, job)[0] == [f"{stem}.mp4", f"{stem}.nfo"]
    assert (root / f"{stem}.mp4").read_text() == "https://clips.example/1"
    assert "<movie>" in (root / f"{stem}.nfo").read_text()
    if taken:
        assert (root / f"{GOOD}.nfo").read_text() == "mine"


def test_moving_keeps_both_names_together(setup: Any, config: Config) -> None:
    queue, _, _ = setup
    root = config.download_dir
    first, second = add(queue), add(queue)
    finish(queue, first, second)
    (root / "new").mkdir()
    (root / "new" / f"{GOOD}.nfo").write_text("mine")
    queue.change_folder(second["id"], "new", None, "")
    queue.change_folder(first["id"], "new", None, "")
    assert queue.get(second["id"])["files"] == [f"new/{GOOD}_(2).mp4", f"new/{GOOD}_(2).nfo"]
    assert queue.get(first["id"])["files"] == [f"new/{GOOD}_(3).mp4", f"new/{GOOD}_(3).nfo"]
    assert (root / "new" / f"{GOOD}.nfo").read_text() == "mine"


def test_title_patterns(setup: Any, config: Config) -> None:
    queue, _, _ = setup
    site = queue.registry.get("demo/clips")
    assert site.clean_title("A Day Out - Clip Site") == "A Day Out"
    assert site.clean_title("Clip Site visits us") == "Clip Site visits us"
    assert (
        queue.registry.find("https://other.example/").clean_title("A | Clip Site")
        == "A | Clip Site"
    )
    broken = config.config_dir / "packages/broken/sites/x"
    broken.mkdir(parents=True)
    (broken.parents[1] / "package.toml").write_text('id = "broken"\napi = 1\n')
    (broken / "site.toml").write_text('urls=["x.example"]\nkinds=["video"]\ntitle_remove=["("]\n')
    manager = PackageManager(queue.db, SiteRegistry(), config.config_dir)
    assert re.search("x/site.toml is not valid", str(json.dumps(manager.all())))
