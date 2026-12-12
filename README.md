# US import landed cost & Amazon FBA price calculator

**A free, dependency-free calculator for what a container really costs and what the listing must say.** In one file: FY2027 MPF and HMF, MFN duty, China Section 301 lists, the 2026 Section 301 forced-labour layer, and the reverse maths from landed cost to an Amazon FBA list price at a target margin.

[![tests](https://github.com/gjsdly1-star/us-import-landed-cost-calculator/actions/workflows/test.yml/badge.svg)](https://github.com/gjsdly1-star/us-import-landed-cost-calculator/actions/workflows/test.yml)
[![MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
[![python](https://img.shields.io/badge/python-3.9%2B-blue.svg)](landedcost.py)

```
$ python3 landedcost.py --preset accessory
US IMPORT LANDED COST — FY2027 rates, checked 2026-12-06
Wireless charger, China List 3
==============================================================
Order            1,000 units at FOB $4.20 — China
Duty on the FOB  MFN 2.6% + China 301 25.0% + forced-labour 301 12.5%

PER UNIT
  Goods (FOB)                 $4.20
  Freight                     $1.85
  Insurance                   $0.02
  MFN duty                    $0.11
  China Section 301           $1.05
  Forced-labour 301           $0.53
  MPF                         $0.03
  HMF                         $0.01
  Broker                      $0.15
  Other entry fees            $0.09
  LANDED A UNIT               $8.03

PRICE — Amazon FBA, 15.00% referral fee + $4.75 fulfilment, 25.0% target margin
  Break-even list price    $15.04
  Required list price      $21.31
  List price to charge     $21.99 (ends in .99)
  Profit a unit            $5.91 (26.9% of the price)
  Most you can pay FOB     $4.50 for that price and margin
```

## The same order, six ways

Every figure below is printed by the CLI, and is reproduced to the cent by the DutyStack engine behind the online calculators (see [Verified numbers](#verified-numbers)).

| Order | FOB | Landed a unit | Duty % of FOB | List at 25% margin | Profit a unit |
|---|---:|---:|---:|---:|---:|
| Wireless charger, China List 3 | $4.20 | **$8.03** | 40% | $21.99 | $5.91 |
| Kitchen item, China List 3 | $9.60 | **$17.12** | 41% | $38.99 | $9.92 |
| Cotton T-shirt, China List 4A | $6.80 | **$11.09** | 36% | $26.99 | $6.90 |
| Plush toy, China List 4B (suspended) | $7.50 | **$9.90** | 12% | $25.99 | $6.59 |
| The same T-shirt from Vietnam | $7.10 | **$10.97** | 29% | $26.99 | $7.02 |
| The charger from Mexico | $4.90 | **$7.54** | 10% | $20.99 | $5.55 |

Read the T-shirt row against the Vietnam row: the same garment, the same 16.5% MFN rate, and 12 cents a unit between them — because the China list rate is 7.5% and the forced-labour layer is a flat 12.5% wherever the goods are made. Read the toy row: **List 4B is suspended**, so a CN line with a free MFN rate pays only the 12.5% layer. The duty on a line is decided by its 10-digit HTS code, not by the country alone.

```
$ python3 landedcost.py --compare          # all six orders
$ python3 landedcost.py --compare --csv    # the same table as CSV
```

## Quick start

Python 3.9 or newer, standard library only. No `pip install`, no account, no key, no network call.

```bash
git clone https://github.com/gjsdly1-star/us-import-landed-cost-calculator.git
cd us-import-landed-cost-calculator

python3 landedcost.py                       # the reference order above
python3 landedcost.py --preset apparel      # one of the six
python3 landedcost.py --origins             # origin codes and their 301 layer

# your own order: a $6.80 FOB T-shirt, 1,200 units, China List 4A
python3 landedcost.py --fob 6.80 --units 1200 --mfn 16.5 --s301 7.5 \
    --origin CN --freight 1850 --fba-fee 4.95 --margin 25
```

Useful flags:

| Flag | What it does |
|---|---|
| `--fob`, `--units` | the only two required numbers: price a unit and how many |
| `--mfn`, `--s301`, `--s232`, `--ad`, `--cvd` | the duty rates of your HTS line, in percent |
| `--origin CN` | applies the 2026 Section 301 forced-labour layer for that origin (`--origins` lists them) |
| `--freight`, `--insurance-pct`, `--broker`, `--other-fees` | getting it here; default 0.4% insurance, $150 broker, $85 other |
| `--mode ocean\|air` | HMF (0.125%) is charged on vessel cargo only |
| `--entry formal\|informal_auto\|informal_manual` | a formal entry pays 0.3464% with a floor and a cap; an informal one pays a flat fee |
| `--mpf-exempt`, `--hmf-exempt` | e.g. USMCA-originating goods (19 CFR 24.23(c)) or a truck move |
| `--channel amazon_fba\|amazon_fbm\|shopify\|etsy\|wholesale` | the fee the selling channel takes |
| `--fba-fee`, `--fee-pct`, `--fee-fixed` | your own fulfilment and fee numbers override the channel |
| `--margin 25` | target margin as a share of the **sale price** |
| `--retail 19.99` | a price you are considering: report what it leaves instead |
| `--json` | everything above as JSON, for a spreadsheet or another script |

### The browser version

Open [`index.html`](index.html) — double-click it, no server, no build. Same arithmetic, with the six orders as one-click presets, a per-unit breakdown, the channel fees, and the margin ladder. It talks to no server and stores nothing.

## What is charged, and where each rate comes from

The rates live in one place — [`rates/2027.json`](rates/2027.json) — with the notice behind each. Both the CLI and the page read the same numbers, and a test fails if they drift.

| Layer | Rate used here | Source |
|---|---|---|
| MPF (formal entry) | 0.3464% of entered value, floor **$34.58**, cap **$670.86** (FY2027, from 1 Oct 2026) | CBP Dec. 26-14, [91 FR 48398](https://www.federalregister.gov/documents/2026/07/31/2026-15530/customs-user-fees-to-be-adjusted-for-inflation-in-fiscal-year-2027) |
| Informal entry MPF | flat $2.77 electronic, $8.30 manual, $12.45 if CBP prepares it; shipment limited to $2,500 | same notice, Table 2; 19 CFR 143.21(a) |
| HMF | 0.125% of entered value, vessel cargo only | [19 CFR 24.24](https://www.ecfr.gov/current/title-19/chapter-I/part-24/subpart-A/section-24.24) |
| MFN duty | the general rate of your HTS line — you type it | [USITC HTS](https://hts.usitc.gov/) |
| China Section 301 | 25% Lists 1–3, 7.5% List 4A, 25/50/100% four-year-review lines; **List 4B suspended** | [USTR Section 301 actions](https://ustr.gov/issue-areas/enforcement/section-301-investigations/tariff-actions) |
| Section 301 forced-labour layer (from 2026-07-24) | 12.5% on top of MFN for China, Vietnam, Thailand and others; 10% for Malaysia, India, Mexico, Canada and others; the EU and Taiwan are lifted to 10% in total, Japan, Korea and Switzerland to 12.5% in total; **Section 232 goods are exempt** | [91 FR 47318](https://www.federalregister.gov/documents/2026/07/28/2026-15181/notice-of-actions-in-section-301-investigations-of-acts-policies-and-practices-of-various-economies) |
| Section 232 | 15%, 25% or 50% — you type the rate in force for your line | [USITC HTS](https://hts.usitc.gov/) Chapter 99, Proclamation 10947 |
| AD/CVD | the cash-deposit rate of the order and exporter — you type it | [CBP AD/CVD](https://www.cbp.gov/trade/priority-issues/adcvd) |

Two things worth knowing about the arithmetic:

- **Freight never moves the duty.** US customs value is the FOB goods value; freight and insurance are in the landed cost but not in the duty base. A freight quote that doubles your freight number should leave the duty line untouched — that is a good way to check a calculator.
- **MPF has a floor and a cap.** Below about $9,982 of entered value the $34.58 floor applies, which on a small parcel is a real per-unit cost; above about $193,666 the cap does the same in reverse.

## Verified numbers

The six orders above are not hand-worked examples. They are the output of [DutyStack](https://dutystack.pages.dev/)'s own landed-cost engine for the same inputs, and `tests/test_landedcost.py` asserts this file still reaches the same cent:

| Order | Landed a unit | Required list price | Profit a unit | Realised margin |
|---|---:|---:|---:|---:|
| Wireless charger, CN List 3 | $8.03 | $21.31 | $5.91 | 26.87% |
| Kitchen item, CN List 3 | $17.12 | $38.70 | $9.92 | 25.44% |
| Cotton T-shirt, CN List 4A | $11.09 | $26.73 | $6.90 | 25.57% |
| Plush toy, CN List 4B | $9.90 | $25.83 | $6.59 | 25.37% |
| T-shirt from Vietnam | $10.97 | $26.53 | $7.02 | 26.02% |
| Charger from Mexico | $7.54 | $20.49 | $5.55 | 26.44% |

```bash
python3 tests/test_landedcost.py     # 39 tests: rules, price solver, page JS, CLI
```

The page's JavaScript is run through QuickJS in that suite and checked against the same figures, so `index.html` cannot quietly disagree with the CLI.

## What this free tool does not model

It prices **one SKU per run**. A purchase order with several SKUs, each with its own HTS line, weight and share of the freight, changes how the entry-level fees (MPF, HMF, broker) are split, and that is not here. Also outside this file:

- AD/CVD cash deposits across a review cycle, and the interest on a retroactive assessment
- USMCA claims end to end (regional value content, certification, the effect on MPF)
- Section 321 / de minimis, which has been suspended since 29 August 2025
- a tariff-shock scenario, and a report you can send a partner

Those are in [DutyStack's 13 free online calculators](https://dutystack.pages.dev/) — each one no account and no card:

| Free online calculator | What it adds to this file |
|---|---|
| [Amazon FBA landed cost](https://dutystack.pages.dev/amazon-fba-landed-cost-calculator) | the same order, with the FBA fee ladder and a walk from FOB to list |
| [Amazon FBA tariff & margin](https://dutystack.pages.dev/amazon-fba-tariff-margin-calculator) | six product shapes side by side, and the tariff-shock view |
| [US import duty 2026](https://dutystack.pages.dev/us-import-duty-calculator-2026) | the duty stack by HTS line, before any pricing |
| [MPF & HMF](https://dutystack.pages.dev/mpf-hmf-calculator) | the two CBP user fees alone, with the floor and cap curve |
| [Section 301 — China](https://dutystack.pages.dev/section-301-tariff-calculator) | which list a line sits on, and the four-year-review increases |
| [China 301 by product](https://dutystack.pages.dev/china-301-product-tariff-calculator) | the same question asked from the product side |
| [Section 232](https://dutystack.pages.dev/section-232-tariff-calculator) | steel, aluminium and the derivative list |
| [AD/CVD](https://dutystack.pages.dev/ad-cvd-duty-calculator) | the cash deposit, the review cycle and the carry cost |
| [De minimis / Section 321](https://dutystack.pages.dev/de-minimis-section-321-calculator) | what the suspended $800 exemption used to save |
| [USMCA vs China 301](https://dutystack.pages.dev/usmca-vs-china-301-calculator) | the same good from Canada or Mexico, duty and MPF included |
| [USMCA RVC origin](https://dutystack.pages.dev/usmca-rvc-origin-calculator) | whether the good originates at all |
| [Sourcing by country](https://dutystack.pages.dev/sourcing-country-comparison-calculator) | the landed cost of one product from several origins |
| [E-commerce import duty](https://dutystack.pages.dev/ecommerce-import-duty-calculator) | small-parcel entry, informal vs formal |

The paid app does what one file cannot: **several SKUs on one entry**, each with its own HTS line and share of the freight, the full duty stack, a tariff-shock scenario, and a partner-ready report — **$12/month** at [dutystack.pages.dev](https://dutystack.pages.dev/) or [gumroad.com/l/dutystack-pro](https://gjsdly.gumroad.com/l/dutystack-pro).

This repository is free and MIT-licensed on purpose: take it apart, change the rates to your broker's, ship it inside your own tooling.

## Contributing

Rates move. If a rate here is out of date, the correction is a one-line change in [`rates/2027.json`](rates/2027.json) plus the same numbers in `landedcost.py` — the test suite names whichever one you forgot. A pull request with the notice or schedule that changed the number is the fastest kind to accept.

## Licence and disclaimer

[MIT](LICENSE). A planning estimate, not a customs entry and not legal advice: the rate on your entry summary, and your customs broker's classification of the HTS line, govern what you actually pay. Figures exclude state and local tax, FDA/USDA requirements and the cost of a bond.
