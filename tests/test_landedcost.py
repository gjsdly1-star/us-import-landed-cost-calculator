#!/usr/bin/env python3
"""Tests for the free landed-cost calculator.

    python3 tests/test_landedcost.py          # or: python3 -m unittest discover tests

Four groups:

  1. Reference orders — six orders whose landed cost, required price and profit
     are printed by DutyStack's own engine (https://dutystack.pages.dev/). The
     figures below were produced by that engine and are reproduced here to the
     cent, so a change to this file that moves a number shows up immediately.

  2. The rules — MPF floor and cap, HMF on vessel cargo only, the two shapes of
     the 2026 forced-labour layer, Section 232 exempting it, informal entry,
     USMCA-style MPF exemption, and the invariant that the per-unit figure times
     the quantity equals the order total.

  3. The price solver — required price, the .99 recommendation, break-even, the
     impossible corner, and a retail price you set yourself.

  4. The page and the data file — index.html's embedded RATES block must equal
     rates/2027.json, and the page's JavaScript must return the same landed cost
     and price as the Python for the same order (run through QuickJS when it is
     installed; skipped, not failed, when it is not).

Run only the quotation tests on a machine without QuickJS — nothing here needs a
network connection or a key.
"""

import importlib.util
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import landedcost as LC  # noqa: E402

try:  # the page's JavaScript is checked when QuickJS is available
    import quickjs  # type: ignore
except Exception:  # pragma: no cover
    quickjs = None


# Figures printed by the DutyStack engine for the same six orders
# (app/fba-margin.js PRESETS, run 2026-12-12). order: landed unit, required
# list price, list price, profit a unit, realised margin.
REFERENCE = {
    "accessory":       {"landed": 8.03,  "required": 21.31, "price": 21.99, "profit": 5.91, "margin": 26.87},
    "appliance":       {"landed": 17.12, "required": 38.70, "price": 38.99, "profit": 9.92, "margin": 25.44},
    "apparel":         {"landed": 11.09, "required": 26.73, "price": 26.99, "profit": 6.90, "margin": 25.57},
    "toys":            {"landed": 9.90,  "required": 25.83, "price": 25.99, "profit": 6.59, "margin": 25.37},
    "vietnam_apparel": {"landed": 10.97, "required": 26.53, "price": 26.99, "profit": 7.02, "margin": 26.02},
    "mexico":          {"landed": 7.54,  "required": 20.49, "price": 20.99, "profit": 5.55, "margin": 26.44},
}


class TestReferenceOrders(unittest.TestCase):
    """The engine's six orders, reproduced to the cent."""

    def test_every_preset_matches_the_engine(self):
        for key, expected in REFERENCE.items():
            with self.subTest(order=key):
                r = LC.solve_full(dict(LC.PRESETS[key]))
                q, p = r["quote"], r["pricing"]
                self.assertAlmostEqual(q["per_unit"]["landed"], expected["landed"], delta=0.01)
                self.assertAlmostEqual(p["required"], expected["required"], delta=0.01)
                self.assertAlmostEqual(p["price"], expected["price"], delta=0.01)
                self.assertAlmostEqual(p["profit"], expected["profit"], delta=0.01)
                self.assertAlmostEqual(p["margin_realised_pct"], expected["margin"], delta=0.01)

    def test_reference_order_totals_and_layers(self):
        r = LC.solve_full(dict(LC.PRESETS["accessory"]))
        q = r["quote"]
        self.assertAlmostEqual(q["goods"], 4200.00, places=2)
        self.assertAlmostEqual(q["duty"], 1684.20, places=2)
        self.assertAlmostEqual(q["duty_layers"]["mfn"], 109.20, places=2)
        self.assertAlmostEqual(q["duty_layers"]["china301"], 1050.00, places=2)
        self.assertAlmostEqual(q["duty_layers"]["forced_labor"], 525.00, places=2)
        self.assertAlmostEqual(q["mpf"], 34.58, places=2)      # the FY2027 floor
        self.assertAlmostEqual(q["hmf"], 5.25, places=2)
        self.assertAlmostEqual(q["insurance"], 24.20, places=2)  # 0.4% of goods + freight
        self.assertAlmostEqual(q["landed_total"], 8033.23, places=2)
        self.assertAlmostEqual(q["duty_pct_of_fob"], 40.10, places=2)

    def test_max_fob_matches_the_engine(self):
        r = LC.solve_full(dict(LC.PRESETS["accessory"]))
        self.assertAlmostEqual(r["landed_max_fob"], 4.50, delta=0.01)

    def test_margin_ladder_matches_the_engine(self):
        r = LC.solve_full(dict(LC.PRESETS["accessory"]))
        expected = {10: 17.04, 15: 18.26, 20: 19.67, 25: 21.31, 30: 23.24, 35: 25.57, 40: 28.41}
        for row in r["landed_ladder"]:
            self.assertAlmostEqual(row["required"], expected[row["margin"]], delta=0.01)


