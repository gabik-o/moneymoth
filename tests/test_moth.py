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

class ConnectorShape(unittest.TestCase):
    row = txn("a", -5, "Cafe", "Coffee Shops", "a1")
    def test_monarch_answer_is_unwrapped(self):
        raw = {"result": json.dumps({"transactions": [self.row], "transaction_count": 1})}
        self.assertEqual([t["shop"] for t in moth.transactions(raw)], ["Cafe"])
    def test_pages_join_and_overlaps_drop(self):
        pages = [{"transactions": [self.row, dict(self.row, id="b")], "transaction_count": 3}, {"transactions": [dict(self.row, id="b"), dict(self.row, id="c")], "transaction_count": 3}]
        self.assertEqual([t["id"] for t in moth.join_pages(pages)], ["a", "b", "c"])
    def test_missing_page_stops(self):
        with self.assertRaisesRegex(moth.MothError, "1 of 158"): moth.join_pages([{"transactions": [self.row], "transaction_count": 158}])

def december():
    """Invented month. Living 40+30+20+10+60 = 160, travel 500, rent 1650, interest 25, pay 3000."""
    rows = [("Noodle Bar", -40, "Restaurants & Bars", "2026-12-04"), ("Uber Eats", -30, "Restaurants & Bars", "2026-12-04"),
            ("Noodle Bar", -20, "Restaurants & Bars", "2026-12-11"), ("Noodle Bar", -10, "Restaurants & Bars", "2026-12-18"),
            ("Corner Grocer", -60, "Groceries", "2026-12-07"), ("Sky Air", -500, "Travel & Vacation", "2026-12-09"),
            ("Landlord", -1650, "Rent", "2026-12-01"), ("Maple Bank", -25, "Card Interest", "2026-12-20"),
            ("Quiet Clinic", -900, "Medical", "2026-12-15"), ("Employer", 3000, "Paychecks", "2026-12-15"),
            ("Card payoff", -400, "Credit Card Payment", "2026-12-16"), ("Early", -999, "Shopping", "2026-11-30"), ("Late", -999, "Shopping", "2027-01-01")]
    return [txn(str(n), a, s, c, "a1", d) for n, (s, a, c, d) in enumerate(rows)]

class Wrapped(unittest.TestCase):
    def make(self, period="2026-12", rows=None, plan=None, safe=False, **details):
        return moth.wrapped(dict(ex("plan.json"), **(plan or {})), dict({"period": period}, **details), moth.transactions(rows or december()), safe)
    def card(self, r, kind): return next((c for c in r["cards"] if c["type"] == kind), None)

    def test_month(self):
        r = self.make()
        self.assertEqual((r["kind"], r["title"], r["label"], r["partial"]), ("month", "December 2026", "December 1 to 31, 2026", False))
        self.assertEqual(r["spent"], 3235)  # 160 + 500 + 1650 + 25 + 900; card payment and other months left out
    def test_year(self):
        r = self.make("2026")
        self.assertEqual((r["kind"], r["title"], r["label"]), ("year", "2026", "January 1 to December 31, 2026"))
        self.assertEqual(r["spent"], 3235 + 999)
    def test_unfinished_period(self):
        r = self.make(through="2026-12-10")
        self.assertEqual((r["label"], r["partial"], r["spent"]), ("December 1 to 10, 2026", True, 40 + 30 + 60 + 500 + 1650))
    def test_bad_periods(self):
        for bad in ("2026-13", "Dec 2026", "", None):
            with self.assertRaises(moth.MothError): self.make(bad)
        with self.assertRaises(moth.MothError): self.make(through="2027-01-05")
        with self.assertRaisesRegex(moth.MothError, "No spending"): self.make("2025-03")
    def test_refund_lowers_spending(self):
        self.assertEqual(self.make(rows=december() + [txn("r", 15, "Noodle Bar", "Restaurants & Bars", "a1", "2026-12-28")])["spent"], 3220)
    def test_uncounted_and_pending_left_out(self):
        more = [txn("x", -70, "Shared", "Groceries", "a3", "2026-12-05"), txn("y", -70, "Later", "Groceries", "a1", "2026-12-05", pending=True)]
        self.assertEqual(self.make(rows=december() + more)["spent"], 3235)
    def test_foreign_money_is_converted(self):
        self.assertEqual(self.make(rows=december() + [txn("u", -100, "Diner", "Shopping", "a1", "2026-12-05", currency="USD")], plan={"rates": {"USD": 1.4}})["spent"], 3375)

    def test_top_shops(self):
        c = self.card(self.make(), "shops")
        self.assertEqual((c["shops"][0]["name"], c["shops"][0]["times"], c["shops"][0]["spent"]), ("Noodle Bar", 3, 70))
        names = [x["name"] for x in c["shops"]]
        for hidden in ("Quiet Clinic", "Landlord", "Maple Bank", "Employer"): self.assertNotIn(hidden, names)
    def test_private_shops_never_named(self):
        for safe in (False, True): self.assertNotIn("Noodle Bar", json.dumps(self.make(plan={"private_shops": ["noodle bar"]}, safe=safe)))
    def test_health_shops_never_named(self): self.assertNotIn("Quiet Clinic", json.dumps(self.make()))
    def test_biggest_day_skips_rent_and_health(self):
        c = self.card(self.make(), "day"); self.assertEqual((c["date"], c["total"]), ("Wednesday, December 9", 500))
    def test_favourite_day(self):
        c = self.card(self.make(), "clock"); self.assertEqual((c["day"], c["grid"]), ("Friday", "month")); self.assertEqual(len(c["cells"]), 31)
        c = self.card(self.make("2026"), "clock"); self.assertEqual((c["grid"], len(c["cells"]), len(c["cells"][0])), ("year", 12, 7))
    def test_food_adds_to_100(self):
        c = self.card(self.make(), "food"); self.assertEqual([(p["name"], p["share"]) for p in c["parts"]], [("Eating out", 44), ("Delivery", 19), ("Groceries", 37)])
    def test_money_in_and_out(self):
        c = self.card(self.make(), "flow"); self.assertEqual((c["in"], c["out"]), (3000, 3235)); self.assertIn("$235", c["head"])
        self.assertEqual((sum(b["in"] for b in c["bars"]), sum(b["out"] for b in c["bars"])), (3000, 3235))
        self.assertEqual(len(self.card(self.make("2026"), "flow")["bars"]), 12)
    def test_against_the_period_before(self):
        prev = {"totals": {"Restaurants & Bars": -300, "Groceries": -60, "Rent": -1650}}
        c = self.card(self.make(previous=prev), "moves"); self.assertEqual((c["moves"][0]["name"], c["before"]), ("health", "November 2026"))
        self.assertIsNone(self.card(self.make(), "moves"))
        self.assertIsNone(self.card(self.make(previous=prev, through="2026-12-20"), "moves"))
    def test_have_and_owe(self):
        c = self.card(self.make(have=[{"name": "Everyday", "amount": 1900}], owe=[{"name": "Maple Card", "amount": 2400, "before": 2600}]), "stand")
        self.assertEqual((c["have_total"], c["owe_total"], c["owe_change"]), (1900, 2400, -200)); self.assertIsNone(self.card(self.make(), "stand"))
    def test_ends_with_one_move(self):
        c = self.make()["cards"][-1]; self.assertEqual(c["type"], "end"); self.assertIn("$25", c["move"])  # a quarter of 100 eating out
    def test_missing_data_is_said_first(self):
        r = self.make("2026", accounts=[{"name": "Maple Card", "last_synced": "2026-12-20"}], gaps=["May is missing Maple Card"])
        text = " ".join(r["cards"][0]["gaps"]); self.assertIn("Maple Card last updated Dec 20", text); self.assertIn("May is missing Maple Card", text); self.assertIn("No spending in January", text)
        self.assertEqual(self.make()["cards"][0]["gaps"], [])
    def test_untidy_data_is_counted(self):
        self.assertEqual(self.make()["to_fix"], {})
        self.assertEqual(self.make(rows=december() + [txn("z", -5, "Corner Grocer", "Shopping", "a1", "2026-12-05")])["to_fix"], {"known_shop": 1})
    def test_own_words(self): self.assertEqual(self.card(self.make(lines={"shops": "They know you here"}), "shops")["head"], "They know you here")

