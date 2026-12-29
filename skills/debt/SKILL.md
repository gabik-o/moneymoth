---
name: debt
description: Plan debt payoff. Use when someone asks which debt or card to pay first, how long until they are debt free, snowball versus avalanche, what an extra payment would do, or whether to use savings or retirement money to clear debt.
---

# Debt payoff

## Steps

1. Load the plan. Take balances from the app, and ask only for rates and minimum payments it doesn't show.
2. Run:

   ```
   python3 ${CLAUDE_SKILL_DIR}/scripts/moth.py debt plan.json --pay 800
   ```

   `--pay` is the total for all debts each month, minimums included.
3. Lead with the finish date and total interest, then **one** target debt. The script picks smallest-first unless that costs noticeably more. If both orders match, say so and move on.
4. Show what $100 more a month does. The amount usually matters more than the order.
5. Save `target_debt` and `debt_payment` to the plan after they agree.

## Be careful with

- **Retirement or tax-free accounts.** Give the trade-off and the tax questions, then send them to an accountant before anything is withdrawn. Timing around a move or job change can change the tax a lot.
- **Very high rates (30% or more).** Suggest asking the lender for a payoff quote and whether there is an early-payment fee.
- **Missed payments or collections.** Point to a non-profit credit counsellor. Don't suggest a new loan as the fix.
