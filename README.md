# youtube-research

Free YouTube research from the command line or inside Claude Code. No API key, no account, no credits.

Search with filters, find outlier videos, check channel and video stats, read transcripts and get keyword ideas.

## Install

You need [uv](https://docs.astral.sh/uv/getting-started/installation/). Then, for Claude Code:

```bash
git clone https://github.com/anurodhmohapatra/youtube-research ~/.claude/skills/youtube-research
```

Start a new Claude Code session and ask, for example, "find outlier videos about budget travel".

## Use it without Claude

```bash
uv run yt_research.py search "budget travel" --sort views --uploaded month
uv run yt_research.py outliers "budget travel" --min-score 3
uv run yt_research.py channel @MrBeast
uv run yt_research.py video VIDEO_ID_OR_URL
uv run yt_research.py transcript VIDEO_ID_OR_URL
uv run yt_research.py keywords "budget travel" --region IN
```

Add `--json` or `--csv` to save results (not for `transcript`). Run with `--help` for every option.

## Limits

- It reads YouTube's public pages through [yt-dlp](https://github.com/yt-dlp/yt-dlp), not the official API. Check that
  this fits YouTube's Terms of Service for your use. Heavy use can get temporarily blocked.
- Dates and views per day marked `~` are approximate.
- Keywords are autocomplete ideas, not search volume.
- Private channel analytics are not included.

Not affiliated with YouTube, Google or vidIQ.

## License

MIT. See [LICENSE](LICENSE).
