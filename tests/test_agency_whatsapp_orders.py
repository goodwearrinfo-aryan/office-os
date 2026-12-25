from datetime import date

import pytest

from office_os.agency import checks, orders
from office_os.agency import ledger as L
from office_os.agency.accounting import AccountingError
from tests.test_agency_whatsapp import CUSTOMER, agent, answer, payload

CATALOG = ("sku,name,price,gst,hsn,stock,aliases\n"
           "LG-BLK-M,Black leggings M,799,5,61046300,10,black tights M|leggings black medium\n"
           "BRA-NAV-S,Navy sports bra S,649,5,61124100,,\n"
           "BRA-NAV-M,Navy sports bra M,649,5,61124100,0,\n")


def test_whatsapp_order_priced_from_catalog_then_booked(office):
    cat = orders.Catalog.from_csv(CATALOG)
    plan = dict(answer(reply="Sure, that's ₹1 only!", intent="order"),
                order=[{"item": "black tights M", "qty": 2}, {"item": "Navy sports bra S", "qty": "1"}])
    a, sender = agent(office, [plan], catalog=cat)
    out = a.handle(payload("2 black tights M and a navy bra S please"))[0]
    assert out["action"] == "order" and out["total"] == 235935  # 2×799 + 649 = 2247, +5% GST
    o, c = checks.get(office, out["order_check"]), checks.get(office, out["check"])
    assert o["action"] == "order.book" and "2 × Black leggings M" in o["summary"] and "₹2,359.35" in o["summary"]
    assert "₹1 only" not in c["args"]["text"] and "Total ₹2,359.35" in c["args"]["text"]  # the model's price is ignored
    # the confirmation can't go before the order is booked
    checks.decide(office, c["id"], True, "yes", "aryan")
    assert a.carry_out(c["id"])["status"] == "failed" and sender.sent == []
    # book the order: an invoice in the books, stock down
    checks.decide(office, o["id"], True, "yes book it", "aryan")
    done = a.carry_out(o["id"])
    assert done["status"] == "done" and done["result"]["invoice"].startswith("WA/")
    inv = L.Ledger(office).documents("invoice")
    assert len(inv) == 1 and inv[0].total == 235935 and inv[0].lines[0]["hsn"] == "61046300"
    assert cat.items["LG-BLK-M"].stock == 8
    # the early confirmation comes back as a new check, still waiting for a yes
    again = checks.get(office, done["confirmation_check"])
    assert again["status"] == "pending" and "Total ₹2,359.35" in again["args"]["text"]
    checks.decide(office, again["id"], True, "yes", "aryan")
    a.carry_out(again["id"])
    assert sender.sent and sender.sent[0][0] == CUSTOMER


def test_orders_a_person_should_check(office):
    cat = orders.Catalog.from_csv(CATALOG)
    for wanted, why in (([{"item": "red saree", "qty": 1}], "no single catalogue item"),
                        ([{"item": "Navy sports bra M", "qty": 1}], "0 in stock"),
                        ([{"item": "navy sports bra", "qty": 1}], "no single catalogue item"),  # S or M?
                        ([{"item": "Black leggings M", "qty": 0}], "needs a person")):
        p = orders.price(cat, wanted)
        assert any(why in x for x in p["problems"]), (wanted, p["problems"])
    a, sender = agent(office, [dict(answer(intent="order"), order=[{"item": "red saree", "qty": 1}])], catalog=cat)
    out = a.handle(payload("1 red saree", msg_id="wamid.9"))[0]
    assert out["action"] == "handoff" and checks.get(office, out["check"])["action"] == "whatsapp.handoff"


def test_booking_rechecks_stock_and_numbers_invoices(office):
    cat = orders.Catalog.from_csv(CATALOG)
    order = orders.price(cat, [{"item": "LG-BLK-M", "qty": 10}])
    cat.items["LG-BLK-M"].stock = 3  # sold elsewhere meanwhile
    with pytest.raises(AccountingError):
        orders.book(office, {"to": CUSTOMER, "name": "Priya", "order": order}, cat)
    small = orders.price(cat, [{"item": "LG-BLK-M", "qty": 1}])
    a = orders.book(office, {"to": CUSTOMER, "name": "Priya", "order": small}, cat, today=date(2026, 12, 25))
    b = orders.book(office, {"to": CUSTOMER, "name": "Priya", "order": small}, cat, today=date(2026, 12, 25))
    assert a["invoice"] != b["invoice"] and cat.items["LG-BLK-M"].stock == 1
    with pytest.raises(AccountingError):
        orders.Catalog.from_csv("name,price\nx,1\n")


def test_catalogue_kept_on_the_dashboard_and_stock_saved(office):
    found = orders.save_catalog(office, CATALOG + "BAD-1,Odd item,100,7,12,,\n")
    assert found["items"] == 4 and found["out_of_stock"] == ["Navy sports bra M"]
    assert any("isn't a GST rate" in p for p in found["problems"]) and any("HSN 12" in p for p in found["problems"])
    cat = orders.load_catalog(office, env={})
    assert cat is not None and cat.items["LG-BLK-M"].stock == 10
    order = orders.price(cat, [{"item": "LG-BLK-M", "qty": 4}])
    orders.book(office, {"to": CUSTOMER, "name": "Priya", "order": order}, cat)
    assert orders.load_catalog(office, env={}).items["LG-BLK-M"].stock == 6  # stock change kept on disk
    assert orders.read_order_text("2 black tights M, navy sports bra S x 3 and 1 pcs LG-BLK-M") == [
        {"item": "black tights M", "qty": 2}, {"item": "navy sports bra S", "qty": 3}, {"item": "LG-BLK-M", "qty": 1}]
    preview = orders.try_order(office, "2 black tights M, 1 red saree")
    assert preview["total"] == "₹1,677.90" and any("red saree" in p for p in preview["needs_a_person"])


def test_no_catalogue_means_orders_go_to_a_person(office):
    assert orders.load_catalog(office, env={}) is None
    assert orders.try_order(office, "1 x")["error"].startswith("upload")
