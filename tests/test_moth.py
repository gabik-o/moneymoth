import copy, json, pathlib, sys, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared" / "scripts"))
sys.dont_write_bytecode = True
import moth

def ex(name): return json.loads((ROOT / "examples" / name).read_text())

class Tidy(unittest.TestCase):
    def setUp(self): self.r = moth.tidy(moth.transactions(ex("transactions.json")), ex("plan.json"))
    def ids(self, k): return sorted(x["id"] for x in self.r["fixes"].get(k, []))
    def test_own_money(self): self.assertEqual(self.ids("own_money"), ["1", "2", "4"])
    def test_card_payment_target(self):
        self.assertEqual(next(x["to"] for x in self.r["fixes"]["own_money"] if x["id"] == "4"), "Credit Card Payment")
    def test_interest(self): self.assertEqual(self.ids("card_interest"), ["5"])
    def test_known_shop(self): self.assertEqual(self.ids("known_shop"), ["6"])
    def test_double(self): self.assertEqual(self.ids("possible_double"), ["8"])
    def test_mixed(self): self.assertEqual(self.ids("mixed_shop"), ["10"])
    def test_big_fee_asks(self): self.assertIsNone(self.r["fixes"]["big_fee"][0]["to"])
    def test_shared_and_pending_skipped(self): self.assertEqual(self.r["checked"], 11)
    def test_new_shops_once(self): self.assertEqual([s["shop"] for s in self.r["new_shops"]].count("Noodle Bar"), 1)

class Budget(unittest.TestCase):
    totals = {"Rent": -1650, "Groceries": -430, "Phone": -65, "Auto Payment": -260, "Gas": -180, "Restaurants & Bars": -600, "Shopping": -300, "Credit Card Payment": -400}
    def test_method_and_gap(self):
        b = moth.budget(ex("plan.json"), self.totals)
        # needs 1650+430+65+260+180+75+25 = 2685 of 4600 = 58%
        self.assertEqual(b["needs_share"], round(2685 / 4600, 3)); self.assertEqual(b["method"], "60/30/10")
        # commitments 1975+100, living 1510
        self.assertEqual((b["commitments"], b["living_now"], b["left_now"]), (2075, 1510, 1015))
    def test_card_payments_not_spending(self):
        self.assertNotIn("card payment", moth.budget(ex("plan.json"), self.totals)["by_group"])
    def test_rung_one(self):
        p = ex("plan.json"); p["income_month"] = 3000
        self.assertEqual(moth.budget(p, self.totals)["rung"]["n"], 1)
    def test_needs_income(self):
        p = ex("plan.json"); p["income_month"] = 0
        with self.assertRaises(moth.MothError): moth.budget(p, self.totals)

class Debt(unittest.TestCase):
    def test_one_debt_matches_hand_sum(self):
        # 1000 at 12%: month 1 interest 10 -> 510 left, month 2 5.10 -> 15.10, month 3 0.151
        p = {"debts": [{"name": "A", "balance": 1000, "rate": 12, "min": 50}]}
        d = moth.debt(p, 500)
        self.assertEqual((d["highest_rate_first"]["months"], d["highest_rate_first"]["interest"]), (3, 15))
    def test_highest_rate_never_costs_more(self):
        d = moth.debt(ex("plan.json"))
        self.assertLessEqual(d["highest_rate_first"]["interest"], d["smallest_first"]["interest"])
    def test_below_minimums(self):
        with self.assertRaises(moth.MothError): moth.debt(ex("plan.json"), 100)
    def test_never_clears(self):
        with self.assertRaises(moth.MothError): moth.debt({"debts": [{"name": "A", "balance": 10000, "rate": 35, "min": 50}]}, 200)
    def test_currency_needs_rate(self):
        with self.assertRaises(moth.MothError): moth.debt({"currency": "USD", "debts": [{"name": "A", "balance": 100, "rate": 20, "min": 50, "currency": "CAD"}]}, 60)

