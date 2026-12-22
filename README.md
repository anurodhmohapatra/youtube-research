# youtube-research

Free YouTube research from the command line or inside Claude Code. No credits, and no API key for public data.

Search with filters, find outlier videos, check channel and video stats, read transcripts, score keywords, track rival
channels and find video ideas. You can also connect your own channel to see its private analytics.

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

## Keyword scores, rivals and ideas

```bash
uv run yt_ideas.py score "sourdough bread" "no knead bread"
uv run yt_ideas.py watch add @rival1 @rival2 --topic "sourdough bread"
uv run yt_ideas.py rivals
uv run yt_ideas.py ideas
```

- **score** weighs YouTube search interest (from Google Trends) against how strong the top results are.
- **rivals** saves the exact views of each followed channel's newest videos, so a daily run shows what is taking off.
- **ideas** puts keywords, videos that beat their channel, and rival videos in one report.

What you follow, and notes on each channel's voice, are kept in `~/.local/share/youtube-research`.

## Titles, scripts, SEO and audits

Used inside Claude Code, the skill also writes: ask for "title ideas for...", "a script about...", "a description for this
video" or "audit my channel". It follows the short guides in `guides/`, backed by the live data above. `yt_write.py`
checks the results:

```bash
uv run yt_write.py title "First title" "Second title" --thumb "THUMBNAIL WORDS"
uv run yt_write.py pace script.md
uv run yt_write.py description description.txt --tags "sourdough, bread for beginners"
uv run yt_write.py cuts recording.srt
```

Nothing is posted or changed on YouTube. Parts are adapted from
[youtube-agent-skill](https://github.com/Jakeschincariol/youtube-agent-skill) (MIT, see `THIRD_PARTY_LICENSES`).

## Your own channel's analytics

Watch time, retention, traffic sources and audience are private, so Google needs you to sign in once. It is free,
read-only and takes a few minutes. Use the Google account that owns your channel for every step.

1. Open Google's [personal app setup](https://console.cloud.google.com/auth/overview/personal). Choose **Desktop app**,
   accept the terms, click **Continue**, then **Download JSON**.
2. In the same project, turn on the
   [YouTube Analytics API](https://console.cloud.google.com/apis/library/youtubeanalytics.googleapis.com) and the
   [YouTube Data API v3](https://console.cloud.google.com/apis/library/youtube.googleapis.com).
3. Connect it, using the name of the file you downloaded:

```bash
uv run yt_analytics.py login ~/Downloads/client_secret_XXXX.json
```

Then:

```bash
uv run yt_analytics.py overview --days 28
uv run yt_analytics.py videos --sort watch
uv run yt_analytics.py retention VIDEO_ID_OR_URL
uv run yt_analytics.py traffic
```

**More than one channel?** Run `login` again without the file and pick the other channel on Google's page. Then add
`--channel @handle` to any report.

### Brand Accounts and several Google accounts

The quick setup above only accepts the Google account that created it. If Google shows `client_user_mismatch`, use an
External setup instead. One covers all your channels, and channels you already connected keep working.

1. [Create a new project](https://console.cloud.google.com/projectcreate). A personal project cannot be switched.
2. With that project selected, open the [Google Auth Platform](https://console.cloud.google.com/auth/overview), click
   **Get started**, fill in the name and email, and choose **External**.
   Leave the logo, links and domains on the Branding page empty.
3. On the [Audience](https://console.cloud.google.com/auth/audience) page, under **Test users**, add the Google address
   that manages your channels. Google then asks you to run `login` again every 7 days. **Publish app** removes that
   limit, but Google's rules ask published apps for a home page and privacy policy.
4. Turn on the two APIs from step 2 above for this project.
5. On the [Clients](https://console.cloud.google.com/auth/clients) page click **Create client**, choose
   **Desktop app**, and click **Download JSON**.
6. Run `login` with the new file. Google warns that it has not verified the app. That is expected, because the app is
   your own: click **Advanced**, then the link to continue.

Your sign-in is saved in `~/.config/youtube-research`, readable only by you. Never share or commit those files. To
disconnect, remove the app at [myaccount.google.com/connections](https://myaccount.google.com/connections) and delete
that folder.

## Limits

- It reads YouTube's public pages through [yt-dlp](https://github.com/yt-dlp/yt-dlp), not the official API. Check that
  this fits YouTube's Terms of Service for your use. Heavy use can get temporarily blocked.
- Dates and views per day marked `~` are approximate.
- Keyword demand is relative interest, not a number of searches. Google Trends has no official free API, so it can
  stop answering for a while.
- Thumbnail impressions and click-through rate are only in YouTube Studio.

Not affiliated with YouTube, Google or vidIQ.

## License

MIT. See [LICENSE](LICENSE).
