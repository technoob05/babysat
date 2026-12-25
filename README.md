<img src="assets/banner.svg" alt="A baby robot in a high chair is fed a key that says continue" width="100%">

**How often do you tell your coding agent to continue, and why?** babysat reads the chats that Claude Code and Codex keep on your computer and counts it.

```
uvx --from git+https://github.com/technoob05/babysat babysat
```

No account, no model, no network. One Python file, standard library only.

<img src="assets/report.svg" alt="Example report" width="820">

The picture shows made-up data. Run `babysat --demo` to see it yourself.

## Why I made it

I thought usage limits were the reason I typed "continue" all day. I was wrong. In 68 days I typed 3,545 messages, and 455 of them, about 1 in 8, only told the agent to keep going. Usage limits came before 17% of those. In 60%, the agent had ended its turn and I wanted more.

Each reason needs a different fix. A tool that waits for the reset helps with limits. An agent that stops too early needs a better instruction.

## What it tells you

| It says | What the chat shows just before your message |
|---|---|
| it ended its turn, and you wanted more | a normal end of the answer |
| you hit a usage limit | the limit message |
| it asked you a question | a question in the last lines |
| it was cut off in the middle of work | an unfinished step, for example after an editor crash |
| network or server error | an API error |
| login or payment problem | a sign-in or billing error |
| you had stopped it yourself | your own interrupt |

## Options

```
babysat --days 7    only the last week
babysat --json      the counts as JSON
babysat --demo      made-up chats instead of yours
```

Try `--days 7`, change your `CLAUDE.md`, and compare a week later.

## How it counts

- **Only what you typed.** Subagents, tool output, automatic messages, scripted runs and copied lines of resumed chats are left out.
- **What a nudge is.** A message with nothing but "continue", "go on", "try again", "ok" or the same in some other languages. Misspelt "continue" counts too. "Continue with the tests" does not. The full list is at the top of `babysat.py`.
- **An answer is not a nudge.** "Yes" after a question is left out.
- **Same nudge twice within 10 seconds** counts once.

## Limits

- The reason is what the chat shows, not what you were thinking. An agent that ends its turn to wait for a long job also counts as "ended its turn".
- Claude Code deletes old chats after a while, so the first day may be recent.
- Codex packs old chats as `.zst` files. Reading them needs Python 3.14 or the `zstd` command. Without either, babysat tells you how many it skipped.
- The chat files have no official format. An update of Claude Code or Codex can break the count. Please open an issue if a number looks wrong.
- The advice at the end of the report is a suggestion. I have not measured how much it helps.

## Privacy

babysat only reads. It never prints your other messages, folder names or chat names, so you can share the screenshot.

## Similar tools

[retro](https://github.com/craftwork-design/retro) also counts nudges in Claude Code, and goes on to turn your corrections into rules with the help of a model. Claude Code has `/insights`, a wider report written by a model. babysat answers one question, with exact counts, for both agents.

MIT license.