class TestRules(unittest.TestCase):
    """Each layer and fee behaves like the rule it comes from."""

    def test_per_unit_times_units_is_the_order_total(self):
        q = LC.quote(fob=6.80, units=1200, mfn=16.5, s301=7.5, origin="CN", freight=1850)
        # the per-unit figure is printed to the cent, so the product of the two
        # can only agree to half a cent times the quantity
        self.assertAlmostEqual(q["per_unit"]["landed"] * q["units"], q["landed_total"],
                               delta=0.005 * q["units"] + 0.01)

    def test_mpf_floor_applies_below_the_break_value(self):
        q = LC.quote(fob=1.00, units=100, mfn=0, freight=0)
        self.assertAlmostEqual(q["mpf"], 34.58, places=2)

    def test_mpf_is_capped_on_a_large_entry(self):
        q = LC.quote(fob=500.00, units=1000, mfn=0, freight=0)
        self.assertAlmostEqual(q["mpf"], 670.86, places=2)

    def test_mpf_percentage_between_floor_and_cap(self):
        q = LC.quote(fob=50.00, units=1000, mfn=0, freight=0)   # $50,000 entered value
        self.assertAlmostEqual(q["mpf"], 173.20, places=2)      # 0.3464%

    def test_hmf_is_charged_on_vessel_cargo_only(self):
        ocean = LC.quote(fob=10.00, units=100, freight=0, mode="ocean")
        air = LC.quote(fob=10.00, units=100, freight=0, mode="air")
        self.assertAlmostEqual(ocean["hmf"], 1.25, places=2)    # 0.125% of $1,000
        self.assertEqual(air["hmf"], 0.0)

    def test_hmf_exempt_switch(self):
        q = LC.quote(fob=10.00, units=100, freight=0, hmf_exempt=True)
        self.assertEqual(q["hmf"], 0.0)

    def test_mpf_exempt_switch(self):
        q = LC.quote(fob=10.00, units=100, freight=0, mpf_exempt=True)
        self.assertEqual(q["mpf"], 0.0)

    def test_freight_never_moves_the_duty(self):
        cheap = LC.quote(fob=5.00, units=100, mfn=3, freight=0)
        dear = LC.quote(fob=5.00, units=100, mfn=3, freight=5000)
        self.assertAlmostEqual(cheap["duty"], dear["duty"], places=2)
        self.assertGreater(dear["landed_total"], cheap["landed_total"])

    def test_forced_labour_flat_rates(self):
        self.assertAlmostEqual(LC.quote(fob=10, units=10, origin="CN")["forced_labor_pct"], 12.5)
        self.assertAlmostEqual(LC.quote(fob=10, units=10, origin="VN")["forced_labor_pct"], 12.5)
        self.assertAlmostEqual(LC.quote(fob=10, units=10, origin="MY")["forced_labor_pct"], 10.0)
        self.assertEqual(LC.quote(fob=10, units=10, origin="XX")["forced_labor_pct"], 0.0)

    def test_forced_labour_topup_stops_at_the_combined_rate(self):
        # Korea is a 12.5% top-up: a 6% MFN line pays 6.5% of layer, a 12.5% line pays none.
        low = LC.quote(fob=10, units=10, mfn=6, origin="KR")
        high = LC.quote(fob=10, units=10, mfn=12.5, origin="KR")
        self.assertAlmostEqual(low["forced_labor_pct"], 6.5, places=2)
        self.assertAlmostEqual(high["forced_labor_pct"], 0.0, places=2)
        self.assertAlmostEqual(LC.quote(fob=10, units=10, mfn=2, origin="EU")["forced_labor_pct"], 8.0, places=2)

    def test_section_232_line_pays_no_forced_labour_layer(self):
        q = LC.quote(fob=10, units=10, origin="CN", s232=50)
        self.assertEqual(q["forced_labor_pct"], 0.0)
        self.assertAlmostEqual(q["duty_layers"]["s232"], 50.00, places=2)
        self.assertTrue(any("exempt from the forced-labour" in w for w in q["warnings"]))

    def test_section_301_china_lists(self):
        for rate in (0.0, 7.5, 25.0, 50.0, 100.0):
            with self.subTest(rate=rate):
                q = LC.quote(fob=100, units=10, s301=rate)
                self.assertAlmostEqual(q["duty_layers"]["china301"], 1000 * rate / 100, places=2)

    def test_informal_entry_pays_a_flat_mpf(self):
        q = LC.quote(fob=10, units=10, entry="informal_auto")
        self.assertAlmostEqual(q["mpf"], 2.77, places=2)
        q2 = LC.quote(fob=10, units=10, entry="informal_manual")
        self.assertAlmostEqual(q2["mpf"], 8.30, places=2)

    def test_informal_entry_over_the_limit_warns(self):
        q = LC.quote(fob=500, units=10, entry="informal_auto")
        self.assertTrue(any("limited to $2,500.00" in w for w in q["warnings"]))

    def test_zero_units_is_refused(self):
        with self.assertRaises(ValueError):
            LC.quote(fob=1, units=0)

    def test_ad_and_cvd_stack_on_the_entered_value(self):
        q = LC.quote(fob=10, units=100, ad=30, cvd=5)
        self.assertAlmostEqual(q["duty_layers"]["ad"], 300.00, places=2)
        self.assertAlmostEqual(q["duty_layers"]["cvd"], 50.00, places=2)