class Week(unittest.TestCase):
    def test_example(self):
        r = moth.week(ex("plan.json"), ex("week.json"))
        self.assertEqual((r["spent"], r["last"], r["level"]), (310, 468, "under"))
        self.assertEqual(r["one_off"], [{"name": "travel", "amount": 120}])
        self.assertEqual(r["moves"][0]["name"], "eating out")
        self.assertEqual([b["name"] for b in r["bills"]], ["Phone", "Car loan", "Rent"])
        self.assertEqual(r["event"]["next"][0]["do"], "Ask when the first pay lands")
    def test_short_on_bills_beats_everything(self):
        w = ex("week.json"); w["cash"] = 1000
        r = moth.week(ex("plan.json"), w)
        self.assertEqual(r["move"]["title"], "Move $1,035 in before Jan 27")  # 1835 due + 200 kept - 1000
    def test_over(self):
        w = ex("week.json"); w["totals"]["Shopping"] = -300
        r = moth.week(ex("plan.json"), w); self.assertEqual((r["level"], r["concern"]["kind"]), ("over", "over"))
    def test_first_week_has_no_comparison(self):
        w = ex("week.json"); w["history"] = []
        r = moth.week(ex("plan.json"), w); self.assertIsNone(r["last"]); self.assertEqual(r["moves"], [])
    def test_stale_named(self):
        w = ex("week.json"); w["accounts"][0]["needs_reconnect"] = True
        r = moth.week(ex("plan.json"), w); self.assertEqual(r["stale"][0]["name"], "Everyday"); self.assertIn("Everyday", r["move_note"])
    def test_money_sent_is_shown_not_counted(self):
        w = ex("week.json"); w["sent"] = -250
        r = moth.week(ex("plan.json"), w); self.assertEqual((r["sent"], r["spent"]), (250, 310))
    def test_month_end_bills(self):
        self.assertEqual([d.isoformat() for d in moth.due_dates({"next": "2027-01-31", "every": "month"}, moth.day("2027-02-01"), moth.day("2027-03-31"))], ["2027-02-28", "2027-03-31"])
    def test_seven_days_only(self):
        w = ex("week.json"); w["week_end"] = "2027-01-24"
        with self.assertRaises(moth.MothError): moth.week(ex("plan.json"), w)
    def test_shop_text_cannot_break_page(self):
        r = moth.week(ex("plan.json"), ex("week.json")); r["bills"][0]["name"] = "</script><b>x"
        out = moth.page(r, (ROOT / "shared/assets/weekly.html").read_text()); self.assertNotIn("</script><b>x", out)

def txn(id, amount, shop, category, account, date="2027-01-04", **more):
    return dict({"id": id, "date": date, "amount": amount, "merchant": shop, "category": category, "account_id": account}, **more)

class TidyPairs(unittest.TestCase):
    def fixes(self, *rows, **plan): return moth.tidy(moth.transactions(list(rows)), dict(ex("plan.json"), **plan))["fixes"]
    def test_purchase_and_deposit_is_a_question(self):
        f = self.fixes(txn("a", -50, "Grocer", "Groceries", "a1"), txn("b", 50, "Friend", "Other Income", "a4", "2027-01-06"))
        self.assertNotIn("own_money", f)
        self.assertEqual([(x["id"], x["pair"], x["to"]) for x in f["maybe_own_money"]], [("a", "b", None)])
    def test_real_transfer_wins_over_lookalike(self):
        f = self.fixes(txn("a", -50, "Grocer", "Groceries", "a1"), txn("b", -50, "Online transfer", "Shopping", "a1"),
                       txn("c", 50, "Online transfer", "Other Income", "a4"))
        self.assertEqual([x["id"] for x in f["own_money"]], ["b", "c"]); self.assertNotIn("maybe_own_money", f)
    def test_question_does_not_hide_known_shop(self):
        f = self.fixes(txn("a", -50, "Corner Grocer", "Shopping", "a1"), txn("b", 50, "Friend", "Other Income", "a4"))
        self.assertEqual([x["id"] for x in f["known_shop"]], ["a"])
    def test_two_currencies_are_not_a_pair(self):
        f = self.fixes(txn("a", -50, "Online transfer", "Transfer", "a1", currency="USD"), txn("b", 50, "Online transfer", "Other Income", "a4"), rates={"USD": 1.4})
        self.assertEqual(f, {})

class Currency(unittest.TestCase):
    usd = [{"name": "US card", "balance": 1000, "rate": 20, "min": 100, "currency": "USD"}]
    def shops(self, plan, *rows): return moth.tidy(moth.transactions(list(rows)), plan)["new_shops"]
    def test_budget_converts_minimums(self):
        p = dict(ex("plan.json"), debts=self.usd, rates={"USD": 1.4})
        self.assertEqual(moth.budget(p, {"Rent": -1650})["commitments"], 1790)
    def test_budget_needs_a_rate(self):
        with self.assertRaisesRegex(moth.MothError, "USD to CAD"): moth.budget(dict(ex("plan.json"), debts=self.usd), {"Rent": -1650})
    def test_tidy_converts_shop_totals(self):
        p = dict(ex("plan.json"), rates={"USD": 1.4})
        self.assertEqual(self.shops(p, txn("a", -100, "Diner", "Shopping", "a1", currency="USD"))[0]["total"], 140)
    def test_tidy_uses_the_accounts_currency(self):
        p = dict(ex("plan.json"), rates={"USD": 1.4}); p["accounts"]["us"] = {"name": "US card", "job": "card", "currency": "USD"}
        self.assertEqual(self.shops(p, txn("a", -100, "Diner", "Shopping", "us"))[0]["total"], 140)
    def test_fixes_name_their_currency(self):
        p = dict(ex("plan.json"), rates={"USD": 1.4})
        r = moth.tidy(moth.transactions([txn("a", -50, "Corner Grocer", "Shopping", "a1", currency="USD")]), p)
        self.assertEqual(r["fixes"]["known_shop"][0]["currency"], "USD")

