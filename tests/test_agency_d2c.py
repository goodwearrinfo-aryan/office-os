import pytest

from office_os.agency import checks, d2c
from office_os.agency.brain import ScriptedBrain

NOW = 1_798_000_000.0
H = 3600


def iso(ts):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


ORDER = {"id": 501, "name": "#1501", "total_price": "1299.00", "payment_gateway_names": ["Cash on Delivery (COD)"],
         "created_at": iso(NOW), "shipping_address": {"first_name": "Pooja", "phone": "9876543210",
                                                      "address1": "Flat 12, Shanti Apartments", "zip": "250001"}}


def test_cod_confirmation_and_no_asks_to_cancel(office):
    c = d2c.ask_cod_confirm(office, ORDER, "Good Wearr")
    assert c["args"]["to"] == "+919876543210" and "Reply 1 to confirm" in c["args"]["text"]
    assert d2c.ask_cod_confirm(office, dict(ORDER, payment_gateway_names=["razorpay"]), "GW") is None
    assert d2c.cod_answer(office, ORDER, "Haan ji")["answer"] == "confirmed"
    no = d2c.cod_answer(office, ORDER, "2")
    assert no["answer"] == "declined" and checks.get(office, no["check"])["action"] == "cancel_order"
    assert d2c.cod_answer(office, ORDER, "who is this?")["answer"] == "unclear"


def test_abandoned_cart_needs_consent_and_skips_buyers(office):
    base = {"line_items": [{"title": "Black sports bra"}], "abandoned_checkout_url": "https://shop.example/c/1",
            "customer": {"first_name": "Asha", "accepts_marketing": True}}
    carts = [dict(base, id=1, phone="9800000001", updated_at=iso(NOW - 2 * H)),
             dict(base, id=2, phone="9800000002", updated_at=iso(NOW - 2 * H), customer={"first_name": "No"}),
             dict(base, id=3, phone="9800000003", updated_at=iso(NOW - 2 * H)),
             dict(base, id=4, phone="9800000004", updated_at=iso(NOW - 30 * H)),
             dict(base, id=5, phone="9800000005", updated_at=iso(NOW - 2 * H), completed_at=iso(NOW))]
    orders = [{"phone": "9800000003"}]
    asked = d2c.due_carts(office, carts, orders, "Good Wearr", now=NOW)
    assert [c["args"]["cart"] for c in asked] == [1, 4]
    assert asked[0]["ref"].endswith(":0") and asked[1]["ref"].endswith(":1")
    assert "Black sports bra" in asked[0]["args"]["text"]


MASTER = "sku,title,price,stock\nGW-BRA-BLK-M,Black bra M,349,40\nGW-BRA-BLK-L,Black bra L,349,0\nGW-SHO-1,Shorts,499,10\n"
MYNTRA = "Seller SKU,Product Name,Selling Price,Inventory\ngw-bra-blk-m,Black bra M,399,40\nGW-BRA-BLK-L,Black bra L,349,6\nOLD-1,Old tee,199,3\n"


def test_listing_sync_finds_mismatches(office):
    diff = d2c.compare_listings(d2c.read_rows(MASTER), d2c.read_rows(MYNTRA), "myntra")
    assert [p["sku"] for p in diff["price"]] == ["GW-BRA-BLK-M"]
    assert diff["stock"] == [{"sku": "GW-BRA-BLK-L", "ours": 0, "theirs": 6, "oversell_risk": True}]
    assert [m["sku"] for m in diff["missing"]] == ["GW-SHO-1"] and [e["sku"] for e in diff["extra"]] == ["OLD-1"]
    asked = d2c.ask_listing_fixes(office, diff)
    assert len(asked) == 2 and "oversell" in asked[0]["summary"]


def test_low_stock_days_of_cover():
    inv = d2c.read_rows("sku,title,stock\nA,Bra,20\nB,Shorts,500\nC,Cap,5\n")
    sales = [{"sku": "A", "qty": "60"}, {"sku": "B", "qty": "30"}]
    [a] = d2c.stock_cover(inv, sales, days=30)
    assert a["sku"] == "A" and a["days_left"] == 10.0 and a["urgent"] and a["reorder"] == 90  # 2 a day for 55 days, less the 20 on hand


def test_competitor_undercut_flagged():
    ours = d2c.read_rows("sku,price\nA,500\nB,300\n")
    seen = [{"sku": "A", "competitor": "X", "price": "449"}, {"sku": "B", "competitor": "Y", "price": "295"}]
    [w] = d2c.price_watch(ours, seen)
    assert w["sku"] == "A" and w["cheaper_by_percent"] == 10.2


