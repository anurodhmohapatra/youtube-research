# /// script
# requires-python = ">=3.10"
# dependencies = ["google-auth-oauthlib", "requests"]
# ///
"""Your own channel's private analytics, through Google's free YouTube Analytics API. Read-only.

One-time setup (see README.md), then:
  uv run yt_analytics.py login ~/Downloads/client_secret_XXXX.json
  uv run yt_analytics.py overview --days 28
  uv run yt_analytics.py videos --sort watch --limit 20
  uv run yt_analytics.py traffic            # where views come from
  uv run yt_analytics.py searches           # YouTube searches that led to your videos
  uv run yt_analytics.py retention VIDEO_ID_OR_URL
  uv run yt_analytics.py countries | devices | age | formats | daily

Several channels? Run login once for each and pick that channel on Google's page. Then add --channel @handle to any
report. "channels" lists the ones you have connected.

Reports take --days or --start/--end, --video ID for one video, and --json or --csv.
Sign-in files are kept in ~/.config/youtube-research, readable only by you.
"""
import argparse
import csv
import json
import os
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import google.auth.exceptions
import requests
from google.auth.transport.requests import AuthorizedSession
from google.oauth2.credentials import Credentials
from requests.adapters import HTTPAdapter, Retry

ANALYTICS = "https://youtubeanalytics.googleapis.com/v2/reports"
DATA = "https://www.googleapis.com/youtube/v3/"
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "youtube-research"
CLIENT, CHANNELS = CONFIG / "client_secret.json", CONFIG / "channels"
READ = ["https://www.googleapis.com/auth/yt-analytics.readonly", "https://www.googleapis.com/auth/youtube.readonly"]
MONEY = "https://www.googleapis.com/auth/yt-analytics-monetary.readonly"

LAG_DAYS = 3  # YouTube takes 48 to 72 hours to finish a day's numbers
COUNTING_CHANGES = {date(2026, 8, 27): "views now count from the first frame",
                    date(2026, 11, 16): "views and watch time now include people watching together on a TV"}

ACTIVITY = "views,engagedViews,estimatedMinutesWatched,averageViewDuration,averageViewPercentage"
SOURCE = "views,engagedViews,estimatedMinutesWatched"
REPORTS = {
    "videos": ("your top videos", {"dimensions": "video", "metrics": ACTIVITY + ",subscribersGained,likes,comments"}),
    "traffic": ("where views come from", {"dimensions": "insightTrafficSourceType", "metrics": SOURCE}),
    "searches": ("YouTube searches that led to your videos",
                 {"dimensions": "insightTrafficSourceDetail", "metrics": SOURCE,
                  "filters": "insightTrafficSourceType==YT_SEARCH"}),
    "countries": ("views by country", {"dimensions": "country", "metrics": ACTIVITY + ",subscribersGained"}),
    "devices": ("views by device", {"dimensions": "deviceType", "metrics": SOURCE}),
    "age": ("viewers by age and gender", {"dimensions": "ageGroup,gender", "metrics": "viewerPercentage"}),
    "formats": ("Shorts, long videos and live", {"dimensions": "creatorContentType", "metrics": ACTIVITY}),
    "daily": ("day by day", {"dimensions": "day", "metrics": ACTIVITY + ",subscribersGained,subscribersLost"}),
}
MAX_ROWS = {"videos": 200, "searches": 25}
SORT = {"views": "views", "watch": "estimatedMinutesWatched", "subs": "subscribersGained",
        "revenue": "estimatedRevenue"}


