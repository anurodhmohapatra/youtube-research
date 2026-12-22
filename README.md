# youtube-research

Free YouTube research from the command line or inside Claude Code. No credits, and no API key for public data.

Search with filters, find outlier videos, check channel and video stats, read transcripts and get keyword ideas. You
can also connect your own channel to see its private analytics.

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
- Keywords are autocomplete ideas, not search volume.
- Thumbnail impressions and click-through rate are only in YouTube Studio.

Not affiliated with YouTube, Google or vidIQ.

## License

MIT. See [LICENSE](LICENSE).
