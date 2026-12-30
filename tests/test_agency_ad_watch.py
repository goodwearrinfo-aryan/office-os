from office_os.agency.ad_watch import _to_int, read, _cost_per_purchase, flag


def test_to_int_handles_blank_and_none():
    assert _to_int(None) == 0
    assert _to_int("") == 0
    assert _to_int("   ") == 0


def test_to_int_parses_numbers():
    assert _to_int("1200") == 1200
    assert _to_int("  42  ") == 42


def test_read_parses_csv_text():
    text = "ad_id,spend,purchases\nA1,1500,3\nA2,800,0\n"
    ads = read(text)
    assert ads == [
        {"ad_id": "A1", "spend": 1500, "purchases": 3},
        {"ad_id": "A2", "spend": 800, "purchases": 0},
    ]


def test_read_tolerates_blank_cells():
    text = "ad_id,spend,purchases\nA1,,\n"
    ads = read(text)
    assert ads == [{"ad_id": "A1", "spend": 0, "purchases": 0}]


def test_cost_per_purchase_none_without_purchases():
    assert _cost_per_purchase({"spend": 1000, "purchases": 0}) is None


def test_cost_per_purchase_divides_spend():
    assert _cost_per_purchase({"spend": 900, "purchases": 3}) == 300


def test_flag_flags_no_purchases_over_min_spend():
    ads = [{"ad_id": "A1", "spend": 1000, "purchases": 0}]
    assert flag(ads, 500, 500) == ads


def test_flag_flags_high_cost_per_purchase():
    ads = [{"ad_id": "A1", "spend": 1000, "purchases": 2}]
    assert flag(ads, 500, 400) == ads


def test_flag_keeps_good_ads_out():
    ads = [
        {"ad_id": "A1", "spend": 1000, "purchases": 5},
        {"ad_id": "A2", "spend": 400, "purchases": 0},
    ]
    assert flag(ads, 500, 500) == []


def test_flag_sorts_worst_first():
    ads = [
        {"ad_id": "A1", "spend": 600, "purchases": 0},
        {"ad_id": "A2", "spend": 2000, "purchases": 0},
        {"ad_id": "A3", "spend": 900, "purchases": 1},
    ]
    out = flag(ads, 500, 500)
    assert [a["ad_id"] for a in out] == ["A2", "A3", "A1"]
