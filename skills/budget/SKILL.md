---
name: budget
description: Build or adjust a budget from real spending. Use when someone asks for a budget, how much they can spend a week, whether 50/30/20 or another rule fits them, why their budget never works, or needs a new budget after a pay change or a move.
---

# Budget

## Steps

1. Load the plan. If categories have never been tidied, run the tidy skill first and say why.
2. Get category totals for the last three full months. Totals are enough, so don't pull every transaction. Save as `{"totals": {"Groceries": -1500, ...}}` with spending negative.
3. Run:

   ```
   python3 ${CLAUDE_SKILL_DIR}/scripts/moth.py budget plan.json totals.json --months 3
   ```

4. Explain the result in this order: what is left after everything, the rung they are on, then the method. Read `references/framework.md` for what each rung and method means.
5. Propose a **weekly limit** for day-to-day spending and **at most three watched groups**. Start from `weekly_now` and cut no more than about a quarter at a time, unless they ask for a sprint with an end date. A budget people can keep beats a perfect one.
6. Check the lines add up: income minus commitments minus one-offs minus living equals what goes to the goal. `one_offs` is the monthly average for things like travel, health and gifts, so say what is in it.
7. After a yes, save it to the plan. Put it in the budgeting app only if they approve that too, one month at a time, then read it back and compare the totals.

## When income or country changes

Budget the last old month, a gap month with no new pay, and the first new month separately. Read `references/life-changes.md`. Never add two currencies together: every foreign amount needs a dated rate under `rates`.
