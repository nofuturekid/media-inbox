import json
import os
import tempfile
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from media_inbox.config import Config
from media_inbox.db import Database
from media_inbox.events import EventHub
from media_inbox.jobs import ACTIVE, FINISHED, AlreadyLoaded, JobQueue, Target
from media_inbox.loaders import Task
from media_inbox.sites import Context, SiteRegistry
from media_inbox.users import Users

from .conftest import wait_for

URL = "https://videos.example/"


class FakeLoader:
    """Writes one byte per step and waits while ``hold`` is set."""

    def __init__(self) -> None:
        self.address = ""
        self.hold = False
        self.error = ""
        self.media_id = ""
        self.resumed_at: list[int] = []

    def load(self, task: Task) -> list[Path]:
        path = task.work / "media.mp4"
        self.resumed_at.append(path.stat().st_size if path.exists() else 0)
        details = {"address": self.address} if self.address else {}
        task.report(title="A: title", media_id=self.media_id or task.url, details=details)
        with path.open("ab") as file:
            file.write(b"x")
        while self.hold:
            task.stop.wait(0.01)
            task.check_stop()
        if self.error:
            raise RuntimeError(self.error)
        return [path]


@pytest.fixture
def loader() -> FakeLoader:
    return FakeLoader()


@pytest.fixture
def make(db: Database, config: Config, loader: FakeLoader) -> Any:
    Users(db)
    queues = []

    def create() -> JobQueue:
        queue = JobQueue(
            db, config, SiteRegistry(), Context(False, lambda _: {}), EventHub(),
            {"video": loader, "audio": loader, "images": loader},
        )  # fmt: skip
        queues.append(queue)
        queue.start()
        return queue

    yield create
    for queue in queues:
        queue.close()


def status(queue: JobQueue, job: dict[str, Any], expected: str) -> Callable[[], bool]:
    return lambda: queue.get(job["id"])["status"] == expected and job["id"] not in queue._runs


def add_finishing(db: Database) -> None:
    """A job that was interrupted between planning and moving its file."""
    db.run(
        "INSERT INTO jobs (id, work_id, user_id, url, site_id, kind, title, status, position, "
        "moves, created_at) "
        "VALUES (1, 'w1', 1, 'u', 'generic', 'video', 'T', 'finishing', 1, ?, 1)",
        json.dumps([["media.mp4", "T.mp4"]]),
    )


def add(queue: JobQueue, name: str = "a", **kwargs: Any) -> dict[str, Any]:
    return queue.add(1, URL + name, kwargs.pop("kind", "video"), **kwargs)


def test_download(make: Any, config: Config, db: Database) -> None:
    queue = make()
    job = add(queue, target=Target("Films"))
    wait_for(status(queue, job, "done"))
    done = queue.get(job["id"])
    assert done["files"] == ["Films/A_title.mp4"]
    assert (config.download_dir / "Films/A_title.mp4").read_bytes() == b"x"
    assert list(config.work_dir.iterdir()) == []
    assert tuple(db.one("SELECT downloads, failed, bytes FROM stats")) == (1, 0, 1)
    with pytest.raises(AlreadyLoaded):
        add(queue)
    second = add(queue, target=Target("Films"), again=True)
    wait_for(status(queue, second, "done"))
    assert queue.get(second["id"])["files"] == ["Films/A_title_(2).mp4"]


def test_restart_continues_running_and_keeps_paused(
    make: Any, loader: FakeLoader, db: Database
) -> None:
    db.save_setting("parallel", 1)
    loader.hold = True
    queue = make()
    first, second, third = add(queue, "1"), add(queue, "2"), add(queue, "3")
    queue.pause(second["id"])
    wait_for(lambda: loader.resumed_at)
    queue.close()
    assert queue.get(first["id"])["status"] == "queued"
    loader.hold = False
    queue = make()
    wait_for(status(queue, third, "done"))
    assert loader.resumed_at[:2] == [0, 1]
    assert queue.get(first["id"])["finished_at"] < queue.get(third["id"])["finished_at"]
    assert queue.get(second["id"])["status"] == "paused"
    queue.resume(second["id"])
    wait_for(status(queue, second, "done"))


