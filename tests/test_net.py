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
    assert net.safe_name('a/b: "c"?') == "a_b_c"
    assert net.safe_name("Live \U0001f525 in \uff34okyo \u200b1\ufe0f\u20e3") == "Live_in_Tokyo_1"
    assert (
        net.safe_name("Rock\u2019n\u2019Roll, Vol. 1 \u2013 (Live) & more\u2026")
        == "RocknRoll_Vol._1_-_Live_more"
    )
    assert net.safe_name("#One, Two!") == "One_Two"
    # Players such as car radios show other scripts as boxes.
    assert net.safe_name("Größe 1.5 हिन्दी 東京 Москва ٣") == "Groesse_1.5"
    assert net.safe_name("Âme \u2013 Déjà vu, e\u0301te\u0301") == "Ame_-_Deja_vu_ete"
    assert net.safe_name("Niccolò Łódź Ærø Þór Việt") == "Niccolo_Lodz_Aero_Thor_Viet"
    assert net.safe_name("Ärzte ÄRZTE GROẞ GROßE a\u0308 Ö") == "Aerzte_AERZTE_GROSS_GROSSE_ae_Oe"
    assert net.safe_name("OUT 组合 - 阿衣莫 - 鼓版 - FULL") == "OUT_-_FULL"
    assert net.safe_name("東京 - 夜") == "download"
    assert net.safe_name("..") == "download"
    assert net.safe_name("CON") == "_CON"
    assert len(net.safe_name("ü" * 300).encode()) <= 180


def test_host_is_the_same_with_and_without_www() -> None:
    # Choices are remembered by it, so both forms of an address must share them.
    assert net.host("https://www.Clips.example./1") == net.host("http://clips.example:80") != ""
    assert net.host("https://m.clips.example/") == "m.clips.example"
    # It is also used for old entries, which must never break a list.
    assert net.host("https://[broken") == net.host("") == ""


def test_folders() -> None:
    assert net.clean_folder(" Music//Live/ ") == "Music/Live"
    # Folders the user typed stay as they are.
    assert net.clean_folder("Rock & Pop, (Live)") == "Rock & Pop, (Live)"
    for bad in ("/etc", "a/../b", "C:\\x", ".media-inbox"):
        with pytest.raises(ValueError):
            net.clean_folder(bad)
