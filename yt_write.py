# /// script
# requires-python = ">=3.10"
# dependencies = ["yt-dlp[default]"]
# ///
"""Check titles, scripts, descriptions and edits before you publish. Changes nothing on YouTube.

  uv run yt_write.py title "First title" "Second title" --thumb "THUMBNAIL WORDS"
  uv run yt_write.py pace script.md                    # length and pacing of a draft
  uv run yt_write.py pace MY_VIDEO RIVAL_VIDEO         # compare published videos
  uv run yt_write.py description description.txt --tags "sourdough, bread for beginners"
  uv run yt_write.py cuts recording.srt                # pauses, filler and retakes to cut

`title` and `cuts` are adapted from youtube-agent-skill by Jake Schincariol (MIT, see THIRD_PARTY_LICENSES).
"""
import argparse
import json
import re
import sys
import urllib.error
from pathlib import Path

import yt_dlp

import yt_research as yt
from yt_ideas import show

VAGUE = set("amazing awesome best crazy epic everything huge incredible insane massive mindblowing perfect powerful "
            "revolutionary secret ultimate unbelievable".split())
SMALL = set("a an and are for how i in is it my of on or that the this to what when why with you your".split())
FILLER = re.compile(r"^[\s,.-]*((um+|uh+|er+|ah+|so|okay|ok|right|yeah|like|anyway|basically|actually|you know|i mean|"
                    r"let me see|hold on)[\s,.-]*)+$", re.I)


def words(text):
    return re.findall(r"[\w'’]+", text.lower())


