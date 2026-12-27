<img src="assets/banner.svg" alt="A baby robot in a high chair is fed a key that says continue" width="100%">

**How often do you tell your coding agent to continue, and why?** babysat counts it from the chats that Claude Code and Codex keep on your computer. It also fixes my most common reason: Claude waits for a job, and nothing wakes it up.

```
uvx --from git+https://github.com/technoob05/babysat babysat
```

The count needs no account, no model and no network. One Python file, plus one small package to read packed Codex chats on Python 3.10 to 3.13.

<p align="center"><img src="assets/demo.gif" alt="A baby robot is fed the word continue three times. A long job ends and nobody tells the robot. With babysat it sets a check and wakes up by itself" width="640"></p>

<img src="assets/report.svg" alt="Example report" width="820">

The picture shows made-up data. Run `babysat --demo` to see it yourself.

<p align="center"><a href="https://cdn.jsdelivr.net/gh/technoob05/babysat@media/babysat-film.mp4"><img src="https://cdn.jsdelivr.net/gh/technoob05/babysat@media/film.jpg" alt="Film: a baby robot behind a wall of keys that say continue, 572 times in 68 days" width="640"></a><br>
<b><a href="https://cdn.jsdelivr.net/gh/technoob05/babysat@media/babysat-film.mp4">Watch the 100 second film</a></b>, with sound. <a href="https://cdn.jsdelivr.net/gh/technoob05/babysat@media/babysat-film-vi.mp4">Vietnamese</a>. Vertical: <a href="https://cdn.jsdelivr.net/gh/technoob05/babysat@media/babysat-short.mp4">English</a>, <a href="https://cdn.jsdelivr.net/gh/technoob05/babysat@media/babysat-short-vi.mp4">Vietnamese</a>.</p>

## Why I made it

I thought usage limits were the reason I typed "continue" all day. Mostly, they were not. In 68 days I typed 3,304 messages, and 572 of them, about 1 in 6, only told the agent to keep going. Usage limits came before 20% of those. In 38%, the agent was waiting for a job that was still running, often on another machine. In only 17% had it ended its turn while I wanted more. Half of the time, the agent had stood still for 9 minutes or more before I came back.

My other computer told a different story. There I mostly use Codex, and 145 of 1,792 messages were nudges. In 65% of them, the agent had been cut off in the middle of work. So count your own.

Each reason needs a different fix. A tool that waits for the reset helps with limits. An agent that stops too early needs a better instruction. An agent that waits for a job on another machine is not told when the job ends, unless it starts a check that watches for it.

## Stop it from happening

Claude starts a job on Kaggle, Slurm or a CI server, says "it is still running, I will report back", and ends its turn. Nothing tells it when the job ends, so it waits for you to type "continue".

The hook catches that moment. It asks Claude, once, to start a background check that ends when the job does. Claude Code then wakes Claude by itself.

```
uv tool install git+https://github.com/technoob05/babysat
```

Then add this to `~/.claude/settings.json`:

```json
{"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "babysat --hook"}]}]}}
```

I tried it in one real session. Claude ended its turn with "the remote job is still running", the hook spoke up, Claude started the check, and it reported the result when the job ended. Nobody typed anything. I have not yet measured how much it saves over weeks.

The hook stays quiet when a check is already running, and never asks twice in a row. It costs one extra step of the model when it speaks. It works in Claude Code only. The check runs only while Claude Code is open.

## What it tells you

| It says | What the chat shows just before your message |
|---|---|
| it ended its turn, and you wanted more | a normal end of the answer |
| it was waiting for a job that was still running | a background job with no finish notice, a wake-up it had set, or its own last words, such as "the job is still running" |
| you hit a usage limit | the limit message |
| it asked you a question | a question in the last lines |
| it was cut off in the middle of work | an unfinished step, for example after an editor crash |
| network or server error | an API error |
| login or payment problem | a sign-in or billing error |
| you had stopped it yourself | your own interrupt |

## Options

```
babysat --days 7    only the last week
babysat --split 2026-12-01    compare before and from this day
babysat --also "jatka"    count one more phrase, for example in your language
babysat --share     a short text to post, counts only
babysat --json      the counts as JSON
babysat --demo      made-up chats instead of yours
```

Change your `CLAUDE.md`, work for a week, then use `--split` with the day of the change to see whether it helped.

## How it counts

- **Only what you typed.** Subagents, tool output, automatic messages, scripted runs and copied lines of resumed chats are left out.
- **What a nudge is.** A message with nothing but "continue", "go on", "try again", "ok" or the same in some other languages. Misspelt "continue" counts too. Small words around it, such as "please", are ignored. "Continue with the tests" is a real request and does not count. The full list is at the top of `babysat.py`, and `--also` adds your own.
- **An answer is not a nudge.** "Yes" after a question is left out.
- **The same nudge sent twice** counts once: within 10 seconds in one chat, or within 2 seconds in two chats. Nobody types that fast in two windows, so those are copies.
- **Chats that Codex imported from Claude Code** count once, in Claude Code. Versions before 0.6.2 counted them twice, so my own numbers here were 593 of 3,729 at first.

The rules for words and copies are proved in Lean, in `proofs/Rules.lean`: one real word is enough to make a message count as real, no real message is ever left out as a copy, and a nudge is left out only when a counted copy is next to it. The tests compare the Python code with the same rules. The proofs do not cover reading the chat files or finding the reason.

## Limits

- **The reason is what the chat shows, not what you were thinking.**
- **Waiting is partly read from the agent's words.** This is how jobs on Kaggle, Slurm or a CI server are seen, in Claude Code and Codex. It works in English and Vietnamese. I labelled 30 of my own chats by hand before running the rule on them, mostly Vietnamese ones: it found 14 of the 15 replies that were waiting, and was wrong once. (One of my labels was a mistake, which I corrected after the run.) In other languages such a wait counts as "ended its turn".
- **A server you left running** can count as a job.
- **Old chats disappear.** Claude Code deletes them after a while. To keep a year, set `"cleanupPeriodDays": 365` in `~/.claude/settings.json`.
- **The chat files have no official format.** If babysat finds chats but understands none of them, it says so instead of showing a zero.
- **The advice may not work for you.** I added a "finish without being asked" rule on 5 November. Turns that ended too early went from 4.8% to 3.0% of my messages, but I had only 62 messages from before, so that shows nothing yet. Test it with `--split`.

## Privacy

babysat only reads, and sends nothing. The report never prints your other messages, folder names or chat names, so you can share the screenshot.

## Similar tools

[unsnooze](https://github.com/saaranshM/unsnooze) and [claude-auto-retry](https://github.com/cheapestinference/claude-auto-retry) resume a chat after a usage limit. [retro](https://github.com/craftwork-design/retro) also counts nudges in Claude Code, and goes on to turn your corrections into rules with the help of a model. Claude Code has `/insights`, a wider report written by a model. [wait-for](https://github.com/savchenko-dev/wait-for) gives several agents a full tool for waiting. Its stop hook had the same idea first: notice that the agent said it is waiting. Choose it if you want the full tool. The babysat hook is one line in your settings. babysat answers one question, with exact counts, for both agents.

## More small tools for coding agents

- [saidonce](https://github.com/technoob05/saidonce) gives Claude back the rules that a compaction summary dropped.
- [borrowram](https://github.com/technoob05/borrowram) finishes a job on another machine when your laptop runs out of memory.
- [boink](https://github.com/technoob05/boink) lets your own picture jump onto the screen when tests pass or fail.

MIT license.
