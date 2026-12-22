# Channel audits

End with one main fix. A list of twenty problems helps nobody.

1. **The channel:** `channel @handle --json`. Read the last ten titles as a set. Is it clear who the channel is for?
2. **Titles and thumbnails:** `yt_write.py title` on them. Open the thumbnails (the `thumbnail` link from `video`) and
   judge them small.
3. **Openings:** `transcript` for the three newest. When is the question asked? When does something happen?
4. **Pacing:** `yt_write.py pace` for those videos beside two rival hits.
5. **Rhythm:** gaps between uploads. Steady beats frequent.
6. **Private data, if this is the user's channel:** `overview`, `traffic`, `searches` and `retention VIDEO`. For every
   steep drop, find what was said at that second in `transcript`. A loss in the first 30 seconds is the opening, one
   steep drop is that moment, and a steady slide is pacing.
7. **Benchmark:** `outliers` in the same topic. What do they do that this channel does not?

Hand back: the one fix and how to do it this week, two or three things that work and should stay, and what to leave
alone for now. Give the evidence for each.

With fewer than about 5 videos or 1,000 views, say the numbers prove nothing yet, and judge the videos themselves.