class LeftNow(unittest.TestCase):
    def b(self, **more): return moth.budget(ex("plan.json"), dict({"Rent": -1650, "Groceries": -430}, **more))
    def test_fees_are_commitments(self):
        a, b = self.b(), self.b(**{"Financial Fees": -500})
        self.assertEqual((a["left_now"] - b["left_now"], b["commitments"] - a["commitments"]), (500, 500))
    def test_one_offs_come_off_what_is_left(self):
        a, b = self.b(), self.b(**{"Travel & Vacation": -800})
        self.assertEqual((a["left_now"] - b["left_now"], b["one_offs"], b["commitments"]), (800, 800, a["commitments"]))
    def test_one_offs_count_for_rung_one(self):
        self.assertEqual(self.b(**{"Travel & Vacation": -3000})["rung"]["n"], 1)
    def test_missing_rate_is_a_plain_message(self):
        for blank in ({"rate": None}, {}):
            p = ex("plan.json"); p["debts"] = [dict({"name": "Maple Card", "balance": 2400, "min": 75}, **blank)]
            with self.assertRaisesRegex(moth.MothError, "Maple Card needs an interest rate"): moth.budget(p, {"Rent": -1650})

class SafeMove(unittest.TestCase):
    def week(self, plan=None, **data):
        return moth.week(dict(ex("plan.json"), events=[], **(plan or {})), dict(ex("week.json"), **data))
    def test_sends_spare_when_cash_allows(self): self.assertEqual(self.week()["move"]["title"], "Send $70 to Maple Card")
    def test_send_never_eats_bills_or_cushion(self):
        # 2075 - 1835 due - 200 kept = 40
        self.assertEqual(self.week(cash=2075)["move"]["title"], "Send $40 to Maple Card")
        self.assertEqual(self.week(cash=2040)["move"]["title"], "Keep the same limit")
    def test_low_cash_without_bills(self):
        r = self.week({"bills": []}, cash=50)
        self.assertEqual((r["concern"]["kind"], r["move"]["title"]), ("cushion", "Move $150 in"))
    def test_unknown_cash_never_sends(self): self.assertEqual(self.week(cash=None)["move"]["title"], "Keep the same limit")
    def test_stale_account_never_sends(self):
        r = self.week(accounts=[{"name": "Everyday", "last_synced": "2027-01-23", "needs_reconnect": True}])
        self.assertEqual(r["move"]["title"], "Keep the same limit"); self.assertIn("out of date", r["move"]["text"])

class LastWeek(unittest.TestCase):
    def last(self, start): return moth.week(ex("plan.json"), dict(ex("week.json"), history=[{"week_start": start, "totals": {"Groceries": -100}}]))["last"]
    def test_week_before(self): self.assertEqual(self.last("2027-01-10"), 100)
    def test_report_run_two_days_late(self): self.assertEqual(self.last("2027-01-08"), 100)
    def test_skipped_week_is_not_last_week(self): self.assertIsNone(self.last("2027-01-03"))
    def test_overlapping_week_is_not_last_week(self): self.assertIsNone(self.last("2027-01-12"))

class Repeats(unittest.TestCase):
    def dates(self, every, next="2027-01-31", end="2028-02-28"):
        return [d.isoformat() for d in moth.due_dates({"name": "Bill", "next": next, "every": every}, moth.day("2027-01-01"), moth.day(end))]
    def test_quarter(self): self.assertEqual(self.dates("quarter", end="2027-12-31"), ["2027-01-31", "2027-04-30", "2027-07-31", "2027-10-31"])
    def test_year(self): self.assertEqual(self.dates("year"), ["2027-01-31", "2028-01-31"])
    def test_leap_day(self): self.assertEqual(self.dates("year", "2024-02-29", "2028-12-31"), ["2027-02-28", "2028-02-29"])
    def test_common_wording(self): self.assertEqual(self.dates("Biweekly", end="2027-02-28"), ["2027-01-31", "2027-02-14", "2027-02-28"])
    def test_unknown_wording_stops(self):
        with self.assertRaisesRegex(moth.MothError, "Bill.*fortnight"): self.dates("fortnight")

class Repo(unittest.TestCase):
    def test_copies_match(self):
        for src in (ROOT / "shared").rglob("*"):
            if src.is_file():
                for copy_ in ROOT.glob(f"skills/*/{src.relative_to(ROOT / 'shared')}"):
                    self.assertEqual(src.read_bytes(), copy_.read_bytes(), f"{copy_} is out of date: run tools/sync.py")

if __name__ == "__main__": unittest.main()