def clock(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


# Titles

def title(args):
    rows = []
    for t in (" ".join(t.split()) for t in args.titles):
        problems, notes = [], []
        if len(t) > 100:
            problems.append(f"{len(t)} characters. YouTube's limit is 100")
        if re.search("[<>]", t):
            problems.append("YouTube does not allow < or >")
        if len(t) > 60:
            notes.append(f'search on a computer shows about "{t[:60].rsplit(" ", 1)[0]}..."')
        if len(t) > 40:
            notes.append(f'a phone may show only "{t[:40].rsplit(" ", 1)[0]}...". Is the subject still there?')
        if len([w for w in t.split() if len(w) > 2 and w.isupper()]) > 2:
            problems.append("more than two words in capitals reads as spam")
        if vague := sorted(set(words(t)) & VAGUE):
            problems.append(f"vague: {', '.join(vague)}. Use a number, a name or a result")
        if not re.search(r"\d", t):
            notes.append("no number. Fine if it names something specific")
        if args.thumb:
            if shared := sorted((set(words(t)) & set(words(args.thumb))) - SMALL):
                problems.append(f"the thumbnail repeats: {', '.join(shared)}")
            if len(words(args.thumb)) > 4:
                problems.append(f"{len(words(args.thumb))} words on the thumbnail. Three or four is the most that reads small")
        rows.append({"title": t, "characters": len(t), "problems": problems, "notes": notes})
    rows.sort(key=lambda r: len(r["problems"]))
    if args.json:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
        return
    for r in rows:
        print(f'\n"{r["title"]}"  ({r["characters"]} characters)')
        for p in r["problems"]:
            print(f"  FIX   {p}")
        for n in r["notes"]:
            print(f"  note  {n}")
        if not r["problems"]:
            print("  ok    nothing to fix")


# Pacing

def cues(path):
    """[(start, end, text)] from an .srt, .vtt or Whisper .json file."""
    raw = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix == ".json":
        data = json.loads(raw)
        parts = data.get("segments", []) if isinstance(data, dict) else data
        return [(float(p["start"]), float(p["end"]), (p.get("text") or "").strip()) for p in parts]
    seconds = lambda s: sum(float(x) * 60 ** i for i, x in enumerate(reversed(s.replace(",", ".").split(":"))))
    out = []
    for block in re.split(r"\n\s*\n", raw.replace("\r", "")):
        if m := re.search(r"([\d:.,]+)\s*-->\s*([\d:.,]+)[^\n]*\n(.*)", block, re.S):
            if text := " ".join(re.sub(r"<[^>]+>", "", m[3]).split()):
                out.append((seconds(m[1]), seconds(m[2]), text))
    return out


def draft(path, per_minute):
    """The same shape for a written script, timed at a steady speaking speed."""
    out, at, beats, unseen = [], 0.0, 0, []
    for block in re.split(r"\n(?=#)", path.read_text(encoding="utf-8")):
        spoken = re.sub(r"\[[^\]]*\]|\*\*|^\s*(#|>|---).*$", "", block, flags=re.M)
        if not words(spoken):
            continue
        beats += 1
        if "[on screen" not in block.lower():
            unseen.append(clock(at))
        for sentence in re.split(r"(?<=[.?!])\s+", " ".join(spoken.split())):
            end = at + len(words(sentence)) * 60 / per_minute
            out.append((at, end, sentence))
            at = end
    return out, beats, unseen


def pace(args):
    rows, remarks = [], []
    for source in args.sources:
        path, beats = Path(source), None
        if path.suffix.lower() in (".srt", ".vtt", ".json", ".md", ".txt") and not path.is_file():
            sys.exit(f"No such file: {source}")
        if path.is_file() and path.suffix.lower() in (".srt", ".vtt", ".json"):
            name, lines = path.name, cues(path)
        elif path.is_file():
            name, (lines, beats, unseen) = path.name, draft(path, args.wpm)
            if unseen:
                remarks.append(f"{name}: {len(unseen)} of {beats} beats have no [ON SCREEN: ...], from {', '.join(unseen[:6])}")
        else:
            info, said = yt.transcript_lines(source, args.lang)
            ends = [s for s, _ in said[1:]] + [info.get("duration") or said[-1][0] + 3]
            name, lines = info["title"][:60], [(s, e, re.sub(r"\[[^\]]*\]|>>", "", t)) for (s, t), e in zip(said, ends)]
        lines = [l for l in lines if words(l[2])]
        if not lines:
            sys.exit(f"{source}: no spoken words found")
        minutes = lines[-1][1] / 60
        question = next((s for s, _, t in lines if "?" in t), None)
        rows.append({"minutes": round(minutes, 1), "words": sum(len(words(t)) for *_, t in lines),
                     "words_per_min": round(sum(len(words(t)) for *_, t in lines) / minutes),
                     "first_question": None if question is None else clock(question),
                     "questions": sum(t.count("?") for *_, t in lines),
                     "longest_pause_s": round(max([b[0] - a[1] for a, b in zip(lines, lines[1:])] or [0]), 1)
                     if path.is_file() and beats is None else None, "source": name})
    show(rows, args)
    for r in remarks:
        print(r, file=sys.stderr)


# Descriptions

def description(args):
    text = Path(args.file).read_text(encoding="utf-8").strip()
    problems, notes = [], []
    if len(text.encode()) > 5000:
        problems.append(f"{len(text.encode()):,} bytes. YouTube's limit is 5,000")
    if re.search("[<>]", text):
        problems.append("YouTube does not allow < or >")
    opening = " ".join(text.split("\n\n")[0].split())
    if re.search(r"https?://|#\w", opening[:150]):
        problems.append("the opening has a link or hashtag. Say what the video is about first")
    tags = re.findall(r"(?<!\S)#\w+", text)
    if len(tags) > 60:
        problems.append(f"{len(tags)} hashtags. Above 60, YouTube ignores all of them")
    stamps = [(sum(int(x) * 60 ** i for i, x in enumerate(reversed(m[1].split(":")))), m[2])
              for m in re.finditer(r"^\s*((?:\d+:)?\d?\d:\d\d)\s+(.+)$", text, re.M)]
    if stamps:
        times = [s for s, _ in stamps]
        if times[0] != 0:
            problems.append("chapters must start at 0:00")
        if len(times) < 3:
            problems.append("chapters need at least three timestamps")
        for a, b in zip(times, times[1:]):
            if b - a < 10:
                problems.append(f"the chapter at {clock(a)} is out of order or shorter than 10 seconds")
    else:
        notes.append("no chapters")
    if args.tags is not None:
        tag_list = [t.strip() for t in args.tags.split(",") if t.strip()]
        size = len(",".join(tag_list)) + 2 * sum(" " in t for t in tag_list)  # YouTube quotes tags with spaces
        if size > 500:
            problems.append(f"tags use {size} characters. YouTube's limit is 500")
        notes.append(f"{len(tag_list)} tags, {size} of 500 characters")
    for q in args.query:
        missing = [w for w in words(q) if w not in SMALL and w not in words(opening + " " + (args.title or ""))]
        (problems if missing else notes).append(
            f'"{q}": ' + (f"title and opening never say {', '.join(missing)}" if missing else "covered by the title and opening"))
    result = {"opening": opening[:150], "chapters": len(stamps), "problems": problems, "notes": notes}
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    print(f'Search shows roughly: "{opening[:150]}"')
    for p in problems:
        print(f"  FIX   {p}")
    for n in notes:
        print(f"  note  {n}")
    if not problems:
        print(f"  ok    nothing to fix, {len(stamps)} chapters")


# Edits

def cuts(args):
    lines, found, spoken = cues(Path(args.file)), [], None
    if not lines:
        sys.exit("No timed lines found. Use an .srt, .vtt or Whisper .json file.")
    for i, (start, end, text) in enumerate(lines):
        gap = start - lines[i - 1][1] if i else 0
        if gap > args.gap:  # trim from the middle, so both sides keep a breath
            found.append(("pause", lines[i - 1][1] + args.gap / 2, start - args.gap / 2, f"{gap:.1f}s of silence"))
        if FILLER.match(text):
            found.append(("filler", start, end, text[:50]))
            continue
        opening = words(text)[:5]
        if spoken and len(opening) >= 3 and words(spoken[2])[:5] == opening:
            found.append(("retake", spoken[0], spoken[1], f'said again: "{" ".join(opening)}"'))
        spoken = (start, end, text)
    found.sort(key=lambda c: c[1])
    rows = [{"cut": kind, "from_s": round(a, 2), "to_s": round(b, 2), "why": why} for kind, a, b, why in found]
    show(rows, args)
    if not args.json and rows:
        saved = sum(r["to_s"] - r["from_s"] for r in rows)
        print(f"\n{len(rows)} cuts save {saved:.0f}s of {clock(lines[-1][1])}. Check each against the footage: "
              "a pause may be there on purpose.")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true")

    s = sub.add_parser("title", parents=[common], help="check titles against the thumbnail words")
    s.add_argument("titles", nargs="+")
    s.add_argument("--thumb", help="the words on the thumbnail")
    s.set_defaults(fn=title)
    s = sub.add_parser("pace", parents=[common], help="length and pacing of a draft, a transcript or a video")
    s.add_argument("sources", nargs="+", help="script (.md, .txt), transcript (.srt, .vtt, .json), or video ID or URL")
    s.add_argument("--wpm", type=int, default=150, help="speaking speed for written drafts, default 150")
    s.add_argument("--lang", default="en")
    s.set_defaults(fn=pace)
    s = sub.add_parser("description", parents=[common], help="check a description, its chapters and tags")
    s.add_argument("file")
    s.add_argument("--title", help="the video's title, for --query")
    s.add_argument("--tags", help="comma-separated")
    s.add_argument("--query", action="append", default=[], help="a search this video should win; repeat for several")
    s.set_defaults(fn=description)
    s = sub.add_parser("cuts", parents=[common], help="pauses, filler and retakes in a recording's transcript")
    s.add_argument("file")
    s.add_argument("--gap", type=float, default=0.45, help="shortest pause to cut, in seconds")
    s.set_defaults(fn=cuts)

    args = p.parse_args()
    try:
        args.fn(args)
    except FileNotFoundError as e:
        sys.exit(f"No such file: {e.filename}")
    except (yt_dlp.utils.DownloadError, urllib.error.URLError) as e:
        sys.exit(f"Could not read YouTube: {str(e).split(' (caused by')[0]}")


if __name__ == "__main__":
    main()
