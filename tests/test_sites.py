import unittest
from unittest import mock

from media_inbox import sites
from media_inbox.sites import sxypix, xnxx, yt_dlp


class VideoSiteTests(unittest.TestCase):
    def test_extract_video_links(self):
        page = (
            '<a href="/video12345/some-title" title="Video One">'
            '<img data-src="https://cdn.test/thumb.jpg"></a>'
            '<a href="/search/other" title="Search">Search</a>'
            '<a href="https://other.test/video/2" title="External">x</a>'
        )
        entries = yt_dlp.extract_video_links(page, "https://example.test/search")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["url"], "https://example.test/video12345/some-title")
        self.assertEqual(entries[0]["title"], "Video One")
        self.assertEqual(entries[0]["thumb"], "https://cdn.test/thumb.jpg")

    def test_detect_lists_disabled_returns_single(self):
        with (
            mock.patch.object(yt_dlp, "probe_ytdlp") as probe,
            mock.patch.object(yt_dlp, "fetch_page") as fetch,
        ):
            result = yt_dlp.resolve_url(
                "https://example.test/playlist?list=abc", detect_lists=False
            )
        self.assertEqual(result, {"kind": "single"})
        probe.assert_not_called()
        fetch.assert_not_called()

    def test_xnxx_profile_listing_paginates(self):
        profile_url = "https://www.xnxx.com/porn-maker/scout69_official"
        calls = []

        def fake_json(_parsed, slug, category, remote_page):
            calls.append((slug, category, remote_page))
            start = remote_page * 50
            end = min(75, start + 50)
            videos = [
                {
                    "id": index,
                    "eid": f"vid{index}",
                    "u": f"/prof-video-click/upload-straight/{slug}/token/video-{index}",
                    "tf": f"Video {index}",
                    "i": f"https://thumb.test/{index}.jpg",
                    "pn": "SCOUT69official",
                }
                for index in range(start, end)
            ]
            return {"nb_videos": 75, "nb_per_page": 50, "videos": videos}

        with mock.patch.object(xnxx, "_fetch_xnxx_profile_json", side_effect=fake_json):
            page = xnxx.list_xnxx_profile(profile_url, page=2, page_size=10)
            page_6 = xnxx.list_xnxx_profile(profile_url, page=6, page_size=10)
            page_8 = xnxx.list_xnxx_profile(profile_url, page=8, page_size=10)
        self.assertEqual(page["title"], "SCOUT69official")
        self.assertEqual(page["total"], 75)
        self.assertEqual(page["pages"], 8)
        self.assertEqual(page["page"], 2)
        self.assertEqual(
            [entry["id"] for entry in page["entries"]], [f"vid{i}" for i in range(10, 20)]
        )
        self.assertEqual(
            page["entries"][0]["url"],
            "https://www.xnxx.com/video-vid10/video-10",
        )
        self.assertEqual(page["entries"][0]["thumb"], "https://thumb.test/10.jpg")
        self.assertEqual(
            [entry["id"] for entry in page_6["entries"]], [f"vid{i}" for i in range(50, 60)]
        )
        self.assertEqual(
            [entry["id"] for entry in page_8["entries"]], [f"vid{i}" for i in range(70, 75)]
        )
        self.assertEqual(calls[0], ("scout69_official", "straight", 0))
        self.assertIn(("scout69_official", "straight", 1), calls)

    def test_xnxx_profile_all_collects_all_pages(self):
        profile_url = "https://www.xnxx.com/porn-maker/scout69_official/shemale"

        def fake_json(_parsed, slug, category, remote_page):
            self.assertEqual(category, "shemale")
            start = remote_page * 50
            end = min(65, start + 50)
            return {
                "nb_videos": 65,
                "nb_per_page": 50,
                "videos": [
                    {
                        "id": index,
                        "eid": f"clip{index}",
                        "u": f"/prof-video-click/x/{slug}/token/clip-{index}",
                        "tf": f"Clip {index}",
                        "i": "",
                        "pn": "SCOUT69official",
                    }
                    for index in range(start, end)
                ],
            }

        with mock.patch.object(xnxx, "_fetch_xnxx_profile_json", side_effect=fake_json):
            result = sites.resolve_url(profile_url, page=1, page_size=10)
            everything = sites.list_all(profile_url)
        self.assertEqual(result["kind"], "list")
        self.assertEqual(result["total"], 65)
        self.assertEqual(result["title"], "SCOUT69official (shemale)")
        self.assertEqual(len(result["entries"]), 10)
        self.assertEqual(everything["total"], 65)
        self.assertEqual(len(everything["entries"]), 65)
        self.assertEqual(everything["entries"][0]["id"], "clip0")
        self.assertEqual(everything["entries"][-1]["id"], "clip64")

    def test_site_registry_matches_modules(self):
        listing = sites.list_sites()
        self.assertEqual([item["id"] for item in listing], ["sxypix", "xnxx", "yt_dlp"])
        self.assertEqual(sites.preset_group_for_url("https://sxypix.com/s/Test"), "gallery")
        self.assertEqual(
            sites.preset_group_for_url("https://www.xnxx.com/porn-maker/scout69_official"),
            "ytdlp",
        )
        self.assertEqual(sites.preset_group_for_url("https://example.test/watch?v=1"), "ytdlp")
        self.assertIs(sites.match("https://sxypix.com/w/" + "a" * 32), sxypix)
        self.assertIs(sites.match("https://www.xnxx.com/porn-maker/foo"), xnxx)
        self.assertIs(sites.match("https://example.test/video/1"), yt_dlp)

    def test_probe_ytdlp_parses_playlist(self):
        output = '{"_type":"playlist","title":"My List","entries":[{"title":"One","url":"https://example.test/video/1"},{"title":"Two","url":"https://example.test/video/2"}]}'
        fake = mock.Mock(returncode=0, stdout=output)
        with mock.patch("subprocess.run", return_value=fake):
            result = yt_dlp.probe_ytdlp("https://example.test/playlist")
        self.assertEqual(result["kind"], "list")
        self.assertEqual(result["title"], "My List")
        self.assertEqual(
            [e["url"] for e in result["entries"]],
            ["https://example.test/video/1", "https://example.test/video/2"],
        )