def test_pause_resume_cancel(make: Any, loader: FakeLoader, config: Config) -> None:
    loader.hold = True
    queue = make()
    job = add(queue)
    wait_for(lambda: loader.resumed_at)
    queue.pause(job["id"])
    wait_for(status(queue, job, "paused"))
    queue.resume(job["id"])
    wait_for(lambda: loader.resumed_at == [0, 1])
    queue.cancel(job["id"])
    wait_for(status(queue, job, "canceled"))
    assert list(config.work_dir.iterdir()) == []
    with pytest.raises(ValueError):
        queue.pause(job["id"])


@pytest.mark.parametrize("moved", [False, True])
def test_crash_while_moving(make: Any, config: Config, db: Database, moved: bool) -> None:
    """The plan was stored, but the app died before or after the file was moved."""
    work = config.work_dir / "w1"
    work.mkdir(parents=True)
    (config.download_dir / "T.mp4").write_bytes(b"data" if moved else b"")
    if not moved:
        (work / "media.mp4").write_bytes(b"data")
    add_finishing(db)
    queue = make()
    assert queue.get(1)["status"] == "done"
    assert [p.name for p in config.download_dir.iterdir() if p.is_file()] == ["T.mp4"]
    assert (config.download_dir / "T.mp4").read_bytes() == b"data"


def test_existing_files_are_never_overwritten(make: Any, config: Config, db: Database) -> None:
    work = config.work_dir / "w1"
    work.mkdir(parents=True)
    (work / "media.mp4").write_bytes(b"new")
    (config.download_dir / "T.mp4").write_bytes(b"old")
    add_finishing(db)
    queue = make()
    assert queue.get(1)["files"] == ["T_(2).mp4"]
    assert (config.download_dir / "T.mp4").read_bytes() == b"old"


def test_failure_and_retry(make: Any, loader: FakeLoader, db: Database) -> None:
    loader.error = "Access denied"
    queue = make()
    job = add(queue)
    wait_for(status(queue, job, "failed"))
    assert queue.get(job["id"])["error"] == "Access denied"
    loader.error = ""
    queue.resume(job["id"])
    wait_for(status(queue, job, "done"))
    assert tuple(db.one("SELECT downloads, failed FROM stats")) == (1, 1)


def test_delete(make: Any, config: Config) -> None:
    queue = make()
    jobs = [add(queue, name) for name in "abc"]
    for job in jobs:
        wait_for(status(queue, job, "done"))
    queue.delete(jobs[0]["id"])
    queue.delete(jobs[1]["id"], files=True)
    queue.delete(jobs[2]["id"], forget=True)
    assert len([p for p in config.download_dir.iterdir() if p.is_file()]) == 2
    with pytest.raises(AlreadyLoaded):
        add(queue, "a")
    add(queue, "b")
    add(queue, "c")


def test_the_last_progress_and_the_conversion_are_always_shown(
    make: Any, loader: FakeLoader
) -> None:
    queue = make()
    loader.hold = True
    job = add(queue)
    wait_for(lambda: job["id"] in queue._runs)
    run = queue._runs[job["id"]]
    # Three reports within a second: only the one in the middle may be left out.
    for progress in (0.3, 0.35, 1):
        queue._report(job["id"], run, {"progress": progress, "speed": 5, "step": ""})
    assert queue.get(job["id"])["progress"] == 1
    queue._report(job["id"], run, {"progress": 1, "speed": 0, "step": "converting"})
    shown = queue.get(job["id"])
    assert (shown["step"], shown["speed"]) == ("converting", 0)
    loader.hold = False
    wait_for(status(queue, job, "done"))
    assert queue.get(job["id"])["step"] == ""