class TestPrice(unittest.TestCase):
    """The solver that turns a landed cost into a list price."""

    def test_required_price_and_recommendation(self):
        p = LC.price_for(8.03, fee_pct=15, fulfillment=4.75, margin_pct=25)
        self.assertAlmostEqual(p["required"], 21.30, delta=0.02)
        self.assertAlmostEqual(p["price"], 21.99, delta=0.01)
        self.assertEqual(str(p["price"]).split(".")[-1], "99")

    def test_break_even_leaves_nothing(self):
        p = LC.price_for(8.0323, fee_pct=15, fulfillment=4.75, margin_pct=25)
        self.assertAlmostEqual(p["break_even"] * 0.85 - 4.75, 8.0323, delta=0.01)
        self.assertAlmostEqual(p["profit"], 5.91, delta=0.01)

    def test_fee_plus_margin_over_100_is_impossible(self):
        p = LC.price_for(10, fee_pct=60, margin_pct=45)
        self.assertTrue(p["impossible"])
        self.assertIsNone(p["required"])
        self.assertIsNone(p["price"])

    def test_a_retail_price_reports_what_it_leaves(self):
        p = LC.price_for(8.0323, fee_pct=15, fulfillment=4.75, margin_pct=25, retail=19.99)
        self.assertAlmostEqual(p["price"], 19.99, places=2)
        self.assertAlmostEqual(p["profit"], 4.21, delta=0.01)      # 19.99*0.85 - 4.75 - 8.0323
        self.assertAlmostEqual(p["margin_realised_pct"], 21.06, delta=0.05)

    def test_max_landed_inverts_the_target(self):
        p = LC.price_for(8.0323, fee_pct=15, fulfillment=4.75, margin_pct=25)
        self.assertAlmostEqual(p["max_landed"], 21.99 * 0.60 - 4.75, delta=0.01)

    def test_channel_presets_are_the_usual_fees(self):
        self.assertEqual(LC.CHANNELS["amazon_fba"]["pct"], 15.0)
        self.assertEqual(LC.CHANNELS["shopify"]["pct"], 2.9)
        self.assertAlmostEqual(LC.CHANNELS["shopify"]["fixed"], 0.30)
        self.assertAlmostEqual(LC.CHANNELS["etsy"]["pct"], 9.5)

    def test_settings_that_cannot_be_negative_are_clamped(self):
        p = LC.price_for(-5, fee_pct=-10, fulfillment=-2, margin_pct=-5)
        self.assertEqual(p["fee_pct"], 0.0)
        self.assertEqual(p["fulfillment"], 0.0)


