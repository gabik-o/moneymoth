---
name: check-in
description: Make the weekly money report as a swipeable page with one thing to do. Use for a weekly money check-in, "how did I do this week", "am I on track", comparing this week's spending with last week or the budget, or when a scheduled MoneyMoth report runs.
---

# Weekly check-in

Five or six cards: the week against its limit, against last week, what moved, one concern, any life change coming, and one move.

## Steps

1. Load the plan and the saved weeks. The report covers the last seven full days, ending yesterday.
2. Fetch as little as possible. One call for category totals over those seven days, one for account sync status and balances. Skip accounts marked `"count": false`. For Monarch, read `references/monarch.md`.
3. Write the week file in the shape shown in `references/plan.md`, using up to four saved weeks as `history`. The first time only, fetch those four weeks. If the week just before this one isn't saved, fetch its totals too, or there is no "last week" to compare with.
4. Run:

   ```
   python3 ${CLAUDE_SKILL_DIR}/scripts/moth.py week plan.json week.json --out report.json
   ```

5. **If the person has a dashboard page**, save the report as one new record in its `weeks` collection, named by the week's end date. The page redraws itself. Don't rebuild it.
   **If not**, make the page once, publish it privately with storage turned on, and save its link in the plan:

   ```
   python3 ${CLAUDE_SKILL_DIR}/scripts/moth.py page report.json ${CLAUDE_SKILL_DIR}/assets/weekly.html --out weekly.html
   ```

6. Send a message of under 60 words: spent against the limit, the one move, and the link.

## Rules

- Take every number from the script. Don't redo its sums or add your own.
- If `stale` isn't empty, say the total may be low before anything else.
- Going over is information, not failure. Compare with their own past, never with other people.
- Don't name health, counselling, religious or similar shops in the message or the page.
- In the middle of a week, give a rough range such as "around $100 to $150 left", not an exact figure.
- In a scheduled run: don't change the budgeting app, don't ask a question and wait, and stop with one clear line if the data can't be read.
- The dashboard is private. If they want to share, make a separate page with no amounts.