class ShareSafe(unittest.TestCase):
    def make(self, period="2026-12", **more):
        d = dict({"period": period, "have": [{"name": "Everyday", "amount": 1900}], "owe": [{"name": "Maple Card", "amount": 2400}], "previous": {"totals": {"Groceries": -61}},
                  "gaps": ["Maple Card is missing May"], "moments": [{"date": "2026-12-09", "title": "Trip", "text": "$500 to Sky Air"}]}, **more)
        return moth.wrapped(ex("plan.json"), d, moth.transactions(december()), True)
    def test_only_safe_cards(self):
        for p in ("2026-12", "2026"): self.assertEqual([c["type"] for c in self.make(p)["cards"]], ["cover", "count", "shops", "food", "clock", "type", "end"])
    def test_no_money_anywhere(self):
        def walk(v, path=""):
            if isinstance(v, dict):
                for k, x in v.items():
                    self.assertNotIn(k, {"spent", "total", "in", "out", "amount", "have_total", "owe_total", "change", "currency", "limit", "to_fix", "move"}, path); walk(x, path + "/" + k)
            elif isinstance(v, list): [walk(x, path) for x in v]
            elif isinstance(v, str): self.assertNotIn("$", v, path)
        for p in ("2026-12", "2026"): walk(self.make(p))
    def test_account_names_stay_out(self):
        text = json.dumps(self.make()); self.assertNotIn("Maple", text); self.assertNotIn("Everyday", text); self.assertIn("Some data is missing", text)
    def test_own_words_with_numbers_are_dropped(self):
        for bad in ("You spent $70 here", "Seventy dollars", "70 well spent"):
            self.assertNotIn(bad, json.dumps(self.make(lines={"shops": bad})))
        self.assertIn("They know you here", json.dumps(self.make(lines={"shops": "They know you here"})))

class WrappedCommand(unittest.TestCase):
    def test_month_from_files_to_pages(self):
        import contextlib, io, tempfile
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d); full, safe = d / "full.json", d / "safe.json"; said = io.StringIO()
            with contextlib.redirect_stdout(said):
                code = moth.main(["wrapped", str(ROOT / "examples/plan.json"), str(ROOT / "examples/wrapped.json"), str(ROOT / "examples/december.json"), "--out", str(full), "--safe-out", str(safe)])
                self.assertEqual(code, 0, said.getvalue())
                for f in (full, safe): self.assertEqual(moth.main(["page", str(f), str(ROOT / "shared/assets/wrapped.html"), "--out", str(f) + ".html"]), 0)
            self.assertFalse(json.loads(full.read_text())["safe"]); self.assertTrue(json.loads(safe.read_text())["safe"])
            self.assertNotIn("__MOTH_DATA__", pathlib.Path(str(safe) + ".html").read_text())

class Repo(unittest.TestCase):
    def test_copies_match(self):
        for src in (ROOT / "shared").rglob("*"):
            if src.is_file():
                for copy_ in ROOT.glob(f"skills/*/{src.relative_to(ROOT / 'shared')}"):
                    self.assertEqual(src.read_bytes(), copy_.read_bytes(), f"{copy_} is out of date: run tools/sync.py")

if __name__ == "__main__": unittest.main()
