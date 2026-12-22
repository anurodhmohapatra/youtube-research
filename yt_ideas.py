# /// script
# requires-python = ">=3.10"
# dependencies = ["yt-dlp[default]"]
# ///
"""Keyword scores, rival tracking and video ideas from free public data. No API key.

  uv run yt_ideas.py score "sourdough bread" "no knead bread"
  uv run yt_ideas.py watch add @rival1 @rival2 --topic "sourdough bread"
  uv run yt_ideas.py watch                  # list what you follow
  uv run yt_ideas.py watch remove @rival1
  uv run yt_ideas.py rivals                 # which rival videos are taking off
  uv run yt_ideas.py ideas                  # keywords, proven videos and rivals in one report

Add --json for machine-readable output. What you follow is kept in ~/.local/share/youtube-research.
"""
import argparse
import http.cookiejar
import json
import math
import os
import sqlite3
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yt_dlp

import yt_research as yt

DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "youtube-research"
# Google Trends only compares keywords with each other, so every request includes this steady, mid-sized
# search. It scores 50, which keeps scores comparable between days and topics.
YARDSTICK = "how to draw a cat"
DAY = 86400


def database():
    DATA.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DATA / "research.db")
    db.executescript("""
        create table if not exists channels (id text primary key, name text, median real);
        create table if not exists topics (topic text primary key);
        create table if not exists videos (id text primary key, channel_id text, title text, published int);
        create table if not exists snapshots (video_id text, at int, views int, primary key (video_id, at));
        create table if not exists demand (keyword text, region text, at int, ratio real, trend real,
                                           primary key (keyword, region));
        create table if not exists seen (video_id text primary key);
    """)
    return db


# Keyword scores

class Trends:
    """YouTube search interest from Google Trends."""

    def __init__(self, region):
        self.region = region
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
            urllib.request.HTTPSHandler(context=yt.CERTIFICATES))
        self.opener.addheaders = [("User-Agent", "Mozilla/5.0")]
        self.fetch("https://trends.google.com/trends/?geo=US")

    def fetch(self, url, **params):
        if params:
            url += "?" + urllib.parse.urlencode({"hl": "en-US", "tz": 0, **params})
        for wait in (5, 15, None):
            try:
                with self.opener.open(url, timeout=20) as resp:
                    return resp.read().decode()
            except urllib.error.HTTPError as e:
                if e.code != 429 or wait is None:
                    raise
                time.sleep(wait)

    def weekly(self, keywords):
        """{keyword: weekly interest over the past year}, 100 being the highest point of any of them."""
        ask = {"comparisonItem": [{"keyword": k, "geo": self.region, "time": "today 12-m"} for k in keywords],
               "category": 0, "property": "youtube"}
        text = self.fetch("https://trends.google.com/trends/api/explore", req=json.dumps(ask))
        chart = next(w for w in json.loads(text[text.index("{"):])["widgets"] if w["id"] == "TIMESERIES")
        text = self.fetch("https://trends.google.com/trends/api/widgetdata/multiline",
                          req=json.dumps(chart["request"]), token=chart["token"])
        weeks = [w["value"] for w in json.loads(text[text.index("{"):])["default"]["timelineData"]
                 if not w.get("isPartial")]
        return {k: [w[i] for w in weeks] for i, k in enumerate(keywords)}


def measure_demand(db, keywords, region):
    """{keyword: (interest relative to the yardstick, recent change in %)}. Results are reused for a day."""
    found = {}
    for k in keywords:
        hit = db.execute("select ratio, trend from demand where keyword = ? and region = ? and at > ?",
                         (k, region, time.time() - DAY)).fetchone()
        if hit:
            found[k] = hit
    todo = [k for k in keywords if k not in found and k != YARDSTICK]
    if not todo:
        return found
    try:
        trends = Trends(region)
        batches = [todo[i:i + 4] for i in range(0, len(todo), 4)]
        while batches:
            batch = batches.pop(0)
            weekly = trends.weekly([YARDSTICK, *batch])
            base = statistics.mean(weekly[YARDSTICK] or [0])
            for k in batch:
                average = statistics.mean(weekly[k] or [0])
                if len(batch) > 1 and average < 1 and base < 50:
                    batches.append([k])  # drowned out by a much bigger keyword: measure it alone
                    continue
                ratio = average / base if base else (1000 if average else 0)
                recent, before = weekly[k][-8:], weekly[k][:-8]
                trend = (100 * (statistics.mean(recent) / statistics.mean(before) - 1)
                         if average >= 3 and before and any(before) else None)
                found[k] = (ratio, trend)
                db.execute("replace into demand values (?, ?, ?, ?, ?)", (k, region, int(time.time()), ratio, trend))
            db.commit()
            time.sleep(1)
    except (urllib.error.URLError, TimeoutError, StopIteration, KeyError, ValueError) as e:
        print(f"Google Trends did not answer ({e}). Demand is blank for some keywords; try again later.",
              file=sys.stderr)
    return found


