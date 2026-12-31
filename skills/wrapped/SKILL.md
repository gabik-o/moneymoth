---
name: wrapped
description: Make a money wrapped, a playful swipeable story of a month or a year of spending. Use for "wrapped", "my month in review", "my year in money", a monthly or yearly recap page, or when they want a money recap they can share without showing amounts.
---

# Money wrapped

One page for a month or a year. Each run makes two versions: a private one with amounts, and a share-safe one with none.

## Steps

1. **Pick the period.** A month is `2026-12`, a year is `2026`. If they just say "wrapped", use the last finished month, or the year in December and January. If it isn't over yet, set `through` to yesterday.
2. Load the plan. If there is none, use the setup skill first.
3. **Fetch every transaction in the period with one search**, 100 at a time, until there is no next page. Save each answer to its own file as it came, and don't retype it. A year can be well over a thousand rows, so say it will take longer and use more of their usage. For Monarch, read `references/monarch.md`.
4. Fetch account sync status and balances, and category totals for the period before. Write the details file in the shape shown in `references/wrapped.md`.
5. Run:

   ```
   python3 ${CLAUDE_SKILL_DIR}/scripts/moth.py wrapped plan.json details.json page1.json page2.json --out full.json --safe-out safe.json
   ```

6. **Check `to_fix`.** If it isn't empty, the totals may be wrong. Run the tidy skill on those first, or tell them how many are left and ask. In a scheduled run, say it in the message and carry on.
7. Make both pages:

   ```
   python3 ${CLAUDE_SKILL_DIR}/scripts/moth.py page full.json ${CLAUDE_SKILL_DIR}/assets/wrapped.html --out wrapped.html
   python3 ${CLAUDE_SKILL_DIR}/scripts/moth.py page safe.json ${CLAUDE_SKILL_DIR}/assets/wrapped.html --out wrapped-safe.html
   ```

8. Publish them as two separate private pages: "December 2026 money wrapped" and "December 2026 wrapped highlights". Give both links, and say which one is safe to share.

## Rules

- Take every number from the script. `lines` may change the words, never the sums.
- Never put the private page's file, link or numbers in the share-safe one.
- Before they share, show them the shops named on the share-safe page. Add any they would rather hide to `private_shops` in the plan, and run it again.
- Keep jokes about the spending, never about the person, their debt, their health or people they support.
- If `gaps` isn't empty, say what is missing before anything else.
- Never share a page for them. They choose who sees it.
