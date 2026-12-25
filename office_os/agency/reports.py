"""Financial reports straight from Office's ledger.

* `trial_balance`  every account's debit or credit balance; the two sides must agree
* `profit_and_loss` income less expenses for a period, with gross and net profit
* `balance_sheet`  assets = liabilities + equity (+ this year's profit) as of a date
* `cash_flow`      money in and out of Bank and Cash for a period, grouped by kind
* `gst_summary`    output GST, input GST and what's payable for a month (GSTR-3B style)
* `to_csv`         any report's rows as a CSV the owner can open in a spreadsheet

All figures are in rupees in the output; the ledger keeps paise.
"""
from __future__ import annotations

import csv
import io
from datetime import date
from typing import Any, Dict, List, Optional

from . import ledger as L


def _kinds(settings) -> Dict[str, str]:
    return L.Ledger(settings).accounts()


def trial_balance(settings, as_of: Optional[date] = None) -> Dict[str, Any]:
    bal = L.balances(L.Ledger(settings).all_vouchers(upto=as_of))
    rows = [{"account": a, "debit": L.rupees(v) if v > 0 else 0.0, "credit": L.rupees(-v) if v < 0 else 0.0}
            for a, v in sorted(bal.items()) if v]
    dr = sum(v for v in bal.values() if v > 0)
    cr = -sum(v for v in bal.values() if v < 0)
    return {"as_of": (as_of or date.today()).isoformat(), "rows": rows, "debit": L.rupees(dr),
            "credit": L.rupees(cr), "balanced": dr == cr}


def _pl_lines(settings, since: Optional[date], upto: Optional[date]) -> Dict[str, Dict[str, int]]:
    kinds = _kinds(settings)
    bal = L.balances(L.Ledger(settings).all_vouchers(upto=upto, since=since))
    income = {a: -v for a, v in bal.items() if kinds.get(a) == L.INCOME and v}
    expense = {a: v for a, v in bal.items() if kinds.get(a) == L.EXPENSE and v}
    return {"income": income, "expense": expense}


def profit_and_loss(settings, since: date, upto: date) -> Dict[str, Any]:
    p = _pl_lines(settings, since, upto)
    direct = {a: v for a, v in p["expense"].items() if a in ("Purchases", "Shipping")}
    sales = p["income"].get("Sales", 0)
    gross = sales - sum(direct.values())
    net = sum(p["income"].values()) - sum(p["expense"].values())
    return {"period": f"{since.isoformat()} to {upto.isoformat()}",
            "income": {a: L.rupees(v) for a, v in sorted(p["income"].items())},
            "expenses": {a: L.rupees(v) for a, v in sorted(p["expense"].items())},
            "total_income": L.rupees(sum(p["income"].values())),
            "total_expenses": L.rupees(sum(p["expense"].values())),
            "gross_profit": L.rupees(gross), "net_profit": L.rupees(net),
            "net_margin": round(net / sales * 100, 1) if sales else None}


def balance_sheet(settings, as_of: date, year_start: Optional[date] = None) -> Dict[str, Any]:
    """Indian financial year by default: profit since 1 April counts as current-year earnings."""
    if year_start is None:
        year_start = date(as_of.year if as_of.month >= 4 else as_of.year - 1, 4, 1)
    kinds = _kinds(settings)
    bal = L.balances(L.Ledger(settings).all_vouchers(upto=as_of))
    side = {k: {a: v for a, v in bal.items() if kinds.get(a) == k and v} for k in (L.ASSET, L.LIABILITY, L.EQUITY)}
    pl = _pl_lines(settings, None, as_of)
    earnings = sum(pl["income"].values()) - sum(pl["expense"].values())
    assets = sum(side[L.ASSET].values())
    liabilities = -sum(side[L.LIABILITY].values())
    equity = -sum(side[L.EQUITY].values()) + earnings
    return {"as_of": as_of.isoformat(), "year_start": year_start.isoformat(),
            "assets": {a: L.rupees(v) for a, v in sorted(side[L.ASSET].items())},
            "liabilities": {a: L.rupees(-v) for a, v in sorted(side[L.LIABILITY].items())},
            "equity": dict({a: L.rupees(-v) for a, v in sorted(side[L.EQUITY].items())},
                           **{"Profit to date": L.rupees(earnings)}),
            "total_assets": L.rupees(assets), "total_liabilities_and_equity": L.rupees(liabilities + equity),
            "balanced": assets == liabilities + equity}


CASH = ("Bank", "Cash")


def cash_flow(settings, since: date, upto: date) -> Dict[str, Any]:
    groups: Dict[str, int] = {}
    opening = sum(v for a, v in L.balances(L.Ledger(settings).all_vouchers(upto=since.fromordinal(since.toordinal() - 1))).items()
                  if a in CASH)
    moved = 0
    for v in L.Ledger(settings).all_vouchers(upto=upto, since=since):
        cash = sum(l.amount for l in v.legs if l.account in CASH)
        if not cash:
            continue
        moved += cash
        groups[v.kind] = groups.get(v.kind, 0) + cash
    return {"period": f"{since.isoformat()} to {upto.isoformat()}", "opening": L.rupees(opening),
            "by_kind": {k: L.rupees(x) for k, x in sorted(groups.items())},
            "net_change": L.rupees(moved), "closing": L.rupees(opening + moved)}


def gst_summary(settings, month: str) -> Dict[str, Any]:
    y, m = (int(x) for x in month.split("-"))
    since = date(y, m, 1)
    upto = date(y + (m == 12), m % 12 + 1, 1).fromordinal(date(y + (m == 12), m % 12 + 1, 1).toordinal() - 1)
    bal = L.balances(L.Ledger(settings).all_vouchers(upto=upto, since=since))
    out_tax = -bal.get("GST output", 0)
    in_tax = bal.get("GST input", 0) + bal.get("GST input on bank charges", 0)
    return {"month": month, "output_gst": L.rupees(out_tax), "input_gst": L.rupees(in_tax),
            "payable": L.rupees(max(out_tax - in_tax, 0)), "credit_carried": L.rupees(max(in_tax - out_tax, 0)),
            "note": "Figures from Office's ledger, for checking before you file. Filing GSTR-3B is yours to do."}


def to_csv(rows: List[Dict[str, Any]]) -> str:
    if not rows:
        return ""
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def as_rows(mapping: Dict[str, float], label: str = "account") -> List[Dict[str, Any]]:
    return [{label: k, "amount": v} for k, v in mapping.items()]