def test_delete_right_after_finishing(make: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    queue = make()
    errors: list[Any] = []
    monkeypatch.setattr(threading, "excepthook", errors.append)
    changed, deleting = queue._changed, []

    def delete_first(job_id: int) -> Any:
        if job_id not in queue._runs and queue._row(job_id)["status"] == "done" and not deleting:
            deleting.append(threading.Thread(target=queue.delete, args=(job_id,)))
            deleting[0].start()
            # Long enough for the deletion, if nothing holds it back.
            deleting[0].join(0.5)
        return changed(job_id)

    monkeypatch.setattr(queue, "_changed", delete_first)
    job = add(queue)
    wait_for(lambda: deleting and not deleting[0].is_alive())
    wait_for(lambda: job["id"] not in queue._threads)
    assert errors == []
    with pytest.raises(LookupError):
        queue.get(job["id"])


def test_order(make: Any, loader: FakeLoader, db: Database) -> None:
    db.save_setting("parallel", 1)
    loader.hold = True
    queue = make()
    jobs = [add(queue, name) for name in "abc"]
    wait_for(lambda: loader.resumed_at)
    queue.move_to_front(jobs[2]["id"])
    loader.hold = False
    for job in jobs:
        wait_for(status(queue, job, "done"))
    assert queue.get(jobs[2]["id"])["finished_at"] < queue.get(jobs[1]["id"])["finished_at"]


def test_invalid_downloads(make: Any) -> None:
    queue = make()
    with pytest.raises(ValueError):
        add(queue, options={"exec": "id"})
    with pytest.raises(ValueError):
        add(queue, target=Target("../x"))
    with pytest.raises(ValueError):
        add(queue, kind="images")  # Only a package can offer them.


def add_playlist(queue: JobQueue, count: int = 4, name: str = "p") -> dict[str, Any]:
    entries = [(f"{URL}{name}{number}", f"Part {number}", "") for number in range(count)]
    return queue.add_group(1, URL + name, "Playlist", entries, "video")


def order(queue: JobQueue) -> list[int]:
    return [job["id"] for job in queue.find(ACTIVE)]


def test_group_is_one_line_with_a_summary(make: Any, loader: FakeLoader) -> None:
    loader.hold = True
    queue = make()
    done = add(queue, "p0")
    loader.hold = False
    wait_for(status(queue, done, "done"))
    loader.hold = True
    result = add_playlist(queue)
    assert result["skipped"] == 1
    group = result["group"]["id"]
    wait_for(lambda: queue.group(group)["running"] == 3)
    assert queue.group(group)["total"] == 3
    assert queue.find(ACTIVE, group=0) == []
    assert [job["title"] for job in queue.find(ACTIVE, group=group)]
    queue.change_group(group, "pause")
    wait_for(lambda: queue.group(group)["paused"] == 3 and not queue._runs)
    loader.hold = False
    queue.change_group(group, "resume")
    wait_for(lambda: queue.group(group)["done"] == 3 and not queue._runs)
    assert queue.group(group)["progress"] == 1
    # The history shows the same group and its parts.
    assert queue.group(group)["finished_at"]
    assert len(queue.find(FINISHED, group=group)) == 3
    queue.delete_group(group)
    assert queue.groups() == []


def test_load_now_makes_room(make: Any, loader: FakeLoader, db: Database) -> None:
    db.save_setting("parallel", 2)
    loader.hold = True
    queue = make()
    group = add_playlist(queue)["group"]["id"]
    wait_for(lambda: queue.group(group)["running"] == 2)
    jobs = order(queue)
    urgent = add(queue, "urgent")
    queue.load_now(urgent["id"])
    wait_for(lambda: urgent["id"] in queue._runs and len(queue._runs) == 2)
    # The later of the two made room, and is the next one to continue.
    assert queue.get(jobs[0])["status"] == "running"
    assert queue.get(jobs[1])["status"] == "queued"
    assert order(queue) == [urgent["id"], *jobs]
    loader.hold = False
    wait_for(lambda: queue.group(group)["done"] == 4 and not queue._runs)
    assert 1 in loader.resumed_at


def test_order_can_be_changed(make: Any, loader: FakeLoader, db: Database) -> None:
    db.save_setting("parallel", 1)
    loader.hold = True
    queue = make()
    first = add(queue, "first")["id"]
    group = add_playlist(queue, 3)["group"]["id"]
    last = add(queue, "last")["id"]
    parts = queue.group_jobs(group)
    queue.move([last], before=queue.first_waiting(group))
    assert order(queue) == [first, last, *parts]
    queue.move([parts[2]], before=parts[0])
    assert order(queue) == [first, last, parts[2], parts[0], parts[1]]
    queue.move([last])
    assert order(queue)[-1] == last
    queue.change_group(group, "front")
    assert order(queue) == [parts[2], parts[0], parts[1], first, last]
    with pytest.raises(LookupError):
        queue.move([999])


def test_work_folder_on_another_file_system(
    db: Database, config: Config, loader: FakeLoader
) -> None:
    Users(db)
    with tempfile.TemporaryDirectory(dir="/dev/shm") as other:
        config = replace(config, work_root=Path(other))
        assert os.stat(other).st_dev != os.stat(config.download_dir).st_dev
        queue = JobQueue(
            db, config, SiteRegistry(), Context(False, lambda _: {}), EventHub(), {"video": loader}
        )
        queue.start()
        job = add(queue)
        wait_for(status(queue, job, "done"))
        queue.close()
    # Nothing but the finished file ever appears in the download folder.
    assert [path.name for path in config.download_dir.iterdir()] == ["A_title.mp4"]


def test_same_link_twice_in_a_row(make: Any, loader: FakeLoader) -> None:
    loader.hold = True
    queue = make()
    first = add(queue)
    for state in ("running", "paused"):
        wait_for(lambda state=state: queue.get(first["id"])["status"] == state)  # type: ignore[misc]
        with pytest.raises(AlreadyLoaded) as caught:
            add(queue)
        assert caught.value.queued
        if state == "running":
            queue.pause(first["id"])
    assert add_playlist(queue, 1, name="a")["skipped"] == 0
    assert queue.add_group(1, URL, "x", [(URL + "a", "", "")], "video")["group"] is None
    assert add(queue, kind="audio")["id"]
    assert add(queue, again=True)["id"]


def test_link_shared_twice_at_the_same_moment(make: Any, loader: FakeLoader) -> None:
    loader.hold = True
    queue = make()

    def attempt(_: int) -> bool:
        try:
            return bool(add(queue))
        except AlreadyLoaded:
            return False

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(attempt, range(8))) == 1