def scale(value, low, high):
    """0 to 100 on a log scale, because 1,000 to 10,000 views is as big a step as 10,000 to 100,000."""
    return min(100, max(0, 100 * (math.log10(max(value, 1e-9)) - low) / (high - low)))


def competition(keyword):
    # YouTube shuffles its results a little on every search. Reading 40 steadies the number, usually to a few points.
    rows = [yt.row(e) for e in yt.extract(yt.search_url(keyword), 40)["entries"] if e and e.get("id")]
    views = [r["views"] for r in rows[:10] if r["views"]]
    typical = statistics.median(views) if views else 0
    words = keyword.lower().split()
    same = sum(all(w in (r["title"] or "").lower() for w in words) for r in rows)
    strength = scale(typical, 3, 7)  # 1,000 views is easy to match, 10 million is not
    return {"competition": round(0.6 * strength + 0.4 * 100 * same / max(len(rows), 1)),
            "top10_typical_views": round(typical), "same_words_in_title": f"{same}/{len(rows)}"}


def score_keywords(db, keywords, region):
    keywords = list(dict.fromkeys(" ".join(k.lower().split()) for k in keywords))
    demand = measure_demand(db, keywords, region)
    with ThreadPoolExecutor(4) as pool:
        rivals = list(pool.map(competition, keywords))
        suggested = list(pool.map(lambda k: k in yt.suggest(k, region or "US"), keywords))
    rows = []
    for k, rival, typed in zip(keywords, rivals, suggested):
        ratio, trend = (1, None) if k == YARDSTICK else demand.get(k, (None, None))
        level = None if ratio is None else round(scale(ratio, -2.5, 2.5))
        rows.append({"keyword": k,
                     "score": None if level is None else round(math.sqrt(level * (100 - rival["competition"]))),
                     "demand": level, **rival, "demand_change_pct": None if trend is None else round(trend),
                     "autocomplete": "yes" if typed else "no"})
    return sorted(rows, key=lambda r: -(r["score"] or 0))


def score(args):
    rows = score_keywords(database(), args.keywords, args.region)
    show(rows, args)
    if not args.json:
        print("\nscore: high demand and low competition, 0 to 100. demand: YouTube search interest, where 50 is as "
              f"popular as '{YARDSTICK}'\nand 0 is too small to measure. demand_change_pct: last 8 weeks against the "
              "rest of the year.")


# Rival tracking

def watch(args):
    db = database()
    for ref in args.channels:
        info = yt.extract(f"{yt.channel_base(ref)}/videos", 1)
        if args.action == "add":
            db.execute("insert or ignore into channels (id, name) values (?, ?)", (info["channel_id"], info["channel"]))
        else:
            db.execute("delete from channels where id = ?", (info["channel_id"],))
    for topic in args.topic:
        sql = "insert or ignore into topics values (?)" if args.action == "add" else "delete from topics where topic = ?"
        db.execute(sql, (topic.lower(),))
    db.commit()
    names = [n for n, in db.execute("select name from channels order by name")]
    topics = [t for t, in db.execute("select topic from topics order by topic")]
    if args.json:
        print(json.dumps({"channels": names, "topics": topics}, indent=2, ensure_ascii=False))
    else:
        print(f"Channels ({len(names)}): {', '.join(names) or 'none'}\nTopics ({len(topics)}): {', '.join(topics) or 'none'}")


