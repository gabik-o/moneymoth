# MoneyMoth

A money coach for people who have struggled to budget. MoneyMoth works inside Claude: it cleans up your categories, builds a budget from what you really spend, plans your debt payoff, and sends a short visual report every week with one thing to do.

> **Version 0.1 is an early private build.** It works with Monarch, in the US and Canada. Bank file import comes in 0.2.

## What you can ask

- "Set up MoneyMoth for me"
- "My categories are a mess, can you tidy them?"
- "How much can I spend a week?"
- "Which card should I pay off first?"
- "How did I do this week?"
- "Make my December wrapped" or "Make my 2026 wrapped"
- "I'm moving to the US in February. What changes?"

## What it does

| Skill | What you get |
| --- | --- |
| setup | A small plan file you own |
| tidy | One list of fixes to approve. It asks once per shop, then remembers |
| budget | A method that fits you, a weekly limit and up to three things to watch |
| debt | A finish date, and one debt to focus on |
| check-in | A weekly page: this week, last week, what moved, one concern, one move |
| wrapped | A story of your month or year, plus a version with no amounts that is safe to share |

## What it will never do

- Move money, pay a bill or cancel anything
- Change your budgeting app without showing you the list first
- Compare you with other people

## Your data

MoneyMoth has no server and collects nothing. It reads your budgeting app through the connector you set up in Claude, and its script runs without internet access. See [PRIVACY.md](PRIVACY.md).

MoneyMoth is planning help, not financial advice. Check tax, investing and legal decisions with a professional.

## Install

In Claude, go to **Customize > Plugins > Add > Add marketplace** and enter this repository's address. In Claude Code:

```
claude plugin marketplace add gabik-o/moneymoth
claude plugin install moneymoth@moneymoth
```

Then connect Monarch in Claude and say "Set up MoneyMoth for me".

## Work on it

Edit files in `shared/`, then run `python3 tools/sync.py` to copy them into the skills. Everything in `examples/` is invented.

```
python3 -m unittest tests/test_moth.py
claude plugin validate .
```

Licensed under [Apache 2.0](LICENSE). MoneyMoth is independent, and not made or endorsed by Anthropic or Monarch.