def save_private(path, text):
    CONFIG.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.parent.mkdir(exist_ok=True, mode=0o700)
    path.unlink(missing_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        f.write(text)


def login(args):
    from google_auth_oauthlib.flow import InstalledAppFlow
    from oauthlib.oauth2 import OAuth2Error
    if args.client:
        # A wildcard can match files from several setups: use the one downloaded last.
        newest = max((Path(f).expanduser() for f in args.client), key=lambda f: f.stat().st_mtime)
        print(f"Using {newest.name}. A private copy is kept, so you can delete the download.")
        text = newest.read_text()
        if "installed" not in json.loads(text):
            sys.exit("That file is not for a desktop app. Create the client again and choose 'Desktop app'.")
        save_private(CLIENT, text)
    if not CLIENT.exists():
        sys.exit("Pass the JSON file you downloaded from Google: login ~/Downloads/client_secret_XXXX.json")
    # Google lets people untick permissions; without this the library raises instead of telling us which.
    os.environ["OAUTHLIB_RELAX_TOKEN_SCOPE"] = "1"
    wanted = READ + ([MONEY] if args.revenue else [])
    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT), wanted)
    try:
        creds = flow.run_local_server(port=0, prompt="consent", timeout_seconds=300,
                                      success_message="Finished. You can close this tab and go back to Claude.")
    except AttributeError:  # how the library reports a timeout
        sys.exit("No sign-in after 5 minutes. Run login again when you are ready.\n"
                 "If Google said client_user_mismatch, see 'Brand Accounts and several Google accounts' in README.md.")
    except OAuth2Error as e:
        sys.exit(f"Google did not finish the sign-in: {e}")
    missing = set(wanted) - set(creds.granted_scopes or wanted)
    if missing:
        sys.exit("Not saved: some permissions were left unticked. Run login again and tick every box.")
    me = my_channel(open_session(creds))
    name = re.sub(r"[^\w.-]", "_", (me["snippet"].get("customUrl") or me["id"]).lstrip("@").lower())
    # Each file holds its own client details, so channels from different Google accounts can sit side by side.
    save_private(CHANNELS / f"{name}.json", creds.to_json())
    print(f"Signed in to {me['snippet']['title']} (@{name}). Connected channels: {', '.join(connected())}")


def connected():
    return ["@" + f.stem for f in sorted(CHANNELS.glob("*.json"))]


def channels(args):
    print("\n".join(connected()) or "No channels connected yet. Run login first.")


def open_session(creds):
    s = AuthorizedSession(creds)
    # Google's servers sometimes fail once and work on the next try.
    s.mount("https://", HTTPAdapter(max_retries=Retry(total=3, backoff_factor=1, raise_on_status=False,
                                                      status_forcelist=[500, 502, 503, 504])))
    return s


def session(args):
    names = connected()
    if not names:
        sys.exit("Not signed in yet. Run: yt_analytics.py login ~/Downloads/client_secret_XXXX.json")
    if args.channel:
        name = "@" + args.channel.lstrip("@").lower()
        if name not in names:
            sys.exit(f"{name} is not connected. Connected channels: {', '.join(names)}")
    elif len(names) > 1:
        sys.exit(f"Which channel? Add --channel with one of: {', '.join(names)}")
    else:
        name = names[0]
    return open_session(Credentials.from_authorized_user_file(str(CHANNELS / f"{name[1:]}.json")))


def get(s, url, **params):
    resp = s.get(url, params=params, timeout=30)
    if not resp.ok:
        try:
            message = resp.json()["error"]["message"]
        except (ValueError, KeyError, TypeError):
            message = resp.text[:300]
        sys.exit(f"Google refused the request ({resp.status_code}): {message}")
    return resp.json()


def query(s, start, end, **params):
    data = get(s, ANALYTICS, ids="channel==MINE", startDate=start, endDate=end, **params)
    names = [c["name"] for c in data["columnHeaders"]]
    return [dict(zip(names, r)) for r in data.get("rows") or []]


def my_channel(s):
    items = get(s, DATA + "channels", part="snippet,statistics", mine="true").get("items")
    if not items:
        sys.exit("This Google account has no YouTube channel. Sign in with the account that owns your channel.")
    return items[0]


def video_info(s, ids, part="snippet"):
    found = {}
    for i in range(0, len(ids), 50):
        for v in get(s, DATA + "videos", part=part, id=",".join(ids[i:i + 50])).get("items", []):
            found[v["id"]] = v
    return found


