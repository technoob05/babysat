<img src="assets/banner.svg" alt="A baby robot in a high chair is fed a key that says continue" width="100%">

**How often do you tell your coding agent to continue, and why?** babysat reads the chats that Claude Code and Codex keep on your computer and counts it.

```
uvx --from git+https://github.com/technoob05/babysat babysat
```

No account, no model, no network. One Python file, plus one small package to read packed Codex chats on Python 3.10 to 3.13.

<img src="assets/report.svg" alt="Example report" width="820">

The picture shows made-up data. Run `babysat --demo` to see it yourself.

## Why I made it

I thought usage limits were the reason I typed "continue" all day. I was wrong. In 68 days I typed 3,546 messages, and 468 of them, about 1 in 8, only told the agent to keep going. Usage limits came before 16% of those. In 37%, the agent had ended its turn and I wanted more. In 23%, it was only waiting for a job it had started, and I did not need to type anything.

Each reason needs a different fix. A tool that waits for the reset helps with limits. An agent that stops too early needs a better instruction.

## What it tells you

| It says | What the chat shows just before your message |
|---|---|
| it ended its turn, and you wanted more | a normal end of the answer |
| it was waiting for a job it had started | a background job with no finish notice yet, or a wake-up it had set |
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
babysat --json      the counts as JSON
babysat --demo      made-up chats instead of yours
```

Change your `CLAUDE.md`, work for a week, then use `--split` with the day of the change to see whether it helped.

## How it counts

- **Only what you typed.** Subagents, tool output, automatic messages, scripted runs and copied lines of resumed chats are left out.
- **What a nudge is.** A message with nothing but "continue", "go on", "try again", "ok" or the same in some other languages. Misspelt "continue" counts too. Small words around it, such as "please", are ignored. "Continue with the tests" is a real request and does not count. The full list is at the top of `babysat.py`.
- **An answer is not a nudge.** "Yes" after a question is left out.
- **Same nudge twice within 10 seconds** counts once.

## Limits

- **The reason is what the chat shows, not what you were thinking.** Waiting for a job is seen in Claude Code only. In Codex it counts as "ended its turn".
- **Old chats disappear.** Claude Code deletes them after a while. To keep a year, set `"cleanupPeriodDays": 365` in `~/.claude/settings.json`.
- **The chat files have no official format.** If babysat finds chats but understands none of them, it says so instead of showing a zero.
- **The advice may not work for you.** I added a "finish without being asked" rule on 5 November. Turns that ended too early went from 5.2% to 4.8% of my messages, which is no clear change, and I had only 231 messages from before. Test it with `--split`.

## Privacy

babysat only reads. It never prints your other messages, folder names or chat names, so you can share the screenshot.

## Similar tools

[retro](https://github.com/craftwork-design/retro) also counts nudges in Claude Code, and goes on to turn your corrections into rules with the help of a model. Claude Code has `/insights`, a wider report written by a model. babysat answers one question, with exact counts, for both agents.

MIT license.