@pytest.mark.parametrize("together", [True, False])
def test_same_media_under_two_addresses(
    make: Any, loader: FakeLoader, config: Config, db: Database, together: bool
) -> None:
    loader.media_id = "42"
    loader.hold = together
    queue = make()
    first = add(queue, "watch")
    if not together:
        wait_for(status(queue, first, "done"))
    second = add(queue, "short")
    wait_for(status(queue, second, "canceled"))
    assert "another address" in queue.get(second["id"])["error"]
    loader.hold = False
    wait_for(status(queue, first, "done"))
    assert queue.known_media("generic", [(URL, ""), (URL, "42")]) == [[], ["video"]]
    # Another unknown site may use the same id for something else.
    other = queue.add(1, "https://other.example/42", "video")
    wait_for(status(queue, other, "done"))
    # The user wants it anyway.
    queue.resume(second["id"])
    wait_for(status(queue, second, "done"))


def test_short_address_of_the_same_media(make: Any, loader: FakeLoader, db: Database) -> None:
    """A phone shares short links on a host of their own; the page has another address."""
    queue = make()
    loader.media_id, loader.address = "42", "https://www.videos.example/watch/42"
    first = queue.add(1, "https://v.example/42", "video")
    wait_for(status(queue, first, "done"))
    loader.address = ""
    second = add(queue, "watch/42")
    wait_for(status(queue, second, "canceled"))
    # Both count for the same site, and "www." makes no other one.
    assert [tuple(row) for row in db.all("SELECT site_id, downloads FROM stats")] == [
        ("videos.example", 1)
    ]


