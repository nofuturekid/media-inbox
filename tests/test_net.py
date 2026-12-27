import pytest

from media_inbox import net


@pytest.mark.parametrize(
    "url",
    [
        "ftp://videos.example/a", "videos.example", "http://", "http://127.0.0.1/", "http://[::1]/",
        "http://192.168.1.4/x", "http://[::ffff:10.0.0.1]/", "http://169.254.169.254/",
        "http://localhost:8787/", "http://a.example/x y", "http://a.example:99999/",
    ],
)  # fmt: skip
def test_refused_links(url: str) -> None:
    with pytest.raises(ValueError):
        net.check_url(url)


def test_accepted_links() -> None:
    assert net.check_url(" https://videos.example/a?b=1 ") == "https://videos.example/a?b=1"
    assert net.check_url("http://127.0.0.1:1/", allow_private=True)


def test_file_names() -> None:
    assert net.safe_name('a/b: "c"?') == "a b c"
    assert net.safe_name("Live \U0001f525 in \uff34okyo \u200b1\ufe0f\u20e3") == "Live in Tokyo 1"
    assert (
        net.safe_name("Rock\u2019n\u2019Roll, Vol. 1 \u2013 (Live) & more\u2026")
        == "RocknRoll Vol. 1 - Live more"
    )
    assert net.safe_name("#One, Two!") == "One Two"
    # Players such as car radios show other scripts as boxes.
    assert net.safe_name("Größe 1.5 हिन्दी 東京 Москва ٣") == "Größe 1.5"
    assert net.safe_name("Âme \u2013 Déjà vu, e\u0301te\u0301") == "Âme - Déjà vu été"
    assert net.safe_name("OUT 组合 - 阿衣莫 - 鼓版 - FULL") == "OUT - FULL"
    assert net.safe_name("東京 - 夜") == "download"
    assert net.safe_name("..") == "download"
    assert net.safe_name("CON") == "_CON"
    assert len(net.safe_name("ü" * 300).encode()) <= 180


def test_folders() -> None:
    assert net.clean_folder(" Music//Live/ ") == "Music/Live"
    # Folders the user typed stay as they are.
    assert net.clean_folder("Rock & Pop, (Live)") == "Rock & Pop, (Live)"
    for bad in ("/etc", "a/../b", "C:\\x", ".media-inbox"):
        with pytest.raises(ValueError):
            net.clean_folder(bad)