def video_id(ref):
    match = re.search(r"(?:v=|youtu\.be/|/shorts/|/live/|/embed/|^)([\w-]{11})(?:$|[?&#/])", ref)
    if not match:
        sys.exit(f"Not a YouTube video ID or link: {ref}")
    return match[1]


def period(args):
    end = args.end or date.today() - timedelta(days=LAG_DAYS)
    start = args.start or end - timedelta(days=args.days - 1)
    if start > end:
        sys.exit(f"The start date {start} is after the end date {end}.")
    return start, end


def has_revenue(s):
    return MONEY in (s.credentials.scopes or [])


def overview(args):
    s = session(args)
    start, end = period(args)
    length = end - start + timedelta(days=1)
    before = (start - length, start - timedelta(days=1))
    metrics = ACTIVITY + ",subscribersGained,subscribersLost,likes,comments,shares"
    if has_revenue(s):
        metrics += ",estimatedRevenue"
    extra = {"filters": f"video=={video_id(args.video)}"} if args.video else {}
    now, old = ((query(s, a, b, metrics=metrics, **extra) or [{}])[0] for a, b in ((start, end), before))
    me = my_channel(s)
    subs = me["statistics"].get("subscriberCount")
    print(f"{me['snippet']['title']} | {int(subs):,} subscribers" if subs else me["snippet"]["title"], file=sys.stderr)
    print(f"{start} to {end}, compared with {before[0]} to {before[1]}", file=sys.stderr)
    for day, what in COUNTING_CHANGES.items():
        if before[0] < day <= end:
            print(f"Note: on {day} YouTube changed its counting ({what}). engagedViews is the fairer comparison.",
                  file=sys.stderr)
    return [{"metric": m, "now": now.get(m, 0), "before": old.get(m, 0),
             "change_pct": round(100 * (now.get(m, 0) - old[m]) / old[m], 1) if old.get(m) else None}
            for m in metrics.split(",")]


def report(args):
    s = session(args)
    start, end = period(args)
    params = dict(REPORTS[args.cmd][1])
    if args.cmd == "videos":
        if args.sort == "revenue" and not has_revenue(s):
            sys.exit("Revenue needs one more permission. Run: yt_analytics.py login --revenue")
        if has_revenue(s):
            params["metrics"] += ",estimatedRevenue"
        params["sort"] = "-" + SORT[args.sort]
    elif args.cmd in ("daily", "age"):
        params["sort"] = params["dimensions"]
    else:
        params["sort"] = "-views"
    if args.cmd != "daily":
        params["maxResults"] = min(args.limit, MAX_ROWS.get(args.cmd, 200))
    if getattr(args, "video", None):
        params["filters"] = ";".join(filter(None, [params.get("filters"), f"video=={video_id(args.video)}"]))
    rows = query(s, start, end, **params)
    if args.cmd == "videos":
        info = video_info(s, [r["video"] for r in rows])
        rows = [{**r, "title": info[r["video"]]["snippet"]["title"] if r["video"] in info else "(deleted or private)"}
                for r in rows]
    print(f"{REPORTS[args.cmd][0]}, {start} to {end}", file=sys.stderr)
    if not rows and args.cmd in ("age", "searches"):
        print("YouTube hides this report when there are too few viewers. Try a longer period.", file=sys.stderr)
    return rows


def clock(seconds):
    m, sec = divmod(round(seconds), 60)
    return f"{m // 60}:{m % 60:02d}:{sec:02d}" if m >= 60 else f"{m}:{sec:02d}"