def test_product_copy_checked_and_retried():
    bad = {"title": "Best in India miracle bra", "bullets": ["Soft"], "description": "x"}
    good = {"title": "Black high-support sports bra", "bullets": ["Moisture-wicking fabric"], "description": "For runs."}
    brain = ScriptedBrain([bad, good])
    out = d2c.write_copy(brain, {"sku": "A", "fabric": "nylon spandex"}, "myntra")
    assert out["ok"] and out["title"] == good["title"] and len(brain.calls) == 2 and brain.calls[0]["tier"] == "hard"
    assert any("best in india" in p and "miracle" in p for p in d2c.copy_problems(bad, "myntra"))
    with pytest.raises(d2c.D2CError):
        d2c.write_copy(brain, {}, "amazon")


def test_cheapest_courier_with_volumetric_weight(office):
    card = [{"courier": "Fast", "base": 6000, "per_half_kg": 3000, "cod_fee": 3500, "cod_percent": 2, "pincodes": "*", "days": 3},
            {"courier": "Cheap", "base": 4000, "per_half_kg": 2500, "cod": False, "pincodes": "*", "days": 5},
            {"courier": "Local", "base": 3000, "per_half_kg": 2000, "cod_fee": 2500, "pincodes": {"250001"}, "days": 2}]
    pick = d2c.pick_courier(card, "250001", 0.4, (30, 25, 8), cod=True, order_value=129900)
    assert pick["billed_kg"] == 1.2 and pick["best"]["courier"] == "Local"
    assert pick["best"]["cost"] == 3000 + 2000 * 2 + 2500  # 3 half-kgs plus the flat COD fee
    far = d2c.pick_courier(card, "560001", 0.4, (10, 10, 5), cod=False, order_value=0)
    assert far["best"]["courier"] == "Cheap"
    with pytest.raises(d2c.D2CError):
        d2c.pick_courier(card, "12345", 1, (1, 1, 1), False, 0)
    c = d2c.ask_booking(office, ORDER, pick)
    assert c["action"] == "book_shipment" and c["status"] == "pending"


def test_rto_risk_levels():
    low = d2c.rto_risk(dict(ORDER, payment_gateway_names=["razorpay"]), {"orders": 4})
    high = d2c.rto_risk(dict(ORDER, shipping_address={"phone": "123", "address1": "near temple", "zip": "250001"}),
                        {"orders": 1, "rto": 1}, risky_pincodes=["250001"])
    assert low["level"] == "low" and high["level"] == "high" and "no valid phone" in high["why"]


def test_reorder_reminders_and_bought_together(office):
    orders = [{"phone": "9800000001", "created_at": iso(NOW - 30 * 86400), "line_items": [{"sku": "WHEY"}, {"sku": "SHAKER"}]},
              {"phone": "9800000002", "created_at": iso(NOW - 10 * 86400), "line_items": [{"sku": "WHEY"}, {"sku": "SHAKER"}]},
              {"phone": "9800000003", "created_at": iso(NOW - 31 * 86400), "line_items": [{"sku": "WHEY"}]}]
    due = d2c.reorder_due(orders, {"WHEY": 30}, now=NOW)
    assert [d["customer"] for d in due] == ["+919800000001", "+919800000003"]
    asked = d2c.ask_reorder_reminders(office, due, {"WHEY": "Whey 1 kg"}, "GW", opted_in=["+919800000001"])
    assert len(asked) == 1 and "Whey 1 kg" in asked[0]["args"]["text"]
    assert d2c.bought_together(orders) == {"SHAKER": [("WHEY", 2)], "WHEY": [("SHAKER", 2)]}


def test_dashboard_shows_sales_and_store(office, tmp_path):
    from office_os.agency import sales, space
    sales.capture(office, "website", {"name": "Meena", "email": "m@r.in", "message": "bulk price"}, now=NOW)
    assert space.lead_rows(office)[0][1] == "Meena" and space.sales_text(office)["leads"] == 1
    (tmp_path / "m.csv").write_text(MASTER)
    (tmp_path / "y.csv").write_text(MYNTRA)
    out = space.listings_files(office, str(tmp_path / "m.csv"), str(tmp_path / "y.csv"), "myntra", ask=True)
    assert out["problems"] == 4 and len(out["checks"]) == 2