def take_snapshot(db, per_channel=6, max_age_days=60):
    """Record exact view counts for each followed channel's newest videos."""
    def newest(channel_id):
        try:
            entries = [e for e in yt.extract(f"{yt.channel_base(channel_id)}/videos", 30)["entries"]
                       if e and e.get("availability") != "subscriber_only"]  # members-only videos hide their views
        except yt_dlp.utils.DownloadError:
            return channel_id, None, []
        views = [e["view_count"] for e in entries if e.get("view_count")]
        young = [e["id"] for e in entries if (e.get("timestamp") or 0) > time.time() - max_age_days * DAY]
        return channel_id, statistics.median(views) if views else None, young[:per_channel]

    ids = [i for i, in db.execute("select id from channels")]
    with ThreadPoolExecutor(4) as pool:
        channels = list(pool.map(newest, ids))
        wanted = [(c, v) for c, _, young in channels for v in young]
        details = list(pool.map(lambda w: yt.try_details(w[1]), wanted))
    now, failed = int(time.time()), sum(median is None for _, median, _ in channels)
    for channel_id, median, _ in channels:
        if median:
            db.execute("update channels set median = ? where id = ?", (median, channel_id))
    for (channel_id, video_id), v in zip(wanted, details):
        if v.get("view_count") is None or not v.get("timestamp"):
            failed += 1
            continue
        db.execute("replace into videos values (?, ?, ?, ?)", (video_id, channel_id, v["title"], v["timestamp"]))
        db.execute("insert into snapshots values (?, ?, ?)", (video_id, now, v["view_count"]))
    db.commit()
    if failed:
        print(f"{failed} channel(s) or video(s) could not be read this time.", file=sys.stderr)


def rival_rows(db, refresh=False):
    last = db.execute("select max(at) from snapshots").fetchone()[0] or 0
    unread = db.execute("select 1 from channels where median is null").fetchone()
    if refresh or unread or time.time() - last > 3 * 3600:
        take_snapshot(db)
    rows = []
    for vid, title, published, name, median in db.execute(
            "select v.id, v.title, v.published, c.name, c.median from videos v join channels c on c.id = v.channel_id "
            "where c.median is not null"):
        shots = db.execute("select at, views from snapshots where video_id = ? order by at desc", (vid,)).fetchall()
        at, views = shots[0]
        if at < time.time() - 2 * DAY:
            continue  # no longer among the channel's newest videos
        # Compare with the most recent snapshot at least 6 hours older, else with the upload itself.
        earlier = next((s for s in shots[1:] if at - s[0] >= 6 * 3600), None)
        since, gained = (at - earlier[0], views - earlier[1]) if earlier else (at - published, views)
        per_day = gained / max(since / DAY, 1 / 24)
        rows.append({"heat": round(100 * per_day / median), "beat_channel_by": round(views / median, 1), "views": views,
                     "views_per_hour": round(per_day / 24), "measured": "since last check" if earlier else "since upload",
                     "age_days": round((at - published) / DAY, 1), "channel": name, "channel_normal": round(median),
                     "title": title, "url": f"https://www.youtube.com/watch?v={vid}"})
    return sorted(rows, key=lambda r: -r["heat"])


def rivals(args):
    db = database()
    if not db.execute("select 1 from channels").fetchone():
        sys.exit("You are not following any channels yet. Run: yt_ideas.py watch add @channel")
    rows = rival_rows(db, args.refresh)[:args.limit]
    show(rows, args, hide=("url", "channel_normal"))
    if not args.json:
        print("\nheat: views gained per day, as a % of what that channel's typical video gets in total. "
              "100 means a typical video's views every day.")


# Ideas

