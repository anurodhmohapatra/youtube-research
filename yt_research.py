# /// script
# requires-python = ">=3.10"
# dependencies = ["yt-dlp[default]"]
# ///
"""Free YouTube research from public data. No API key, no credits.

  uv run yt_research.py search "budget travel india" --sort views --uploaded year --length medium
  uv run yt_research.py outliers "budget travel india" --min-score 3
  uv run yt_research.py channel @MrBeast --limit 30
  uv run yt_research.py video VIDEO_ID_OR_URL
  uv run yt_research.py transcript VIDEO_ID_OR_URL --lang en
  uv run yt_research.py keywords "budget travel"

Add --json or --csv to any command except transcript for machine-readable output.
"""
import argparse
import base64
import csv
import json
import re
import signal
import ssl
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import certifi
import yt_dlp

SORT = {"relevance": 0, "views": 3}
UPLOADED = {"today": 2, "week": 3, "month": 4, "year": 5}
LENGTH = {"short": 1, "long": 2, "medium": 3}
SHORTS_MAX_SECONDS = 180

# Python from python.org on a Mac comes without certificates, so add the ones installed with yt-dlp.
CERTIFICATES = ssl.create_default_context()
CERTIFICATES.load_verify_locations(certifi.where())


class Quiet:
    def debug(self, msg): pass
    def info(self, msg): pass
    def warning(self, msg): pass
    def error(self, msg): pass  # raised as DownloadError, reported in main()


def extract(url, limit=None, flat=True, **extra):
    opts = {
        "logger": Quiet(),
        "skip_download": True,
        "ignore_no_formats_error": True,
        "js_runtimes": {"deno": {}, "node": {}},
        # Lists only carry "3 weeks ago"; this turns it into an approximate timestamp.
        # Skipping the player JS is faster and only affects downloads, which we never do.
        "extractor_args": {"youtubetab": {"approximate_date": [""]}, "youtube": {"player_skip": ["js"]}},
        **extra,
    }
    if flat:
        opts["extract_flat"] = "in_playlist"
    if limit:
        opts["playlistend"] = limit
    with yt_dlp.YoutubeDL(opts) as ydl:
        return ydl.sanitize_info(ydl.extract_info(url, download=False))


def details(ref):
    """Full metadata from one video's own page."""
    v = extract(ref if ref.startswith("http") else f"https://www.youtube.com/watch?v={ref}", flat=False)
    if v.get("view_count") is None and not v.get("channel"):
        raise yt_dlp.utils.DownloadError(f"{ref}: video not found, private or blocked")
    return v


def try_details(ref):
    try:
        return details(ref)
    except yt_dlp.utils.DownloadError:
        return {}


def search_url(query, sort="relevance", uploaded=None, length=None):
    """Build a results URL using YouTube's own filter parameter (a tiny protobuf)."""
    filters = b""
    if uploaded:
        filters += bytes([0x08, UPLOADED[uploaded]])
    filters += bytes([0x10, 1])  # videos only
    if length:
        filters += bytes([0x18, LENGTH[length]])
    msg = bytes([0x08, SORT[sort], 0x12, len(filters)]) + filters
    return "https://www.youtube.com/results?" + urllib.parse.urlencode(
        {"search_query": query, "sp": base64.b64encode(msg).decode()})


def row(entry):
    ts = entry.get("timestamp")
    views = entry.get("view_count")
    days = max((time.time() - ts) / 86400, 1) if ts else None
    seconds = entry.get("duration")
    is_short = "/shorts/" in (entry.get("url") or "")
    return {
        "id": entry["id"],
        "title": entry.get("title"),
        "channel": entry.get("channel") or entry.get("uploader"),
        "channel_id": entry.get("channel_id"),
        "views": views,
        "views_per_day": round(views / days) if views is not None and days else None,
        "published_approx": time.strftime("%Y-%m-%d", time.gmtime(ts)) if ts else None,
        "seconds": int(seconds) if seconds else None,
        "short": is_short or bool(seconds and seconds <= SHORTS_MAX_SECONDS),
        "url": f"https://www.youtube.com/watch?v={entry['id']}",
    }


def search(args):
    url = search_url(args.query, args.sort, args.uploaded, args.length)
    rows = [row(e) for e in extract(url, args.limit)["entries"] if e and e.get("id")]
    return [r for r in rows
            if (r["views"] or 0) >= args.min_views
            and not (args.no_shorts and r["short"])]


