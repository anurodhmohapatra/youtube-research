# Scripts

Read the channel's voice file first (see "Voice" in SKILL.md). Then pick the kind of video:

| Kind | The viewer stays to find out | Opens with |
|---|---|---|
| How-to | how to do it themselves | the result, then the first step |
| Explainer | why something is the way it is | the puzzle, stated plainly |
| Story | what happened in the end | the people or characters, and what is at stake |
| Test or comparison | which one wins, and why | the options, and what counts as winning |
| List or review | which ones are worth it | the number of picks, and who they are for |

## The first 30 seconds

1. **The situation, in about 10 seconds.** Concrete nouns and numbers that match the title. No greeting, channel name or
   subscribe request.
2. **One open question or promise by about 0:15.**
3. **A reason to doubt the obvious answer:** a surprising true fact, a cost, or a failed attempt.
4. **Start by about 0:30.** The first step, scene or result. Explain background when the viewer needs it.

These times are starting points. For the user's own topic, run `outliers "topic"`, read the openings of the top three
with `transcript`, and follow what they do where it differs.

Write five openings, using at least three of these shapes, and show the user the best two with a reason for each:

- **The receipt:** show the result first, then how it happened.
- **The mistake:** what the viewer is probably doing now, and what it costs.
- **The common advice, tested:** what everyone says, and what happened when it was tried.
- **The dilemma:** the only fix is the thing that could make it worse.
- **The line-up:** several options, one clear way to win.
- **The before and after:** two states, with the cause left open.
- **The rule change:** something familiar, with one thing altered.
- **The strange object:** something odd turns up, and it works.

## The body

- One idea per beat. Start each beat with a `##` heading and put `[ON SCREEN: ...]` in every one.
- End each beat on something unresolved: a choice, a problem, a number about to change.
- Avoid more than about 20 seconds of explanation with nothing changing on screen.
- Pay off the opening in plain words near the end. Then ask for one thing only.

## Check and hand back

Run `yt_write.py pace script.md`, with `--wpm` set to the channel's own speed (`pace` on one of its videos shows it).
Hand back the two openings, the script, its running time, and a list of every number or claim with its source. Mark
anything without a source as "needs checking". Never invent a figure.
