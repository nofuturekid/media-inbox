#!/usr/bin/env python3
"""sxypix-dl - download galleries from sxypix.com.

Examples:
  sxypix-dl 'https://sxypix.com/w/<ghash>?sk=PlanB&so=latest&sp=1'
  sxypix-dl URL1 URL2 URL3
  sxypix-dl --select 'https://sxypix.com/u/65ec9f7dab3f9'
  sxypix-dl --select 'https://sxypix.com/s/PlanB/latest/1'
  sxypix-dl --all 'https://sxypix.com/s/PlanB/latest/1'
  sxypix-dl --format jpg URL      # save as JPG
  sxypix-dl --format png URL      # save lossless as PNG
  (default format: WebP, unconverted; default output: current directory)
"""

import argparse
import concurrent.futures
import contextlib
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

_PACKAGE_ROOT = Path(__file__).resolve().parents[2]
if str(_PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(_PACKAGE_ROOT))


BASE = "https://sxypix.com"
DEFAULT_OUT = os.getcwd()
UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


def http(req, timeout=60):
    """Fetch bytes from an HTTP request."""
    req.add_header("User-Agent", UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def get_text(url, referer=None):
    """Fetch decoded text from a page URL."""
    req = urllib.request.Request(url)
    if referer:
        req.add_header("Referer", referer)
    return http(req).decode("utf-8", "replace")


def post_text(path, data, referer=BASE + "/"):
    """POST form data and return the decoded response."""
    body = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(BASE + path, data=body)
    req.add_header("X-Requested-With", "XMLHttpRequest")
    req.add_header("Referer", referer)
    req.add_header("Origin", BASE)
    return http(req).decode("utf-8", "replace")


def sanitize(name, maxlen=150):
    """Make a gallery title safe as a clean folder name."""
    if str(_PACKAGE_ROOT) not in sys.path:
        sys.path.insert(0, str(_PACKAGE_ROOT))
    # pylint: disable-next=import-outside-toplevel
    from media_inbox.naming import clean_name

    return clean_name(html.unescape(name), maxlen=maxlen) or "gallery"


def gallery_id_from_url(url):
    """Extract the normalized sxypix gallery hash from a URL."""
    url_text = url.strip()
    m = re.search(r"/w/([0-9a-f]{32})(?![0-9a-f])", url_text, re.IGNORECASE)
    if m:
        return m.group(1).lower()
    if re.fullmatch(r"[0-9a-f]{32}", url_text, re.IGNORECASE):
        return url_text.lower()
    raise ValueError(f"No gallery ID found in URL: {url}")


def fetch_gallery_info(url, ghash):
    """Fetch gallery title, account ID and first photo ID."""
    page = get_text(url)
    m = re.search(r"<title>(.*?)</title>", page, re.DOTALL)
    raw = html.unescape(m.group(1)) if m else ghash
    title = re.sub(r"\s*-\s*SxyPix\.com\s*$", "", raw).strip()
    title = re.sub(r"\s*\[\d+\s*pix\]", "", title).strip()
    aid = None
    m = re.search(r"data-aid='([0-9a-f]+)'", page)
    if m:
        aid = m.group(1)
    ref = f"{BASE}/w/{ghash}"
    # Fetch the first gallery page to get the first photo ID
    apg = json.loads(
        post_text(
            "/php/apg.php", {"mode": "w", "param": json.dumps({"page": 1, "ghash": ghash})}, ref
        )
    )
    joined = "\n".join(apg.get("r", []))
    if not aid:
        m = re.search(rf"/[0-9a-f]{{32}}/([0-9a-f]+)/{re.escape(ghash)}/", joined, re.IGNORECASE)
        if m:
            aid = m.group(1)
    m = re.search(r"data-photoid='([0-9a-f]+)'", joined)
    if not aid or not m:
        raise RuntimeError(f"Incomplete gallery metadata: {url}")
    return title, aid, m.group(1), ref


def fetch_image_list(ghash, aid, first_pid, referer):
    """Fetch the ordered list of full image URLs."""
    raw = post_text(
        "/php/gall.php",
        {"x": "x", "pid": first_pid, "aid": aid, "ghash": ghash, "width": 1400},
        referer,
    )
    data = json.loads(raw)
    chunks = ("\n".join(data.get("r", []))).split("<div class='gall_pix_el'")
    images = []
    for chunk in chunks[1:]:
        m = re.search(r"data-photoid='([0-9a-f]+)'", chunk)
        m2 = re.search(r"data-src='([^']+)'", chunk)
        if m and m2:
            u = m2.group(1)
            if u.startswith("//"):
                u = "https:" + u
            images.append((m.group(1), u))
    return images


def _unlink_quiet(path):
    """Remove a temporary file without masking the original error."""
    with contextlib.suppress(OSError):
        os.unlink(path)


def _convert_image(source, output, fmt):
    """Convert an image file into output, keeping the final replace atomic."""
    from PIL import Image  # pylint: disable=import-outside-toplevel

    with Image.open(source) as image:
        converted = image.convert("RGB")
        if fmt == "jpg":
            converted.save(output, "JPEG", quality=95)
        else:
            converted.save(output, "PNG")


def download_one(task):
    """Download and optionally convert a single image atomically."""
    idx, _total, url, dest, referer, fmt = task
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        return idx, "skip", None
    for attempt in range(3):
        tmp = dest + ".part"
        converted_tmp = dest + ".converted.part"
        try:
            req = urllib.request.Request(url)
            req.add_header("Referer", referer)
            blob = http(req)
            if not blob:
                raise RuntimeError("empty response")
            with open(tmp, "wb") as f:
                f.write(blob)
            if fmt == "webp":
                os.replace(tmp, dest)
            else:
                _convert_image(tmp, converted_tmp, fmt)
                os.replace(converted_tmp, dest)
            return idx, "ok", None
        except Exception as e:  # pylint: disable=broad-exception-caught
            if attempt == 2:
                return idx, "fail", str(e)
            time.sleep(1 + attempt)
        finally:
            _unlink_quiet(tmp)
            _unlink_quiet(converted_tmp)
    return idx, "fail", "unbekannt"


def _sentinel_ghash(folder):
    """Return the normalized ghash stored in a gallery sentinel, if readable."""
    sentinel = os.path.join(folder, ".sxypix.json")
    if not os.path.isfile(sentinel):
        return None
    try:
        with open(sentinel, encoding="utf-8") as handle:
            data = json.load(handle)
    except Exception:  # pylint: disable=broad-exception-caught
        return None
    if not isinstance(data, dict):
        return None
    value = data.get("ghash")
    return str(value).lower() if value else None


def _suffixed_name(title, suffix):
    """Return a safe folder name with a suffix that survives truncation."""
    base = sanitize(title)
    marker = " " + suffix
    trimmed = base[: max(1, 150 - len(marker))].rstrip(" .-_")
    return sanitize(trimmed + marker)


def _gallery_folder(out_root, title, ghash):
    """Pick a folder, reusing one only when its sentinel matches ghash."""
    base = os.path.join(out_root, sanitize(title))
    if _sentinel_ghash(base) == ghash:
        return base
    if not os.path.exists(base):
        return base
    candidate = os.path.join(out_root, _suffixed_name(title, ghash[:8]))
    counter = 2
    while os.path.exists(candidate) and _sentinel_ghash(candidate) != ghash:
        candidate = os.path.join(out_root, _suffixed_name(title, ghash[:8] + " " + str(counter)))
        counter += 1
    return candidate


def prepare_gallery(url, out_root, fmt):  # pylint: disable=too-many-locals
    """Resolve a gallery and prepare its download tasks."""
    ghash = gallery_id_from_url(url)
    title, aid, first_pid, referer = fetch_gallery_info(url, ghash)
    images = fetch_image_list(ghash, aid, first_pid, referer)
    if not images:
        raise RuntimeError(f"No images found in {url}")

    folder = _gallery_folder(out_root, title, ghash)
    sentinel = os.path.join(folder, ".sxypix.json")
    os.makedirs(folder, exist_ok=True)
    with open(sentinel, "w", encoding="utf-8") as f:
        json.dump(
            {"url": url, "ghash": ghash, "title": title, "count": len(images)},
            f,
            ensure_ascii=False,
            indent=2,
        )

    ext = "." + fmt
    width = max(3, len(str(len(images))))
    tasks = [
        (i + 1, len(images), u, os.path.join(folder, f"{i + 1:0{width}d}" + ext), referer, fmt)
        for i, (pid, u) in enumerate(images)
    ]
    print(f"{title}  ->  {folder}  ({len(images)} images)")
    return {"title": title, "total": len(images), "tasks": tasks, "ok": 0, "skip": 0, "fail": 0}


def run_gallery_jobs(jobs, workers):
    """Download prepared gallery jobs using parallel workers."""
    if not jobs:
        return 0
    multi = len(jobs) > 1
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        fut_map = {}
        for job in jobs:
            for t in job["tasks"]:
                fut_map[ex.submit(download_one, t)] = (job, t)
        for fut in concurrent.futures.as_completed(fut_map):
            job, t = fut_map[fut]
            idx, status, err = fut.result()
            if status == "ok":
                job["ok"] += 1
                if not multi:
                    print(f"  [{idx}/{job['total']}] downloaded")
            elif status == "skip":
                job["skip"] += 1
            else:
                job["fail"] += 1
                prefix = f"[{job['title']}] " if multi else "  "
                print(f"{prefix}[{idx}/{job['total']}] ERROR: {err}", file=sys.stderr)
    rc = 0
    for job in jobs:
        prefix = f"[{job['title']}] " if multi else "  "
        print(f"{prefix}done: {job['ok']} new, {job['skip']} present, {job['fail']} errors")
        if job["fail"]:
            rc = 1
    return rc


def download_galleries(urls, out_root, workers=4, fmt="webp"):
    """Prepare and download a list of gallery URLs."""
    jobs = []
    rc = 0
    for url in urls:
        try:
            jobs.append(prepare_gallery(url, out_root, fmt))
        except Exception as e:  # pylint: disable=broad-exception-caught
            print(f"Error for {url}: {e}", file=sys.stderr)
            rc = 1
    return rc | run_gallery_jobs(jobs, workers)


def download_gallery(url, out_root, workers=4, fmt="webp"):
    """Download a single gallery URL."""
    return download_galleries([url], out_root, workers=workers, fmt=fmt)


def parse_pp_obj(page):
    """Parse the page pagination object into a dictionary."""
    m = re.search(
        r"var pp_obj = \{mode:'([^']*)',param:(\{.*?\}),\s*total:(\d+),\s*gpp:(\d+)",
        page,
        re.DOTALL,
    )
    if not m:
        return None
    raw_param = m.group(2)
    # JS object (simple key/value pairs, single quotes) -> dict
    param = {}
    for mm in re.finditer(r"(\w+):\s*(?:'([^']*)'|([^,}\s]+))", raw_param):
        k, s, n = mm.group(1), mm.group(2), mm.group(3)
        if s is not None:
            param[k] = s
        else:
            try:
                param[k] = int(n)
            except ValueError:
                param[k] = n
    return {
        "mode": m.group(1),
        "param": param,
        "total": int(m.group(3)),
        "gpp": int(m.group(4)),
    }


def fetch_listing(url, page_num=None, with_thumbs=False):  # pylint: disable=too-many-locals
    """Fetch one overview listing page from sxypix."""
    page = get_text(url)
    cfg = parse_pp_obj(page)
    if not cfg:
        raise RuntimeError(f"No gallery overview found on this page: {url}")
    if page_num is not None:
        cfg["param"]["page"] = page_num
    cfg["param"].setdefault("page", 1)
    raw = post_text("/php/apg.php", {"mode": cfg["mode"], "param": json.dumps(cfg["param"])}, url)
    data = json.loads(raw)
    entries = []
    for s in data.get("r", []):
        m = re.search(
            r"<a href='/w/([0-9a-f]{32})[^']*'[^>]*title='([^']*)'",
            s,
            re.IGNORECASE,
        )
        if not m:
            continue
        entry_id = m.group(1).lower()
        if not with_thumbs:
            entries.append((entry_id, html.unescape(m.group(2))))
            continue
        thumb = ""
        tm = re.search(r"data-src='([^']+)'", s)
        if not tm:
            tm = re.search(r"contentURL' content='([^']+)'", s)
        if tm:
            thumb = tm.group(1)
            if thumb.startswith("//"):
                thumb = "https:" + thumb
        entries.append({"id": entry_id, "title": html.unescape(m.group(2)), "thumb": thumb})
    info = data.get("info", {})
    total = int(info.get("total", cfg["total"]))
    gpp = max(1, int(info.get("gpp") or cfg["gpp"] or 1))
    pp = cfg["param"]["page"]
    pages = max(1, (total + gpp - 1) // gpp)
    title = None
    mt = re.search(r"<title>(.*?)</title>", page, re.DOTALL)
    if mt:
        title = html.unescape(mt.group(1)).strip()
    return entries, pp, pages, total, title, gpp


def parse_selection(text, maxn):
    """Parse a numeric selection string into unique indices."""
    if text.strip().lower() in ("a", "all", "*"):
        return list(range(1, maxn + 1))
    nums = []
    for part in text.replace(",", " ").split():
        if "-" in part:
            a, b = part.split("-", 1)
            a, b = int(a), int(b)
            if a > b:
                a, b = b, a
            nums.extend(range(a, b + 1))
        else:
            nums.append(int(part))
    out = []
    seen = set()
    for n in nums:
        if n < 1 or n > maxn:
            raise ValueError(f"Invalid number: {n}")
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out


def _listing_page(url, page_num=None):
    """Return overview listing entries without the unused page-size field."""
    entries, page, pages, total, title, _gpp = fetch_listing(url, page_num)
    return entries, page, pages, total, title


def pick_mode(url, out_root, workers, fmt):  # pylint: disable=too-many-branches
    """Interactively select galleries from an overview."""
    page = 1
    while True:
        try:
            entries, page, pages, total, title = _listing_page(url, page)
        except Exception as e:  # pylint: disable=broad-exception-caught
            print(f"Error: {e}", file=sys.stderr)
            return 1
        print(f"\n=== {title or url} ===")
        print(f"Page {page}/{pages}, {total} galleries total\n")
        if not entries:
            print("(no entries)")
        for i, entry in enumerate(entries, 1):
            print(f"{i:3d}. {entry[1]}")
        try:
            sel = input(
                "\nSelect (e.g. 1 3 5-7, a=all on this page, A=ALL pages), n=next, p=prev, q=quit: "
            ).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if sel.lower() in ("q", "quit", "exit"):
            return 0
        if sel == "A" or sel.lower() in ("all-pages", "allpages", "everything", "**"):
            all_mode(url, out_root, workers, fmt)
            continue
        if sel.lower() == "n":
            if page < pages:
                page += 1
            else:
                print("Last page.")
            continue
        if sel.lower() == "p":
            if page > 1:
                page -= 1
            else:
                print("First page.")
            continue
        if not sel:
            continue
        try:
            chosen = parse_selection(sel, len(entries))
        except ValueError as e:
            print(f"Invalid selection: {e}")
            continue
        urls = [f"{BASE}/w/{entries[n - 1][0]}" for n in chosen]
        print(f"\n>>> Downloading {len(urls)} gallery/galleries")
        try:
            download_galleries(urls, out_root, workers=workers, fmt=fmt)
        except Exception as e:  # pylint: disable=broad-exception-caught
            print(f"Error: {e}", file=sys.stderr)


def all_mode(url, out_root, workers, fmt):
    """Download all galleries from every overview page."""
    try:
        entries, _page, pages, total, title = _listing_page(url, 1)
    except Exception as e:  # pylint: disable=broad-exception-caught
        print(f"Error: {e}", file=sys.stderr)
        return 1
    print(f"=== {title or url} ===")
    print(f"{total} galleries on {pages} page(s) - downloading all")
    rc = 0
    for p in range(1, pages + 1):
        try:
            entries, _p2, pages, total, title = _listing_page(url, p)
        except Exception as e:  # pylint: disable=broad-exception-caught
            print(f"Error on page {p}: {e}", file=sys.stderr)
            rc = 1
            continue
        urls = [f"{BASE}/w/{gid}" for gid, t in entries]
        if urls:
            print(f"\n--- Page {p}/{pages} ({len(urls)} galleries) ---")
            rc |= download_galleries(urls, out_root, workers=workers, fmt=fmt)
    return rc


def main():
    """Parse arguments, start the inbox and serve HTTP requests."""
    ap = argparse.ArgumentParser(description="Download galleries from sxypix.com", add_help=False)
    ap.add_argument("--help", action="help", help="Show this help message and exit")
    ap.add_argument(
        "urls",
        nargs="*",
        help="Gallery URL(s) (/w/...) or an overview URL (/u/..., /s/...) for --select/--all",
    )
    ap.add_argument(
        "--output",
        "--out",
        dest="out",
        default=os.getcwd(),
        metavar="DIR",
        help="Output directory (default: current directory)",
    )
    ap.add_argument(
        "--parallel",
        "--jobs",
        "--workers",
        dest="workers",
        type=int,
        default=8,
        metavar="N",
        help="Number of parallel downloads (default: 8)",
    )
    g = ap.add_mutually_exclusive_group()
    g.add_argument(
        "--format",
        dest="fmt",
        choices=("webp", "jpg", "png"),
        help="Image format: webp (default), jpg or png",
    )
    g.add_argument(
        "--webp",
        dest="fmt",
        action="store_const",
        const="webp",
        help="Save unconverted as WebP (same as --format webp)",
    )
    g.add_argument(
        "--jpg",
        dest="fmt",
        action="store_const",
        const="jpg",
        help="Save as JPG, quality 95 (same as --format jpg)",
    )
    g.add_argument(
        "--png",
        dest="fmt",
        action="store_const",
        const="png",
        help="Save lossless as PNG (same as --format png)",
    )
    ap.set_defaults(fmt="webp")
    ap.add_argument(
        "--select",
        "--pick",
        dest="pick",
        action="store_true",
        help="Interactively select galleries from an overview URL",
    )
    ap.add_argument(
        "--all", action="store_true", help="Download all galleries from an overview URL (all pages)"
    )
    args = ap.parse_args()
    if not args.urls:
        ap.print_help()
        return 0
    os.makedirs(args.out, exist_ok=True)
    rc = 0
    direct = []
    for url in args.urls:
        if re.search(r"/w/", url, re.IGNORECASE) or re.fullmatch(
            r"[0-9a-f]{32}", url, re.IGNORECASE
        ):
            if re.fullmatch(r"[0-9a-f]{32}", url, re.IGNORECASE):
                url = f"{BASE}/w/{url.lower()}"
            direct.append(url)
        elif args.all:
            rc |= all_mode(url, args.out, args.workers, args.fmt)
        else:
            rc |= pick_mode(url, args.out, args.workers, args.fmt)
    if direct:
        rc |= download_galleries(direct, args.out, workers=args.workers, fmt=args.fmt)
    return rc


if __name__ == "__main__":
    sys.exit(main())