def channel_base(ref):
    if ref.startswith("http"):
        # Accept a URL copied from any tab: .../@name/videos?view=0 -> .../@name
        return re.sub(r"/(featured|videos|shorts|streams|playlists|posts|community|about)$", "",
                      ref.split("?")[0].rstrip("/"))
    return "https://www.youtube.com/" + (f"channel/{ref}" if ref.startswith("UC") and len(ref) == 24
                                         else "@" + ref.lstrip("@"))


def channel_views(channel_id, tab):
    """{video id: views} for a channel's most recent uploads on one tab."""
    # Shorts lists have no view counts, so each Short needs its own request: use a smaller sample.
    info = extract(f"{channel_base(channel_id)}/{tab}", 30 if tab == "videos" else 8)
    entries = [e for e in info["entries"] if e]
    if tab == "shorts":
        entries = [{**e, "view_count": try_details(e["id"]).get("view_count")} for e in entries]
    return {e["id"]: e["view_count"] for e in entries if e.get("view_count") is not None}


def outliers(args):
    found = [r for r in search(args) if r["channel_id"] and r["views"]]
    rows = [r for r in found if r["short"] == args.shorts]
    tab = "shorts" if args.shorts else "videos"

    def baseline(channel_id):
        try:
            return channel_id, channel_views(channel_id, tab)
        except yt_dlp.utils.DownloadError:
            return channel_id, {}

    with ThreadPoolExecutor(4) as pool:
        recent = dict(pool.map(baseline, sorted({r["channel_id"] for r in rows})))
    out, skipped = [], 0
    for r in rows:
        others = [v for vid, v in recent[r["channel_id"]].items() if vid != r["id"]]
        if len(others) < 5 or not (median := statistics.median(others)):
            skipped += 1
            continue
        r["channel_median"] = round(median)
        r["score"] = round(r["views"] / median, 1)
        if r["score"] >= args.min_score:
            out.append(r)
    if len(found) > len(rows):
        print(f"Left out {len(found) - len(rows)} "
              + ("longer video(s)." if args.shorts else "Short(s): add --shorts to score those."), file=sys.stderr)
    if skipped:
        print(f"Skipped {skipped} video(s): fewer than 5 recent uploads to compare with.", file=sys.stderr)
    return sorted(out, key=lambda r: -r["score"])


def channel(args):
    info = extract(f"{channel_base(args.channel)}/{args.tab}", args.limit)
    rows = [row({**e, "channel": info.get("channel"), "channel_id": info.get("channel_id")})
            for e in info["entries"] if e]
    subs = info.get("channel_follower_count")
    if args.tab == "shorts":
        with ThreadPoolExecutor(4) as pool:
            full = list(pool.map(try_details, [r["id"] for r in rows]))
        for r, v in zip(rows, full):
            day = v.get("upload_date")
            r.update(row({**v, "id": r["id"], "channel": r["channel"], "title": r["title"]}), short=True,
                     published_approx=f"{day[:4]}-{day[4:6]}-{day[6:]}" if day else None)
            subs = subs or v.get("channel_follower_count")
    elif rows and subs is None:
        subs = try_details(rows[0]["id"]).get("channel_follower_count")
    views = [r["views"] for r in rows if r["views"] is not None]
    median = statistics.median(views) if views else 0
    for r in rows:
        r["score"] = round(r["views"] / median, 1) if median and r["views"] is not None else None
    print(f"{info.get('channel')} | {f'{subs:,}' if subs else 'unknown'} subscribers | median {median:,.0f} views "
          f"over last {len(views)} {args.tab}", file=sys.stderr)
    return rows


def video(args):
    v = details(args.video)
    views, likes = v.get("view_count"), v.get("like_count")
    return [{
        "id": v["id"], "title": v.get("title"), "channel": v.get("channel"),
        "subscribers": v.get("channel_follower_count"), "views": views, "likes": likes,
        "comments": v.get("comment_count"),
        "like_rate_pct": round(100 * likes / views, 2) if likes and views else None,
        "published": v.get("upload_date"), "seconds": v.get("duration"),
        "category": ", ".join(v.get("categories") or []), "tags": ", ".join(v.get("tags") or []),
        "chapters": len(v.get("chapters") or []), "thumbnail": v.get("thumbnail"),
        "description": v.get("description"),
    }]