class SxypixSiteTests(unittest.TestCase):
    def make_fake_module(self):
        template = [
            {"id": f"{i:032x}", "title": f"Gallery {i}", "thumb": f"https://thumb/{i}.jpg"}
            for i in range(1, 41)
        ]

        class Fake:
            @staticmethod
            def fetch_listing(url, page_num=None, with_thumbs=False):
                page = page_num or 1
                start = (page - 1) * 36
                return template[start : start + 36], page, 2, 40, "Overview"

        return Fake

    def test_check_url(self):
        self.assertEqual(
            sxypix.check_url("https://sxypix.com/s/Test/tag/1"), "https://sxypix.com/s/Test/tag/1"
        )
        with self.assertRaises(ValueError):
            sxypix.check_url("https://example.test/w/abc")

    def test_list_sxypix_ui_pagination_and_thumbs(self):
        with mock.patch.object(sxypix, "_load_sxypix", return_value=self.make_fake_module()):
            page = sxypix.list_sxypix("https://sxypix.com/s/Test", page=2, page_size=10)
        self.assertEqual(page["page"], 2)
        self.assertEqual(page["pages"], 4)
        self.assertEqual(page["total"], 40)
        self.assertEqual(len(page["entries"]), 10)
        first = page["entries"][0]
        self.assertEqual(first["title"], "Gallery 11")
        self.assertTrue(first["thumb"].startswith("https://thumb/"))
        self.assertEqual(first["url"], f"https://sxypix.com/w/{11:032x}")
        self.assertEqual(page["item_label"], "galleries")

    def test_list_sxypix_all_dedupes(self):
        with mock.patch.object(sxypix, "_load_sxypix", return_value=self.make_fake_module()):
            result = sxypix.list_sxypix_all("https://sxypix.com/s/Test")
        self.assertEqual(result["total"], 40)
        self.assertEqual(result["pages"], 2)
        self.assertEqual(len(result["entries"]), 40)
        self.assertEqual(result["entries"][-1]["title"], "Gallery 40")


if __name__ == "__main__":
    unittest.main()
