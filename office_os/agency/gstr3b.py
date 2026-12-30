"""GSTR-3B worksheet: the month's tax to pay, from the GSTR-1 draft and the GSTR-2B match.

GSTR-3B is the monthly return where tax is actually paid. Its main figures come from
two things Office already prepares: the sales in GSTR-1 (gstr1.py) and the purchase
credit that GSTR-2B supports (gstr2b.py). This puts them in 3B's tables and works out
what's left to pay in cash after credit, using credit in the order the law sets:

  3.1(a)  outward taxable supplies (from GSTR-1)
  3.1(d)  inward supplies under reverse charge (from 2B), paid in cash
  3.2     inter-state supplies to unregistered buyers, by state
  4(A)    credit: reverse charge (3) and all other credit backed by 2B (5)
  4(B)    credit not taken: blocked on the portal, and any 2B shortfall
  6.1     payment: credit used head by head, then cash

Credit is used IGST first (against IGST, then CGST, then SGST), then CGST (against CGST,
then IGST) and SGST (against SGST, then IGST); CGST credit never pays SGST or the other
way round. Only credit that 2B supports is counted; credit at risk is listed, not taken.

It's a worksheet for the owner or their CA to check and copy onto the portal. Office
doesn't file returns, pay tax or sign in to the GST portal. Amounts are in paise inside
and rupees in what it returns.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Tuple

HEADS = ("igst", "cgst", "sgst", "cess")


def _r(paise: int) -> float:
    return round(paise / 100, 2)


def _zero() -> Dict[str, int]:
    return {h: 0 for h in HEADS}


def outward(sales: Iterable[Dict[str, Any]], month: str) -> Dict[str, Any]:
    """3.1(a) and 3.2 from the sales GSTR-1 was built from (gstr1.read_register or gstr1.from_ledger)."""
    live = [s for s in sales if not s.get("cancelled") and s["date"].strftime("%Y-%m") == month]
    t = dict(_zero(), taxable=0)
    unreg: Dict[str, Dict[str, int]] = {}
    for s in live:
        t["taxable"] += s["taxable"]
        for h in HEADS:
            t[h] += s.get(h, 0)
        if not s.get("gstin") and s.get("igst"):
            u = unreg.setdefault(s["pos"], {"taxable": 0, "igst": 0})
            u["taxable"] += s["taxable"]
            u["igst"] += s["igst"]
    return {"3.1a": t, "3.2": unreg}


def credit(portal: List[Dict[str, Any]], match: Dict[str, Any]) -> Dict[str, Any]:
    """Table 4 from the 2B lines (gstr2b.read_2b) and the match result (gstr2b.match).
    Credit for each bill is the lower of the bill and the portal, split by head as the portal shows it."""
    by_key = {(p["gstin"], p["number"]): p for p in portal}
    other = _zero()
    for group in ("matched", "amount_mismatch", "probable"):
        for row in match.get(group, []):
            p = by_key.get((row["gstin"], row.get("portal_number", row["number"])))
            if p is None or not p["tax"]:
                continue
            share = row["claimable"] / p["tax"] if p["tax"] else 0
            for h in HEADS:
                other[h] += round(p.get(h, 0) * share)
    for p in portal:  # supplier credit and debit notes reported in 2B lower or raise the credit
        if p.get("kind") in ("credit note", "debit note") and p["itc"] and not p["reverse_charge"]:
            for h in HEADS:
                other[h] += p.get(h, 0)
    rcm = _zero()
    blocked = _zero()
    for p in portal:
        if p["reverse_charge"] and p["itc"]:
            for h in HEADS:
                rcm[h] += p.get(h, 0)
        elif not p["itc"]:
            for h in HEADS:
                blocked[h] += p.get(h, 0)
    at_risk = match.get("summary", {}).get("credit_at_risk", 0)
    return {"4A3_reverse_charge": rcm, "4A5_all_other": other, "4D_blocked": blocked,
            "not_taken_at_risk": at_risk}


def set_off(liability: Dict[str, int], itc: Dict[str, int]) -> Tuple[Dict[str, Dict[str, int]], Dict[str, int]]:
    """Use credit against tax in the order the law sets. Returns (credit used, as
    {credit head: {tax head: paise}}) and the cash still to pay per tax head."""
    due = {h: max(liability.get(h, 0), 0) for h in HEADS}
    left = {h: max(itc.get(h, 0), 0) for h in HEADS}
    used = {h: {k: 0 for k in HEADS} for h in HEADS}
    order = (("igst", ("igst", "cgst", "sgst")), ("cgst", ("cgst", "igst")), ("sgst", ("sgst", "igst")),
             ("cess", ("cess",)))
    for credit_head, against in order:
        for tax_head in against:
            take = min(left[credit_head], due[tax_head])
            left[credit_head] -= take
            due[tax_head] -= take
            used[credit_head][tax_head] += take
    return used, due


def worksheet(sales: Iterable[Dict[str, Any]], month: str, portal: Optional[List[Dict[str, Any]]] = None,
              match: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The month's 3B worksheet in rupees. Without 2B, no credit is counted (and it says so)."""
    out = outward(sales, month)
    notes = []
    if portal is not None and match is not None:
        itc = credit(portal, match)
    else:
        itc = {"4A3_reverse_charge": _zero(), "4A5_all_other": _zero(), "4D_blocked": _zero(),
               "not_taken_at_risk": 0}
        notes.append("No GSTR-2B given, so no purchase credit is counted.")
    rcm = itc["4A3_reverse_charge"]
    total_itc = {h: itc["4A3_reverse_charge"][h] + itc["4A5_all_other"][h] for h in HEADS}
    liability = {h: out["3.1a"][h] for h in HEADS}  # forward-charge tax can be paid from credit
    used, cash = set_off(liability, total_itc)
    cash = {h: cash[h] + rcm[h] for h in HEADS}  # reverse-charge tax is always paid in cash
    carried = {h: total_itc[h] - sum(used[h].values()) for h in HEADS}
    if itc["not_taken_at_risk"]:
        notes.append(f"₹{itc['not_taken_at_risk'] / 100:,.2f} of credit isn't counted because 2B doesn't "
                     "support it yet; see the GSTR-2B match.")
    if any(carried.values()):
        notes.append("Some credit is left over and carries to next month's credit ledger.")
    rupee = lambda d: {k: _r(v) for k, v in d.items()}  # noqa: E731
    return {"month": month,
            "3.1a_outward_taxable": rupee(out["3.1a"]),
            "3.1d_inward_reverse_charge": rupee(rcm),
            "3.2_interstate_to_unregistered": {pos: rupee(v) for pos, v in sorted(out["3.2"].items())},
            "4A3_itc_reverse_charge": rupee(rcm),
            "4A5_itc_all_other": rupee(itc["4A5_all_other"]),
            "4D_itc_blocked": rupee(itc["4D_blocked"]),
            "6.1_credit_used": {h: rupee(v) for h, v in used.items()},
            "6.1_cash_to_pay": rupee(cash),
            "cash_total": _r(sum(cash.values())),
            "credit_carried_forward": rupee(carried),
            "notes": notes,
            "note": "A worksheet for you or your CA to check and copy onto the GST portal. Office doesn't "
                    "file returns, pay tax or sign in to the portal."}