def transcript_lines(ref, lang="en"):
    """(video metadata, [(seconds, text)])"""
    v = details(ref)
    manual, auto = v.get("subtitles") or {}, v.get("automatic_captions") or {}
    tracks = manual.get(lang) or auto.get(f"{lang}-orig") or auto.get(lang)
    if not tracks:
        spoken = [k for k in auto if k.endswith("-orig")]
        sys.exit(f"No '{lang}' transcript. Available: {', '.join([*manual, *spoken]) or 'none'}")
    url = next(t["url"] for t in tracks if t["ext"] == "json3")
    with yt_dlp.YoutubeDL({"logger": Quiet()}) as ydl:
        events = json.loads(ydl.urlopen(url).read())["events"]
    lines = [(e["tStartMs"] // 1000, "".join(s.get("utf8", "") for s in e.get("segs", [])).replace("\n", " ").strip())
             for e in events]
    return v, [(s, text) for s, text in lines if text]


def transcript(args):
    for at, text in transcript_lines(args.video, args.lang)[1]:
        print(f"[{at // 60:02d}:{at % 60:02d}] {text}")


def suggest(query, region):
    url = "https://suggestqueries.google.com/complete/search?" + urllib.parse.urlencode(
        {"client": "firefox", "ds": "yt", "q": query, "gl": region})
    with urllib.request.urlopen(url, timeout=15, context=CERTIFICATES) as resp:
        return json.loads(resp.read().decode(resp.headers.get_content_charset() or "utf-8"))[1]


def keywords(args):
    """YouTube autocomplete for the seed, then seed + a..z. Ideas only, not search volume."""
    queries = [args.query] + [f"{args.query} {c}" for c in "abcdefghijklmnopqrstuvwxyz"]
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda q: suggest(q, args.region), queries))
    seen = dict.fromkeys(k for r in results for k in r if k != args.query)
    return [{"keyword": k, "top_suggestion": k in results[0]} for k in seen]


def show(rows, args):
    if args.json:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
    elif not rows:
        print("No results.")
    elif args.csv:
        writer = csv.DictWriter(sys.stdout, rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    elif args.cmd == "video":
        for k, v in rows[0].items():
            print(f"{k:>14}: {v}")
    elif args.cmd == "keywords":
        for r in rows:
            print(("* " if r["top_suggestion"] else "  ") + r["keyword"])
    else:
        for r in rows:
            score = f"{r['score']:>6}x " if r.get("score") is not None else ""
            num = lambda v: f"{v:,}" if v is not None else "?"
            print(f"{score}{num(r['views']):>13} views ~{num(r['views_per_day']):>10}/day  "
                  f"~{r['published_approx'] or '?':10}  {(r['channel'] or '?')[:22]:22}  {r['title']}\n"
                  f"{'':>8}{r['url']}")


def main():
    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)  # quiet exit when piped into head
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    out = argparse.ArgumentParser(add_help=False)
    out.add_argument("--json", action="store_true")
    out.add_argument("--csv", action="store_true")
    find = argparse.ArgumentParser(add_help=False)
    find.add_argument("query")
    find.add_argument("--limit", type=int, default=20)
    find.add_argument("--sort", choices=SORT, default="relevance")
    find.add_argument("--uploaded", choices=UPLOADED, help="only videos from the last ...")
    find.add_argument("--length", choices=LENGTH)
    find.add_argument("--min-views", type=int, default=0)
    find.add_argument("--no-shorts", action="store_true")

    sub.add_parser("search", parents=[find, out]).set_defaults(fn=search)
    s = sub.add_parser("outliers", parents=[find, out])
    s.add_argument("--min-score", type=float, default=2)
    s.add_argument("--shorts", action="store_true", help="score Shorts instead of longer videos (slower)")
    s.set_defaults(fn=outliers)
    s = sub.add_parser("channel", parents=[out])
    s.add_argument("channel", help="@handle, channel ID or URL")
    s.add_argument("--tab", choices=["videos", "shorts"], default="videos")
    s.add_argument("--limit", type=int, default=30)
    s.set_defaults(fn=channel)
    s = sub.add_parser("video", parents=[out])
    s.add_argument("video")
    s.set_defaults(fn=video)
    s = sub.add_parser("keywords", parents=[out])
    s.add_argument("query")
    s.add_argument("--region", default="US", help="two-letter country code")
    s.set_defaults(fn=keywords)
    s = sub.add_parser("transcript")
    s.add_argument("video")
    s.add_argument("--lang", default="en")
    s.set_defaults(fn=transcript)

    args = p.parse_args()
    try:
        rows = args.fn(args)
    except (yt_dlp.utils.DownloadError, urllib.error.URLError) as e:
        sys.exit(str(e))
    if rows is not None:
        show(rows, args)


if __name__ == "__main__":
    main()