class ConvertingLoader:
    """Downloads at once and converts until the job is released."""

    def __init__(self) -> None:
        self.converting: list[str] = []
        self.finish: set[str] = set()
        self.most = 0
        self.lock = threading.Lock()

    def load(self, task: Task) -> list[Path]:
        name = task.url.rsplit("/", 1)[-1]
        path = task.work / "source.mp4"
        path.write_bytes(b"x")
        with task.conversion():
            task.converting()
            with self.lock:
                self.converting.append(name)
                self.most = max(self.most, len(self.converting))
            try:
                while name not in self.finish:
                    task.stop.wait(0.01)
                    task.check_stop()
            finally:
                with self.lock:
                    self.converting.remove(name)
        return [path]


def steps(queue: JobQueue, jobs: dict[str, dict[str, Any]]) -> dict[str, str]:
    found = {name: queue.get(job["id"]) for name, job in jobs.items()}
    return {name: job["step"] or job["status"] for name, job in found.items()}


@pytest.fixture
def converting(make: Any, db: Database) -> Any:
    """A queue with one place for downloads and one for conversions."""
    db.save_setting("parallel", 1)
    db.save_setting("conversions", 1)
    queue = make()
    queue.loaders = {"audio": (loader := ConvertingLoader())}
    return queue, loader


def test_downloads_go_on_while_others_are_converted(converting: Any, db: Database) -> None:
    queue, loader = converting
    jobs = {name: add(queue, name, kind="audio") for name in "abcd"}
    # b is loaded although a is still being converted. c is not: the disk would only fill up.
    expected = {"a": "converting", "b": "waiting", "c": "queued", "d": "queued"}
    wait_for(lambda: steps(queue, jobs) == expected)
    loader.finish.add("a")
    expected = {"a": "done", "b": "converting", "c": "waiting", "d": "queued"}
    wait_for(lambda: steps(queue, jobs) == expected)
    assert loader.most == 1
    # A higher limit helps at once.
    db.save_setting("conversions", 2)
    queue.wake()
    wait_for(lambda: steps(queue, jobs) == {**expected, "c": "converting", "d": "waiting"})
    loader.finish.update("bcd")
    wait_for(lambda: set(steps(queue, jobs).values()) == {"done"})
    assert loader.most == 2


def test_waiting_for_conversion_can_be_stopped(converting: Any) -> None:
    queue, loader = converting
    jobs = {name: add(queue, name, kind="audio") for name in "abc"}
    wait_for(lambda: steps(queue, jobs) == {"a": "converting", "b": "waiting", "c": "queued"})
    queue.pause(jobs["b"]["id"])
    wait_for(lambda: steps(queue, jobs) == {"a": "converting", "b": "paused", "c": "waiting"})
    queue.cancel(jobs["c"]["id"])
    wait_for(status(queue, jobs["c"], "canceled"))
    queue.resume(jobs["b"]["id"])
    loader.finish.update("ab")
    wait_for(status(queue, jobs["b"], "done"))


def test_load_now_does_not_wait_for_conversions(converting: Any) -> None:
    queue, loader = converting
    jobs = {name: add(queue, name, kind="audio") for name in "abcd"}
    wait_for(lambda: steps(queue, jobs)["b"] == "waiting")
    queue.load_now(jobs["d"]["id"])
    # It is also the next one to be converted.
    wait_for(lambda: steps(queue, jobs)["d"] == "waiting")
    loader.finish.add("a")
    wait_for(lambda: steps(queue, jobs)["d"] == "converting")
    assert steps(queue, jobs)["b"] == "waiting"


def test_restart_while_waiting_for_conversion(converting: Any, make: Any, db: Database) -> None:
    queue, loader = converting
    jobs = {name: add(queue, name, kind="audio") for name in "ab"}
    wait_for(lambda: steps(queue, jobs) == {"a": "converting", "b": "waiting"})
    queue.close()
    assert {row["status"] for row in db.all("SELECT status FROM jobs")} == {"queued"}
    loader.finish.update("ab")
    queue = make()
    queue.loaders = {"audio": loader}
    wait_for(lambda: set(steps(queue, jobs).values()) == {"done"})
