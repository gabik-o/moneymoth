---
name: tidy
description: Clean up transaction categories. Use when someone says their categories are wrong or a mess, transfers count as spending or income, card payments are double counted, interest shows as income, or they want transactions categorized automatically.
---

# Tidy categories

Wrong categories make every other number wrong, so this comes before any budget.

## Steps

1. Load the plan file. If there is none, use the setup skill first.
2. Get the transactions to check: everything since the last tidy plus seven days, or the last three months the first time. For Monarch, read `references/monarch.md`.
3. Save them to a file and run the check. It suggests; it changes nothing.

   ```
   python3 ${CLAUDE_SKILL_DIR}/scripts/moth.py tidy transactions.json plan.json
   ```

4. **Show one list to approve**, grouped by fix with counts and totals. Put `maybe_own_money`, `possible_double`, `big_fee` and anything without a target category as questions, not fixes.
5. **Ask once per new shop.** Show at most ten, largest first, each with your suggested category. Save the answers under `shops` in the plan.
6. **Preview, then change.** Use the app's preview, check that its count equals yours, then apply. Keep every undo id and give the person the list.
7. Save approved shops as rules in the app too, so new transactions arrive sorted. Ask before the first rule.

## What counts as approval

- A yes to the list covers only what was on the list.
- Shops already in the plan are fixed without asking again. Report how many.
- If the person approved a fix "if it was for X", leave it until they confirm X.
- Never delete a transaction, and never merge possible doubles.