def ideas(args):
    db = database()
    topics = [t.lower() for t in args.topics] or [t for t, in db.execute("select topic from topics")]
    if not topics:
        sys.exit('Name a topic, or save some first: yt_ideas.py watch add --topic "your topic"')
    words = list(topics)
    for t in topics:
        words += [k for k in yt.suggest(t, args.region or "US") if k != t][:4]
    keywords = score_keywords(db, words[:16], args.region)

    seen = {v for v, in db.execute("select video_id from seen")}
    proven, oldest = {}, time.strftime("%Y-%m-%d", time.gmtime(time.time() - 400 * DAY))
    for t in topics[:4]:
        search = argparse.Namespace(query=t, limit=20, sort="relevance", uploaded="year", length=None,
                                    min_views=1000, no_shorts=True, shorts=False, min_score=3)
        for r in yt.outliers(search):
            if (r["published_approx"] or "") >= oldest:  # YouTube sometimes slips in older videos
                proven[r["id"]] = r
    proven = [{"new": "" if r["id"] in seen else "new", "beat_channel_by": r["score"], "views": r["views"],
               "channel_normal": r["channel_median"], "published_approx": r["published_approx"],
               "channel": r["channel"], "title": r["title"], "url": r["url"]}
              for r in sorted(proven.values(), key=lambda r: (r["id"] in seen, -r["score"]))][:args.limit]
    followed = db.execute("select 1 from channels").fetchone()
    hot = [{"new": "" if r["url"][-11:] in seen else "new", **r} for r in rival_rows(db)[:args.limit]] if followed else []
    if not args.peek:
        db.executemany("insert or ignore into seen values (?)", [(r["url"][-11:],) for r in proven + hot])
        db.commit()

    if args.json:
        print(json.dumps({"topics": topics, "keywords": keywords, "proven_videos": proven, "rival_videos": hot},
                         indent=2, ensure_ascii=False))
        return
    for name, rows, hide in (("KEYWORDS", keywords, ()), ("VIDEOS THAT BEAT THEIR CHANNEL, PAST YEAR", proven, ("url",)),
                             ("RIVAL VIDEOS TAKING OFF", hot, ("url", "channel_normal", "measured"))):
        print(f"\n{name}")
        show(rows, args, hide)


def show(rows, args, hide=()):
    if args.json:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
        return
    if not rows:
        print("Nothing found.")
        return
    names = [n for n in rows[0] if n not in hide]
    text = lambda v: "-" if v is None else f"{v:,}" if isinstance(v, (int, float)) else str(v)[:70]
    table = [names] + [[text(r[n]) for n in names] for r in rows]
    widths = [max(len(line[i]) for line in table) for i in range(len(names))]
    numeric = [any(isinstance(r[n], (int, float)) for r in rows) for n in names]
    for line in table:
        print("  ".join(v.rjust(w) if num else v.ljust(w) for v, w, num in zip(line, widths, numeric)).rstrip())


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true")
    where = argparse.ArgumentParser(add_help=False)
    where.add_argument("--region", default="", help="two-letter country code, worldwide if left out")

    s = sub.add_parser("score", parents=[common, where], help="demand against competition for keywords")
    s.add_argument("keywords", nargs="+")
    s.set_defaults(fn=score)
    s = sub.add_parser("watch", parents=[common], help="choose the channels and topics to follow")
    s.add_argument("action", nargs="?", choices=["list", "add", "remove"], default="list")
    s.add_argument("channels", nargs="*", help="@handle, channel ID or URL")
    s.add_argument("--topic", action="append", default=[], help="repeat for several topics")
    s.set_defaults(fn=watch)
    s = sub.add_parser("rivals", parents=[common], help="which followed videos are taking off")
    s.add_argument("--limit", type=int, default=15)
    s.add_argument("--refresh", action="store_true", help="check now, even if checked in the last 3 hours")
    s.set_defaults(fn=rivals)
    s = sub.add_parser("ideas", parents=[common, where], help="everything needed to pick the next video")
    s.add_argument("topics", nargs="*", help="leave out to use your saved topics")
    s.add_argument("--limit", type=int, default=10)
    s.add_argument("--peek", action="store_true", help="do not mark these videos as seen")
    s.set_defaults(fn=ideas)

    args = p.parse_args()
    if args.cmd == "watch" and args.action == "list" and (args.channels or args.topic):
        p.error("say what to do: watch add ... or watch remove ...")
    try:
        args.fn(args)
    except (yt_dlp.utils.DownloadError, urllib.error.URLError) as e:
        sys.exit(f"Could not read YouTube: {str(e).split(' (caused by')[0]}")


if __name__ == "__main__":
    main()