def retention(args):
    s = session(args)
    vid = video_id(args.video)
    video = video_info(s, [vid], "snippet,contentDetails").get(vid)
    if not video:
        sys.exit(f"Video {vid} was not found.")
    parts = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", video["contentDetails"]["duration"])
    d, h, m, sec = (int(x or 0) for x in parts.groups())
    length = d * 86400 + h * 3600 + m * 60 + sec
    # Retention covers the video's whole life unless dates are given.
    start = args.start or date.fromisoformat(video["snippet"]["publishedAt"][:10])
    end = args.end or max(date.today() - timedelta(days=LAG_DAYS), start)
    rows = query(s, start, end, dimensions="elapsedVideoTimeRatio", filters=f"video=={vid}",
                 metrics="audienceWatchRatio,relativeRetentionPerformance", sort="elapsedVideoTimeRatio")
    points = [{"time": clock(r["elapsedVideoTimeRatio"] * length),
               "watching_pct": round(100 * r["audienceWatchRatio"], 1),
               "vs_similar_videos": round(r["relativeRetentionPerformance"], 2)} for r in rows]
    print(f"{video['snippet']['title']} | {clock(length)} long", file=sys.stderr)
    if not points:
        print("No retention data: the video is too new, has too few views, or is not on your channel.", file=sys.stderr)
        return points
    falls = sorted(zip(points, points[1:]), key=lambda p: p[1]["watching_pct"] - p[0]["watching_pct"])[:3]
    print("Biggest drops: " + ", ".join(
        f"{a['time']} to {b['time']} ({b['watching_pct'] - a['watching_pct']:+.1f} points)" for a, b in falls
        if b["watching_pct"] < a["watching_pct"]), file=sys.stderr)
    print("vs_similar_videos: 0.5 is typical for videos of this length, 1 is best.", file=sys.stderr)
    return points if args.json or args.csv else points[::5]


def cell(name, value):
    if value is None:
        return "-"
    if name == "averageViewDuration":
        return clock(value)
    if isinstance(value, float):
        return f"{value:,.2f}".rstrip("0").rstrip(".")
    return f"{value:,}" if isinstance(value, int) else str(value)


def show(rows, args):
    if args.json:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
        return
    if not rows:
        print("No data for this period.")
        return
    if args.csv:
        writer = csv.DictWriter(sys.stdout, rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
        return
    names = list(rows[0])
    table = [names] + [[cell(r["metric"] if n in ("now", "before") else n, r[n]) for n in names] for r in rows]
    widths = [max(len(row[i]) for row in table) for i in range(len(names))]
    for row in table:
        print("  ".join(v.ljust(w) if isinstance(rows[0][n], str) else v.rjust(w)
                        for v, w, n in zip(row, widths, names)).rstrip())


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--channel", help="@handle, needed when several channels are connected")
    common.add_argument("--start", type=date.fromisoformat, help="YYYY-MM-DD")
    common.add_argument("--end", type=date.fromisoformat, help="YYYY-MM-DD")
    common.add_argument("--json", action="store_true")
    common.add_argument("--csv", action="store_true")

    c = sub.add_parser("login", help="connect your channel (opens Google's sign-in page)")
    c.add_argument("client", nargs="*", help="the JSON file downloaded from Google, needed the first time")
    c.add_argument("--revenue", action="store_true", help="also allow reading estimated revenue")
    c.set_defaults(fn=login)
    sub.add_parser("channels", help="list connected channels").set_defaults(fn=channels)
    c = sub.add_parser("overview", parents=[common], help="totals compared with the period before")
    c.add_argument("--days", type=int, default=28)
    c.add_argument("--video", help="only this video")
    c.set_defaults(fn=overview)
    for name, (about, _) in REPORTS.items():
        c = sub.add_parser(name, parents=[common], help=about)
        c.add_argument("--days", type=int, default=28)
        if name != "daily":
            c.add_argument("--limit", type=int, default=25)
        if name == "videos":
            c.add_argument("--sort", choices=SORT, default="views")
        else:
            c.add_argument("--video", help="only this video")
        c.set_defaults(fn=report)
    c = sub.add_parser("retention", parents=[common], help="where viewers leave one video")
    c.add_argument("video")
    c.set_defaults(fn=retention)

    args = p.parse_args()
    try:
        rows = args.fn(args)
    except google.auth.exceptions.RefreshError:
        sys.exit("Google no longer accepts the saved sign-in. Run: yt_analytics.py login")
    except (google.auth.exceptions.TransportError, requests.RequestException) as e:
        sys.exit(f"Could not reach Google: {e}")
    if rows is not None:
        show(rows, args)


if __name__ == "__main__":
    main()
