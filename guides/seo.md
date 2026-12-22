# Descriptions, tags and chapters

1. Pick three searches the video should win: `keywords "topic"`, then `score` the best ones. For a channel with data,
   `yt_analytics.py searches` shows what people really typed.
2. **First two lines:** what the video shows, using those words naturally. This is all most people see.
3. Then a short paragraph with the detail, chapters, how it was made, sources, one question for the comments, and up to
   three hashtags.
4. **Chapters:** read `transcript VIDEO` (or the script) and start one where the subject changes. Name each after what
   the viewer gets, in two to five words. YouTube needs a first stamp at 0:00, at least three, each 10 seconds or more.
5. **Tags** matter little. Use up to 15: the subject, spellings and close phrases. Never unrelated names.
6. Check it: `yt_write.py description FILE --title "..." --tags "a, b" --query "search one" --query "search two"`.

Hand back the description, tags and three searches in blocks ready to paste. If the title does not contain the words
people search for, say that first: no description fixes it.