class TestDataAndPage(unittest.TestCase):
    """rates/2027.json and index.html must not drift apart."""

    def setUp(self):
        self.rates = json.loads((ROOT / "rates" / "2027.json").read_text(encoding="utf-8"))
        self.html = (ROOT / "index.html").read_text(encoding="utf-8")

    def test_python_rates_equal_the_data_file(self):
        self.assertAlmostEqual(LC.RATES["mpf"]["rate_pct"], self.rates["mpf"]["rate_pct"], places=4)
        self.assertAlmostEqual(LC.RATES["mpf"]["min"], self.rates["mpf"]["min"], places=2)
        self.assertAlmostEqual(LC.RATES["mpf"]["max"], self.rates["mpf"]["max"], places=2)
        self.assertAlmostEqual(LC.RATES["hmf"]["rate_pct"], self.rates["hmf"]["rate_pct"], places=4)

    def test_page_rates_equal_the_data_file(self):
        block = re.search(r"/\* BEGIN RATES \*/(.*?)/\* END RATES \*/", self.html, re.S)
        self.assertIsNotNone(block, "index.html lost its RATES block")
        page_rates = json.loads(re.search(r"const RATES = (\{.*\});", block.group(1), re.S).group(1))
        self.assertEqual(page_rates, self.rates)

    def test_every_rate_carries_a_source(self):
        for key in ("mpf", "hmf", "section_301_china", "section_301_forced_labor", "mfn"):
            with self.subTest(rate=key):
                self.assertIn("source", self.rates[key])
                self.assertTrue(self.rates[key]["url"].startswith("https://"))

    def test_every_element_the_script_reads_exists(self):
        ids = set(re.findall(r'id="([A-Za-z0-9_-]+)"', self.html))
        script = re.search(r"<script>(.*)</script>", self.html, re.S).group(1)
        referenced = set(re.findall(r'\$\("([A-Za-z0-9_-]+)"\)', script))
        self.assertTrue(referenced, "the page script reads no element by id")
        self.assertEqual(referenced - ids, set(), "the script reads an id the page does not have")
        duplicates = {i for i in ids if self.html.count('id="%s"' % i) > 1}
        self.assertEqual(duplicates, set(), "duplicate ids")

    def test_page_offers_the_free_tools_and_the_paid_app(self):
        self.assertIn("https://dutystack.pages.dev/", self.html)
        self.assertIn("$12/month", self.html)
        self.assertIn("13 free calculators", self.html)

    @unittest.skipIf(quickjs is None, "QuickJS is not installed")
    def test_page_javascript_reproduces_the_python(self):
        script = re.search(r"<script>(.*)</script>", self.html, re.S).group(1)
        ctx = quickjs.Context()
        ctx.eval(
            "var document={addEventListener:function(){},"
            "getElementById:function(){return {value:'0',textContent:'',innerHTML:'',style:{}};},"
            "querySelectorAll:function(){return {forEach:function(){}};}};"
        )
        ctx.eval(script)
        for key, expected in REFERENCE.items():
            with self.subTest(order=key):
                spec = LC.PRESETS[key]
                ctx.set("IN", json.dumps({
                    "fob": spec["fob"], "units": spec["units"], "mfn": spec["mfn"],
                    "s301": spec["s301"], "s232": 0, "origin": spec["origin"],
                    "freight": spec["freight"], "insurancePct": 0.4,
                    "broker": 150, "otherFees": 85, "mode": "ocean", "entry": "formal",
                }))
                q = json.loads(ctx.eval("JSON.stringify(quoteFrom(JSON.parse(IN)))"))
                self.assertAlmostEqual(q["per"]["landed"], expected["landed"], delta=0.005)
                ctx.set("P", json.dumps({"feePct": 15, "fixed": 0,
                                         "fulfillment": spec["fba_fee"], "marginPct": 25}))
                p = json.loads(ctx.eval("JSON.stringify(priceFor(" + str(q["per"]["landed"])
                                        + ", JSON.parse(P)))"))
                self.assertAlmostEqual(p["price"], expected["price"], delta=0.01)
                self.assertAlmostEqual(p["profit"], expected["profit"], delta=0.01)


class TestCommandLine(unittest.TestCase):
    """The CLI a reader copies out of the README."""

    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "landedcost.py"), *args],
                              capture_output=True, text=True, cwd=ROOT)

    def test_default_run_reports_the_reference_order(self):
        out = self.run_cli().stdout
        self.assertIn("$8.03", out)
        self.assertIn("$21.99", out)
        self.assertIn("LANDED TOTAL $8,033.23", out)

    def test_compare_table_lists_six_orders(self):
        out = self.run_cli("--compare").stdout
        self.assertIn("Wireless charger, China List 3", out)
        self.assertIn("The charger from Mexico", out)
        rows = [line for line in out.splitlines()
                if line.startswith(("Wireless", "Kitchen", "Cotton", "Plush", "The same", "The charger"))]
        self.assertEqual(len(rows), 6)

    def test_json_output_parses(self):
        result = json.loads(self.run_cli("--json", "--fob", "4.2", "--units", "1000",
                                         "--mfn", "2.6", "--s301", "25", "--origin", "CN",
                                         "--freight", "1850", "--fba-fee", "4.75").stdout)
        self.assertAlmostEqual(result["quote"]["per_unit"]["landed"], 8.03, delta=0.01)
        self.assertAlmostEqual(result["pricing"]["price"], 21.99, delta=0.01)

    def test_csv_output_has_a_header_and_six_rows(self):
        out = self.run_cli("--compare", "--csv").stdout.strip().splitlines()
        self.assertEqual(len(out), 7)
        self.assertTrue(out[0].startswith("order,fob,units"))

    def test_origins_command_lists_the_layer(self):
        out = self.run_cli("--origins").stdout
        self.assertIn("CN", out)
        self.assertIn("South Korea", out)

    def test_an_order_without_a_price_asks_for_one(self):
        result = self.run_cli("--units", "100")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("FOB price", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
