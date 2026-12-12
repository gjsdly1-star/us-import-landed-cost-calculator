#!/usr/bin/env python3
"""US import landed cost and Amazon FBA list price — free command-line calculator.

Standard library only; Python 3.9+. No account, no key, no network call.

Two questions, one file:

    landed cost   What does one unit really cost once the goods, freight,
                  insurance, every duty layer and the CBP entry fees (MPF, HMF,
                  broker) are added up?

    list price    At that landed cost, a marketplace fee and your target margin,
                  what must the listing say — and what is left if you price it
                  somewhere else?

Rates are the US rules as checked on RATES["checked"] (see rates/2027.json for
the notice behind every line):

    MPF   0.3464% of entered value, FY2027 floor $34.58, cap $670.86
    HMF   0.125%, vessel cargo only
    Section 301 China lists   25% (Lists 1-3), 7.5% (List 4A), 25/50/100% on
                              the four-year-review lines; List 4B was suspended
                              and is never added
    Section 301 forced-labour action (entries from 2026-07-24)  10% or 12.5%
                              on top of MFN for the listed origins; a Section
                              232 line is exempt from it
    Section 232 / AD / CVD    rates you type — they belong to a proclamation or
                              to a case record, not to this file

US customs value is the FOB goods value. International freight and insurance are
part of the landed cost but NOT part of the duty base, which is why a freight
change never moves the duty line here.

This is a planning estimate, not a customs entry and not legal advice. The rate
on your entry summary, and a broker's classification of your HTS line, govern.

Usage
    python3 landedcost.py                          # the reference order
    python3 landedcost.py --preset apparel
    python3 landedcost.py --fob 6.80 --units 1200 --mfn 16.5 --s301 7.5 \
        --origin CN --freight 1850 --fba-fee 4.95 --margin 25
    python3 landedcost.py --compare                # all six preset orders
    python3 landedcost.py --compare --csv
    python3 landedcost.py --fob 4.20 --units 1000 --mfn 2.6 --s301 25 --json

Online: 13 free calculators and the full multi-SKU app at https://dutystack.pages.dev/
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import sys
from typing import Any, Dict, List, Optional

__version__ = "1.0.0"

EPS = 1e-9

# --------------------------------------------------------------------- rates

RATES: Dict[str, Any] = {
    "checked": "2026-12-06",
    "fiscal_year": 2027,
    "mpf": {"rate_pct": 0.3464, "min": 34.58, "max": 670.86},
    "hmf": {"rate_pct": 0.125},
    "china_301": {
        0.0: "none — List 4B (suspended) or an unlisted line",
        7.5: "List 4A",
        25.0: "Lists 1-3",
        50.0: "four-year review increase",
        100.0: "four-year review increase",
    },
    "entry": {
        "informal_auto": 2.77,
        "informal_manual": 8.30,
        "informal_cbp": 12.45,
        "informal_max_value": 2500.0,
        "formal_manual_surcharge": 4.15,
    },
}

# The 2026 Section 301 forced-labour layer. "flat" adds the rate on top of MFN;
# "topup" lifts MFN + this layer to `combined` in total; "none" pays nothing.
ORIGINS: Dict[str, Dict[str, Any]] = {
    "CN": {"label": "China", "mode": "flat", "rate": 12.5},
    "VN": {"label": "Vietnam", "mode": "flat", "rate": 12.5},
    "TH": {"label": "Thailand", "mode": "flat", "rate": 12.5},
    "MY": {"label": "Malaysia", "mode": "flat", "rate": 10.0},
    "ID": {"label": "Indonesia", "mode": "flat", "rate": 10.0},
    "IN": {"label": "India", "mode": "flat", "rate": 10.0},
    "BD": {"label": "Bangladesh", "mode": "flat", "rate": 10.0},
    "KH": {"label": "Cambodia", "mode": "flat", "rate": 10.0},
    "PK": {"label": "Pakistan", "mode": "flat", "rate": 10.0},
    "LK": {"label": "Sri Lanka", "mode": "flat", "rate": 10.0},
    "JO": {"label": "Jordan", "mode": "flat", "rate": 10.0},
    "EC": {"label": "Ecuador", "mode": "flat", "rate": 10.0},
    "SV": {"label": "El Salvador", "mode": "flat", "rate": 10.0},
    "GT": {"label": "Guatemala", "mode": "flat", "rate": 10.0},
    "HN": {"label": "Honduras", "mode": "flat", "rate": 10.0},
    "AR": {"label": "Argentina", "mode": "flat", "rate": 10.0},
    "TT": {"label": "Trinidad and Tobago", "mode": "flat", "rate": 10.0},
    "GB": {"label": "United Kingdom", "mode": "flat", "rate": 10.0},
    "MX": {"label": "Mexico", "mode": "flat", "rate": 10.0},
    "CA": {"label": "Canada", "mode": "flat", "rate": 10.0},
    "EU": {"label": "European Union", "mode": "topup", "combined": 10.0},
    "TW": {"label": "Taiwan", "mode": "topup", "combined": 10.0},
    "JP": {"label": "Japan", "mode": "topup", "combined": 12.5},
    "KR": {"label": "South Korea", "mode": "topup", "combined": 12.5},
    "CH": {"label": "Switzerland", "mode": "topup", "combined": 12.5},
    "O12": {"label": "Other covered origin", "mode": "flat", "rate": 12.5},
    "XX": {"label": "Exempt — 232 / USMCA / no action", "mode": "none", "rate": 0.0},
    "OT": {"label": "Other — not covered (check the list)", "mode": "none", "rate": 0.0},
}

# Marketplace and card channels: percentage fee, fixed fee per sale, and
# whether a per-unit fulfilment fee applies (Amazon FBA).
CHANNELS: Dict[str, Dict[str, Any]] = {
    "amazon_fba": {"label": "Amazon FBA", "pct": 15.0, "fixed": 0.0, "fulfillment": True},
    "amazon_fbm": {"label": "Amazon FBM", "pct": 15.0, "fixed": 0.0, "fulfillment": False},
    "shopify": {"label": "Shopify / DTC card", "pct": 2.9, "fixed": 0.30, "fulfillment": False},
    "etsy": {"label": "Etsy", "pct": 9.5, "fixed": 0.25, "fulfillment": False},
    "wholesale": {"label": "Wholesale / B2B", "pct": 0.0, "fixed": 0.0, "fulfillment": False},
    "direct": {"label": "Direct invoice / bank", "pct": 0.0, "fixed": 0.0, "fulfillment": False},
}

# Six orders whose landed cost and list price are reproduced to the cent by the
# DutyStack engine (see tests/test_landedcost.py and the table in README.md).
PRESETS: Dict[str, Dict[str, Any]] = {
    "accessory": {
        "label": "Wireless charger, China List 3",
        "units": 1000, "fob": 4.20, "mfn": 2.6, "s301": 25.0, "origin": "CN",
        "freight": 1850.0, "fba_fee": 4.75, "margin": 25.0,
    },
    "appliance": {
        "label": "Kitchen item, China List 3",
        "units": 600, "fob": 9.60, "mfn": 3.4, "s301": 25.0, "origin": "CN",
        "freight": 1850.0, "fba_fee": 6.10, "margin": 25.0,
    },
    "apparel": {
        "label": "Cotton T-shirt, China List 4A",
        "units": 1200, "fob": 6.80, "mfn": 16.5, "s301": 7.5, "origin": "CN",
        "freight": 1850.0, "fba_fee": 4.95, "margin": 25.0,
    },
    "toys": {
        "label": "Plush toy, China List 4B (suspended)",
        "units": 1500, "fob": 7.50, "mfn": 0.0, "s301": 0.0, "origin": "CN",
        "freight": 1850.0, "fba_fee": 5.60, "margin": 25.0,
    },
    "vietnam_apparel": {
        "label": "The same T-shirt from Vietnam",
        "units": 1200, "fob": 7.10, "mfn": 16.5, "s301": 0.0, "origin": "VN",
        "freight": 1850.0, "fba_fee": 4.95, "margin": 25.0,
    },
    "mexico": {
        "label": "The charger from Mexico",
        "units": 1000, "fob": 4.90, "mfn": 0.0, "s301": 0.0, "origin": "MX",
        "freight": 1850.0, "fba_fee": 4.75, "margin": 25.0,
    },
}
PRESET_ORDER = ["accessory", "appliance", "apparel", "toys", "vietnam_apparel", "mexico"]


# ------------------------------------------------------------------- helpers

def _num(value: Any, fallback: float = 0.0) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return fallback
    return out if math.isfinite(out) else fallback


def round2(value: float) -> float:
    return math.floor(value * 100 + 0.5 + EPS) / 100 if value >= 0 else -math.floor(-value * 100 + 0.5 + EPS) / 100


def money(value: Optional[float]) -> str:
    if value is None:
        return "—"
    cents = int(round(round2(value) * 100))
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return "%s$%s.%02d" % (sign, "{:,}".format(cents // 100), cents % 100)


def pct(value: float, digits: int = 1) -> str:
    return ("%." + str(digits) + "f%%") % value


def round_up_99(value: float) -> float:
    """The next price that ends in .99 at or above `value` — what a listing shows."""
    candidate = math.floor(value) + 0.99
    while candidate + 1e-9 < value:
        candidate += 1.0
    return round2(candidate)


def forced_labor(origin_id: str, mfn_pct: float, s232_pct: float) -> Dict[str, Any]:
    """The Section 301 forced-labour layer for one line."""
    origin = ORIGINS.get(origin_id) or ORIGINS["OT"]
    if _num(s232_pct) > 0:
        return {"rate_pct": 0.0, "mode": "s232-exempt", "origin": origin_id}
    if origin["mode"] == "flat":
        return {"rate_pct": float(origin["rate"]), "mode": "flat", "origin": origin_id}
    if origin["mode"] == "topup":
        return {
            "rate_pct": max(0.0, _num(origin["combined"]) - _num(mfn_pct)),
            "mode": "topup",
            "origin": origin_id,
        }
    return {"rate_pct": 0.0, "mode": "none", "origin": origin_id}


# --------------------------------------------------------------- the landed cost

def quote(
    fob: float,
    units: float,
    mfn: float = 0.0,
    s301: float = 0.0,
    origin: str = "CN",
    freight: float = 0.0,
    insurance_pct: float = 0.4,
    broker: float = 150.0,
    other_fees: float = 85.0,
    s232: float = 0.0,
    ad: float = 0.0,
    cvd: float = 0.0,
    mode: str = "ocean",
    entry: str = "formal",
    mpf_exempt: bool = False,
    hmf_exempt: bool = False,
) -> Dict[str, Any]:
    """One SKU's landed cost, per unit and for the whole order.

    Shipment-level fees (MPF with its floor and cap, HMF on vessel cargo, the
    broker and the other entry charges) are computed once on the entered value
    and then divided by the units, so the per-unit figure times the quantity is
    what the broker will invoice.
    """
    units = _num(units)
    fob = _num(fob)
    if units <= 0:
        raise ValueError("units must be greater than 0")
    if fob <= 0:
        raise ValueError("fob must be greater than 0")

    goods = fob * units
    freight = max(0.0, _num(freight))
    fl = forced_labor(origin, mfn, s232)
    informal = entry in ("informal_auto", "informal_manual", "informal_cbp")

    # Duty, every layer on the FOB (entered) value.
    layers = {
        "mfn": goods * _num(mfn) / 100.0,
        "china301": goods * _num(s301) / 100.0,
        "forced_labor": goods * fl["rate_pct"] / 100.0,
        "s232": goods * _num(s232) / 100.0,
        "ad": goods * _num(ad) / 100.0,
        "cvd": goods * _num(cvd) / 100.0,
    }
    duty = sum(layers.values())

    # Entry fees.
    if mpf_exempt or goods <= 0:
        mpf = 0.0
    elif informal:
        mpf = RATES["entry"][entry]
    else:
        mpf = min(max(goods * RATES["mpf"]["rate_pct"] / 100.0, RATES["mpf"]["min"]),
                  RATES["mpf"]["max"])
    hmf = 0.0 if (hmf_exempt or mode != "ocean" or goods <= 0) else goods * RATES["hmf"]["rate_pct"] / 100.0
    insurance = _num(insurance_pct) / 100.0 * (goods + freight)
    broker = max(0.0, _num(broker))
    other_fees = max(0.0, _num(other_fees))

    landed_total = goods + freight + insurance + duty + mpf + hmf + broker + other_fees

    warnings: List[str] = []
    if not mpf_exempt and not informal and goods * RATES["mpf"]["rate_pct"] / 100.0 < RATES["mpf"]["min"]:
        warnings.append(
            "Entered value is below %s, so the MPF floor of %s applies — on a small "
            "shipment the floor is a real per-unit cost."
            % (money(RATES["mpf"]["min"] / (RATES["mpf"]["rate_pct"] / 100.0)),
               money(RATES["mpf"]["min"])))
    if not mpf_exempt and not informal and goods * RATES["mpf"]["rate_pct"] / 100.0 > RATES["mpf"]["max"]:
        warnings.append(
            "MPF is capped at %s per entry; the percentage stops at %s of entered value."
            % (money(RATES["mpf"]["max"]),
               money(RATES["mpf"]["max"] / (RATES["mpf"]["rate_pct"] / 100.0))))
    if informal and goods > RATES["entry"]["informal_max_value"]:
        warnings.append(
            "Informal entry is limited to %s of shipment value (19 CFR 143.21(a)); "
            "this order has to be filed formally."
            % money(RATES["entry"]["informal_max_value"]))
    if mode == "air":
        warnings.append("Air freight pays no HMF: the 0.125% harbour fee is charged on vessel cargo only.")
    if fl["mode"] == "s232-exempt":
        warnings.append("Section 232 goods are exempt from the forced-labour Section 301 layer; the 232 rate applies instead.")

    duty_pct = (duty / goods * 100.0) if goods else 0.0
    return {
        "units": units,
        "fob": round2(fob),
        "origin": origin,
        "origin_label": (ORIGINS.get(origin) or ORIGINS["OT"])["label"],
        "forced_labor_pct": round2(fl["rate_pct"]),
        "forced_labor_mode": fl["mode"],
        "mfn_pct": round2(_num(mfn)),
        "s301_pct": round2(_num(s301)),
        "s232_pct": round2(_num(s232)),
        "ad_pct": round2(_num(ad)),
        "cvd_pct": round2(_num(cvd)),
        "goods": round2(goods),
        "freight": round2(freight),
        "insurance": round2(insurance),
        "duty": round2(duty),
        "duty_layers": {k: round2(v) for k, v in layers.items()},
        "duty_pct_of_fob": round2(duty_pct),
        "mpf": round2(mpf),
        "hmf": round2(hmf),
        "broker": round2(broker),
        "other_fees": round2(other_fees),
        "landed_total": round2(landed_total),
        "per_unit": {
            "goods": round2(goods / units),
            "freight": round2(freight / units),
            "insurance": round2(insurance / units),
            "duty": round2(duty / units),
            "mfn": round2(layers["mfn"] / units),
            "china301": round2(layers["china301"] / units),
            "forced_labor": round2(layers["forced_labor"] / units),
            "mpf": round2(mpf / units),
            "hmf": round2(hmf / units),
            "broker": round2(broker / units),
            "other_fees": round2(other_fees / units),
            "landed": round2(landed_total / units),
            "duty_pct_of_fob": round2(duty_pct),
            "duty_multiple": round2((duty + mpf + hmf) / goods * 100.0) if goods else 0.0,
        },
        "warnings": warnings,
    }


# ------------------------------------------------------------------ the price

def price_for(
    landed_unit: float,
    fee_pct: float = 15.0,
    fee_fixed: float = 0.0,
    fulfillment: float = 0.0,
    margin_pct: float = 25.0,
    retail: float = 0.0,
) -> Dict[str, Any]:
    """The list price that leaves `margin_pct` of the sale, and what a price leaves.

        price = (landed + fulfilment + fixed fee) / (1 - fee% - margin%)

    A fee structure that cannot deliver the margin (fee% + margin% >= 100)
    returns `impossible` instead of a negative or infinite price.
    """
    fee = min(max(_num(fee_pct), 0.0), 80.0) / 100.0
    fixed = max(0.0, _num(fee_fixed))
    fulfill = max(0.0, _num(fulfillment))
    margin = min(max(_num(margin_pct), 0.0), 80.0)
    base = max(0.0, _num(landed_unit)) + fulfill + fixed

    be_den = 1.0 - fee
    required_den = 1.0 - fee - margin / 100.0
    required = base / required_den if required_den > 0 else None
    recommended = round_up_99(required) if required is not None else None
    price = round2(retail) if _num(retail) > 0 else recommended

    profit = 0.0 if price is None else price * (1.0 - fee) - fixed - fulfill - max(0.0, _num(landed_unit))
    return {
        "fee_pct": round2(fee * 100.0),
        "fee_fixed": round2(fixed),
        "fulfillment": round2(fulfill),
        "margin_asked_pct": round2(margin),
        "break_even": round2(base / be_den) if be_den > 0 else None,
        "required": round2(required) if required is not None else None,
        "recommended": recommended,
        "price": price,
        "profit": round2(profit),
        "margin_realised_pct": round2(profit / price * 100.0) if price else 0.0,
        "roi_pct": round2(profit / landed_unit * 100.0) if _num(landed_unit) > 0 else 0.0,
        "max_landed": round2(price * (1.0 - fee - margin / 100.0) - fixed - fulfill) if price is not None else None,
        "impossible": required is None,
    }


def solve(spec: Dict[str, Any]) -> Dict[str, Any]:
    """A quote plus the price for one order, the way the CLI reports it."""
    channel_id = spec.get("channel", "amazon_fba")
    channel = CHANNELS.get(channel_id) or CHANNELS["amazon_fba"]
    q = quote(
        fob=spec["fob"], units=spec["units"], mfn=spec.get("mfn", 0.0),
        s301=spec.get("s301", 0.0), s232=spec.get("s232", 0.0),
        ad=spec.get("ad", 0.0), cvd=spec.get("cvd", 0.0),
        origin=spec.get("origin", "XX"), freight=spec.get("freight", 0.0),
        insurance_pct=spec.get("insurance_pct", 0.4),
        broker=spec.get("broker", 150.0), other_fees=spec.get("other_fees", 85.0),
        mode=spec.get("mode", "ocean"), entry=spec.get("entry", "formal"),
        mpf_exempt=bool(spec.get("mpf_exempt")), hmf_exempt=bool(spec.get("hmf_exempt")),
    )
    fulfillment = spec.get("fba_fee", 0.0) if channel["fulfillment"] else 0.0
    pricing = price_for(
        landed_unit=q["landed_total"] / q["units"],
        fee_pct=spec.get("fee_pct", channel["pct"]),
        fee_fixed=spec.get("fee_fixed", channel["fixed"]),
        fulfillment=fulfillment,
        margin_pct=spec.get("margin", 25.0),
        retail=spec.get("retail", 0.0),
    )
    return {"quote": q, "pricing": pricing, "channel": channel_id,
            "channel_label": channel["label"], "label": spec.get("label", "")}


# --------------------------------------------------------------------- output

def format_report(result: Dict[str, Any]) -> str:
    q = result["quote"]
    p = result["pricing"]
    out = io.StringIO()
    w = out.write

    w("US IMPORT LANDED COST — FY%s rates, checked %s\n" % (RATES["fiscal_year"], RATES["checked"]))
    if result.get("label"):
        w("%s\n" % result["label"])
    w("=" * 62 + "\n")
    w("Order            %s units at FOB %s — %s\n"
      % ("{:,}".format(int(q["units"])), money(q["fob"]), q["origin_label"]))
    w("Duty on the FOB  MFN %s + China 301 %s + forced-labour 301 %s"
      % (pct(q["mfn_pct"]), pct(q["s301_pct"]), pct(q["forced_labor_pct"])))
    if q["s232_pct"]:
        w(" + 232 %s" % pct(q["s232_pct"]))
    if q["ad_pct"] or q["cvd_pct"]:
        w(" + AD %s + CVD %s" % (pct(q["ad_pct"]), pct(q["cvd_pct"])))
    w("\n\n")
    w("PER UNIT\n")
    rows = [
        ("Goods (FOB)", q["per_unit"]["goods"], p["price"] or 0),
        ("Freight", q["per_unit"]["freight"], 0),
        ("Insurance", q["per_unit"]["insurance"], 0),
        ("MFN duty", q["per_unit"]["mfn"], 0),
        ("China Section 301", q["per_unit"]["china301"], 0),
        ("Forced-labour 301", q["per_unit"]["forced_labor"], 0),
        ("MPF", q["per_unit"]["mpf"], 0),
        ("HMF", q["per_unit"]["hmf"], 0),
        ("Broker", q["per_unit"]["broker"], 0),
        ("Other entry fees", q["per_unit"]["other_fees"], 0),
    ]
    for name, amount, _ in rows:
        w("  %-22s %10s" % (name, money(amount)))
        if p["price"]:
            w("   %5s of the price" % pct(amount / p["price"] * 100.0))
        w("\n")
    w("  %-22s %10s" % ("LANDED A UNIT", money(q["per_unit"]["landed"])))
    if p["price"]:
        w("   %5s of the price" % pct(q["per_unit"]["landed"] / p["price"] * 100.0))
    w("\n")
    w("  Duty and fees are %s of the FOB price (%s a unit)\n"
      % (pct(q["duty_pct_of_fob"]), money(q["per_unit"]["duty"])))

    w("\nORDER TOTAL\n")
    w("  Goods %s · freight %s · insurance %s\n"
      % (money(q["goods"]), money(q["freight"]), money(q["insurance"])))
    w("  Duty %s (of which China 301 %s, forced-labour 301 %s)\n"
      % (money(q["duty"]), money(q["duty_layers"]["china301"]), money(q["duty_layers"]["forced_labor"])))
    w("  MPF %s · HMF %s · broker %s · other %s\n"
      % (money(q["mpf"]), money(q["hmf"]), money(q["broker"]), money(q["other_fees"])))
    w("  LANDED TOTAL %s\n" % money(q["landed_total"]))

    w("\nPRICE — %s, %s referral fee + %s fulfilment, %s target margin\n"
      % (result["channel_label"], pct(p["fee_pct"], 2), money(p["fulfillment"]), pct(p["margin_asked_pct"])))
    if p["impossible"]:
        w("  A fee of %s plus a %s margin leaves nothing: no price can deliver both.\n"
          % (pct(p["fee_pct"], 2), pct(p["margin_asked_pct"])))
    else:
        w("  Break-even list price    %s\n" % money(p["break_even"]))
        w("  Required list price      %s\n" % money(p["required"]))
        w("  List price to charge     %s (ends in .99)\n" % money(p["price"]))
        w("  Profit a unit            %s (%s of the price, %s on the landed cost)\n"
          % (money(p["profit"]), pct(p["margin_realised_pct"]), pct(p["roi_pct"])))
        w("  Most you can pay FOB     %s for that price and margin\n" % money(result.get("landed_max_fob")))
        w("\nMARGIN LADDER\n")
        for row in result["landed_ladder"]:
            w("  %5s margin   required %9s   list %9s   profit %9s\n"
              % (pct(row["margin"], 0), money(row["required"]), money(row["price"]), money(row["profit"])))

    if q["warnings"]:
        w("\nNOTES\n")
        for note in q["warnings"]:
            w("  · %s\n" % note)
    w("\nPlanning estimate, not a customs entry. Rates checked %s; the rate on\n"
      "your entry summary governs. https://dutystack.pages.dev/\n" % RATES["checked"])
    return out.getvalue()


def _attach_max_fob(result: Dict[str, Any]) -> Dict[str, Any]:
    """The highest FOB price that still leaves the target margin at this price,
    plus the margin ladder the report prints."""
    q, p = result["quote"], result["pricing"]
    unit_landed = q["landed_total"] / q["units"]

    result["landed_max_fob"] = None
    if p["max_landed"] is not None and q["goods"] > 0:
        fixed_unit = (q["per_unit"]["freight"] + q["per_unit"]["insurance"]
                      + q["per_unit"]["broker"] + q["per_unit"]["other_fees"])
        ad_valorem = (q["mfn_pct"] + q["s301_pct"] + q["forced_labor_pct"] + q["s232_pct"]
                      + q["ad_pct"] + q["cvd_pct"]) / 100.0
        if q["per_unit"]["mpf"] > 0:
            ad_valorem += RATES["mpf"]["rate_pct"] / 100.0
        if q["per_unit"]["hmf"] > 0:
            ad_valorem += RATES["hmf"]["rate_pct"] / 100.0
        result["landed_max_fob"] = round2(max(0.0, (p["max_landed"] - fixed_unit) / (1.0 + ad_valorem)))

    base = unit_landed + p["fulfillment"] + p["fee_fixed"]
    ladder = []
    for margin in (10, 15, 20, 25, 30, 35, 40):
        den = 1 - p["fee_pct"] / 100.0 - margin / 100.0
        if den <= 0:
            ladder.append({"margin": margin, "required": None, "price": None, "profit": None})
            continue
        required = base / den
        price = round_up_99(required)
        ladder.append({
            "margin": margin,
            "required": round2(required),
            "price": price,
            "profit": round2(price * (1 - p["fee_pct"] / 100.0) - p["fee_fixed"] - p["fulfillment"] - unit_landed),
        })
    result["landed_ladder"] = ladder
    return result


def solve_full(spec: Dict[str, Any]) -> Dict[str, Any]:
    return _attach_max_fob(solve(spec))


def table(rows: List[Dict[str, Any]]) -> str:
    out = io.StringIO()
    out.write("%-46s %8s %8s %7s %10s %10s\n"
              % ("ORDER", "FOB", "LANDED", "DUTY%", "LIST PRICE", "PROFIT"))
    out.write("-" * 94 + "\n")
    for r in rows:
        q, p = r["quote"], r["pricing"]
        out.write("%-46s %8s %8s %7s %10s %10s\n"
                  % (r["label"][:46], money(q["fob"]), money(q["per_unit"]["landed"]),
                     pct(q["duty_pct_of_fob"], 0), money(p["price"]), money(p["profit"])))
    out.write("-" * 94 + "\n")
    out.write("Landed and list price for the same order, %s target margin, Amazon FBA\n"
              % pct(25, 0))
    out.write("fees as typed. Rates checked %s. https://dutystack.pages.dev/\n" % RATES["checked"])
    return out.getvalue()


# ------------------------------------------------------------------------ CLI

def build_spec_from_args(args: argparse.Namespace) -> Dict[str, Any]:
    # With no price and no preset, report the reference order (a $4.20 FOB
    # accessory from China on China List 3), which is what the online
    # calculator opens on too.
    args_preset = getattr(args, "preset", None)
    if not args_preset and getattr(args, "fob", None) is None and getattr(args, "units", None) is None:
        args_preset = "accessory"
    preset = PRESETS.get(args_preset or "", None)
    spec: Dict[str, Any] = dict(preset) if preset else {}
    for key in ("fob", "units", "mfn", "s301", "s232", "ad", "cvd", "freight",
                "insurance_pct", "broker", "other_fees", "fba_fee", "margin",
                "fee_pct", "fee_fixed", "retail"):
        value = getattr(args, key, None)
        if value is not None:
            spec[key] = float(value)
    if getattr(args, "origin", None):
        spec["origin"] = args.origin.upper()
    for key in ("mode", "entry", "channel"):
        value = getattr(args, key, None)
        if value:
            spec[key] = value
    spec.setdefault("origin", "CN")
    if "fob" not in spec or "units" not in spec:
        raise SystemExit("Need a FOB price and a unit count (or --preset). See --help.")
    return spec


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="landedcost",
        description="US import landed cost and Amazon FBA list price, FY2027 rates, no dependencies.",
        epilog="13 free online calculators and the full multi-SKU app: https://dutystack.pages.dev/",
    )
    parser.add_argument("--fob", type=float, help="FOB price of one unit, USD")
    parser.add_argument("--units", type=float, help="units in the order")
    parser.add_argument("--mfn", type=float, default=None, help="MFN (general) duty rate of the HTS line, %%")
    parser.add_argument("--s301", type=float, default=None,
                        help="China Section 301 rate, %%: 0, 7.5, 25, 50 or 100")
    parser.add_argument("--s232", type=float, default=None, help="Section 232 rate, %%")
    parser.add_argument("--ad", type=float, default=None, help="antidumping cash-deposit rate, %%")
    parser.add_argument("--cvd", type=float, default=None, help="countervailing duty rate, %%")
    parser.add_argument("--origin", help="origin code, e.g. CN, VN, MX, KR, EU, XX (see --origins)")
    parser.add_argument("--freight", type=float, default=None, help="total international freight for the order, USD")
    parser.add_argument("--insurance-pct", dest="insurance_pct", type=float, default=None,
                        help="cargo insurance, %% of goods + freight (default 0.4)")
    parser.add_argument("--broker", type=float, default=None, help="customs broker fee for the entry, USD")
    parser.add_argument("--other-fees", dest="other_fees", type=float, default=None,
                        help="other entry charges for the order, USD")
    parser.add_argument("--mode", choices=["ocean", "air"], help="transport mode (HMF is vessel only)")
    parser.add_argument("--entry", choices=["formal", "informal_auto", "informal_manual", "informal_cbp"],
                        help="CBP entry procedure")
    parser.add_argument("--mpf-exempt", dest="mpf_exempt", action="store_true",
                        help="no MPF (e.g. USMCA-originating goods, 19 CFR 24.23(c))")
    parser.add_argument("--hmf-exempt", dest="hmf_exempt", action="store_true",
                        help="no HMF (cargo not unladen from a vessel)")
    parser.add_argument("--channel", choices=list(CHANNELS), help="selling channel (default amazon_fba)")
    parser.add_argument("--fba-fee", dest="fba_fee", type=float, default=None,
                        help="Amazon FBA fulfilment fee per unit, USD")
    parser.add_argument("--fee-pct", dest="fee_pct", type=float, default=None,
                        help="channel fee, %% of the sale (overrides the channel)")
    parser.add_argument("--fee-fixed", dest="fee_fixed", type=float, default=None,
                        help="channel fixed fee per sale, USD (overrides the channel)")
    parser.add_argument("--margin", type=float, default=None, help="target margin, %% of the sale price")
    parser.add_argument("--retail", type=float, default=None,
                        help="a price you are considering; report what it leaves")
    parser.add_argument("--preset", choices=PRESET_ORDER, help="one of the six reference orders")
    parser.add_argument("--compare", action="store_true", help="the six reference orders side by side")
    parser.add_argument("--csv", action="store_true", help="with --compare, print CSV")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--origins", action="store_true", help="list origin codes and their forced-labour layer")
    parser.add_argument("--version", action="version", version="landedcost " + __version__)
    args = parser.parse_args(argv)

    if args.origins:
        for code, row in ORIGINS.items():
            print("%-4s %-38s %s" % (code, row["label"],
                                     ("%.1f%% on top of MFN" % row["rate"]) if row["mode"] == "flat"
                                     else ("top-up to %.1f%% in total" % row["combined"]) if row["mode"] == "topup"
                                     else "no layer"))
        return 0

    if args.compare:
        rows = [solve_full(dict(PRESETS[key], label=PRESETS[key]["label"])) for key in PRESET_ORDER]
        if args.csv:
            writer = csv.writer(sys.stdout, lineterminator="\n")
            writer.writerow(["order", "fob", "units", "mfn_pct", "china_301_pct",
                             "forced_labour_pct", "duty_pct_of_fob", "landed_unit",
                             "required_price", "list_price", "profit_unit", "margin_realised_pct"])
            for r in rows:
                q, p = r["quote"], r["pricing"]
                writer.writerow([r["label"], "%.2f" % q["fob"], int(q["units"]), "%.1f" % q["mfn_pct"],
                                 "%.1f" % q["s301_pct"], "%.1f" % q["forced_labor_pct"],
                                 "%.1f" % q["duty_pct_of_fob"], "%.2f" % q["per_unit"]["landed"],
                                 "%.2f" % (p["required"] or 0), "%.2f" % (p["price"] or 0),
                                 "%.2f" % p["profit"], "%.2f" % p["margin_realised_pct"]])
            return 0
        sys.stdout.write(table(rows))
        return 0

    spec = build_spec_from_args(args)
    try:
        result = solve_full(spec)
    except ValueError as exc:
        sys.stderr.write("error: %s\n" % exc)
        return 2
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    sys.stdout.write(format_report(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
