import base64
import json
import zlib
from datetime import date

import pytest

from office_os.agency import checks
from office_os.agency import invoices as I
from office_os.agency import ledger as L
from office_os.agency.brain import BrainError, ScriptedBrain

SUPPLIER = "09AAGCN5678K1ZQ"   # valid check digit, Uttar Pradesh
US = "09ABCDE1234F1ZY"
TODAY = date(2026, 12, 24)

BILL = f"""TAX INVOICE
Supplier: Noida Fabrics Pvt Ltd
GSTIN: {SUPPLIER}
Bill To: Good Wearr
GSTIN: {US}
Invoice No: NF/2026/0417
Due Date: 04-Jan-2027
Invoice Date: 05/12/2026
Description            Qty     Amount
Polyester lycra fabric 200 m   10,000.00
Taxable Value                  10,000.00
CGST @ 2.5%                    250.00
SGST @ 2.5%                    250.00
Grand Total                    Rs. 10,500.00
"""

GOOD = {"number": "NF/2026/0417", "party": "Noida Fabrics Pvt Ltd", "gstin": SUPPLIER, "our_gstin": US,
        "place_of_supply": "09", "issued": "2026-12-05", "due": "2027-01-04", "taxable": 10000,
        "cgst": 250, "sgst": 250, "igst": 0, "rate": 5, "total": 10500,
        "lines": [{"description": "Polyester lycra fabric", "qty": 200, "amount": 10000}],
        "category": "Purchases"}


@pytest.fixture(autouse=True)
def no_key(monkeypatch):
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    monkeypatch.delenv("OFFICE_GSTIN", raising=False)


def _pdf(lines, a85=False):
    """A one-page PDF whose content stream is Flate-compressed (then ASCII85, as reportlab writes it)."""
    ops = ["BT /F1 10 Tf 50 780 Td"]
    for i, line in enumerate(lines):
        if i:
            ops.append("0 -14 Td")
        if isinstance(line, list):  # a TJ array with word-gap kerns
            ops.append("[" + " -250 ".join("(%s)" % w for w in line) + "] TJ")
        else:
            ops.append("(%s) Tj" % line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)"))
    ops.append("ET")
    stream = zlib.compress("\n".join(ops).encode("latin-1"))
    filters = b"/FlateDecode"
    if a85:
        stream, filters = base64.a85encode(stream) + b"~>", b"[ /ASCII85Decode /FlateDecode ]"
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
            b"/Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d /Filter %s >>\nstream\n" % (len(stream), filters) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out = b"%PDF-1.4\n"
    for n, body in enumerate(objs, start=1):
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    return out + b"trailer\n<< /Root 1 0 R >>\n%%EOF\n"


def test_invoice_capture_checks_the_model(office, tmp_path):
    f = tmp_path / "bill.txt"
    f.write_text(BILL)
    wrong_gst = dict(GOOD, cgst=900, sgst=900, total=11800)     # 18% math on a 5% bill
    bad_gstin = dict(GOOD, gstin=SUPPLIER[:-1] + "X")           # a typo in the check digit
    invented = dict(GOOD, number="NF/2026/9999")                # a number not on the page
    for answer, needle in ((wrong_gst, "CGST and SGST should each be about"),
                           (bad_gstin, "check digit"),
                           (invented, "isn't printed on the document")):
        brain = ScriptedBrain([answer])
        out = I.capture_and_ask(office, f, brain=brain, today=TODAY)
        assert out["source"] == "brain"
        assert out["confidence"] == "needs review"
        assert any(needle in p for p in out["problems"]), out["problems"]
        assert out["check"] is None and out["stored"] is None
        assert brain.calls[0]["tier"] == "fast"
    assert checks.listing(office) == []                         # nothing was asked to post
    assert L.Ledger(office).documents() == []

    out = I.capture_and_ask(office, f, brain=ScriptedBrain([GOOD]), today=TODAY)
    assert out["problems"] == [] and out["confidence"] == "checked"
    assert out["check"]["status"] == "pending" and out["check"]["action"] == "ledger.post"
    legs = {l["account"]: l["amount"] for l in out["check"]["args"]["legs"]}
    assert legs == {"Purchases": 1000000, "GST input": 50000, "Accounts payable": -1050000}
    assert L.Ledger(office).all_vouchers() == []                # asked, not posted


def test_invoice_capture_without_model(office, tmp_path):
    raw = I.parse_without_brain(BILL)
    assert raw["number"] == "NF/2026/0417" and raw["gstin"] == SUPPLIER and raw["our_gstin"] == US
    assert raw["issued"] == "2026-12-05" and raw["due"] == "2027-01-04"
    assert raw["party"] == "Noida Fabrics Pvt Ltd"
    assert raw["total"] == "10,500.00" and raw["taxable"] == "10,000.00" and raw["rate"] == 5.0

    pdf = tmp_path / "bill.pdf"
    pdf.write_bytes(_pdf(BILL.strip().splitlines()[:-1] + [["Grand", "Total", "Rs. 10,500.00"]]))
    text = I.extract_text(pdf)
    assert "NF/2026/0417" in text and "Grand Total Rs. 10,500.00" in text and "CGST @ 2.5%" in text
    a85 = tmp_path / "bill85.pdf"
    a85.write_bytes(_pdf(["Invoice No: (A) 42"], a85=True))
    assert I.extract_text(a85) == "Invoice No: (A) 42"

    out = I.capture_and_ask(office, pdf, today=TODAY)           # no key, no brain: rules
    assert out["source"] == "rules"
    assert out["problems"] == [] and out["confidence"] == "checked"
    assert out["document"]["total"] == 1050000 and out["document"]["tax"] == 50000
    assert out["check"]["status"] == "pending"

    # an IGST bill from another state, given as plain text
    mh = "27AAACM1234A1Z8"
    igst = (f"Sold by: Mumbai Trims LLP\nGSTIN {mh}\nBuyer GSTIN {US}\nBill No. MT-88\n"
            "Dated 12 December 2026\nSub Total 2,000.00\nIGST 18% 360.00\nTotal Amount Payable 2,360.00\n")
    out = I.capture(office, igst, today=TODAY)
    assert out["problems"] == [], out["problems"]
    assert out["document"]["number"] == "MT-88" and out["document"]["issued"] == "2026-12-12"

    # the brain failing falls back to the rules
    out = I.capture(office, igst, brain=ScriptedBrain([BrainError("NIM answered 500")]), today=TODAY)
    assert out["source"] == "rules" and out["problems"] == []
    assert any("read by rules" in w for w in out["warnings"])

    # a wrong sum on the page itself is caught by the rules too
    bad = igst.replace("Total Amount Payable 2,360.00", "Total Amount Payable 2,460.00")
    assert any("total" in p for p in I.capture(office, bad, today=TODAY)["problems"])

    # an image with no vision model goes to a person
    png = tmp_path / "bill.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\nfake")
    out = I.capture_and_ask(office, png, today=TODAY)
    assert out["confidence"] == "needs review" and out["check"] is None


def test_invoice_vision_message(office, tmp_path):
    png = tmp_path / "bill.png"
    image = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    png.write_bytes(image)
    sent = []

    def transport(url, headers, body):
        sent.append(body)
        return {"choices": [{"message": {"content": "Here it is:\n" + json.dumps(GOOD)}}],
                "usage": {"total_tokens": 900}}
    vb = I.VisionBrain(office, env={"NVIDIA_API_KEY": "nvapi-test", "OFFICE_NIM_VISION_MODEL": "x/vision"},
                       transport=transport)
    out = I.capture(office, png, vision_brain=vb, today=TODAY)
    body = sent[0]
    assert body["model"] == "x/vision"
    content = body["messages"][0]["content"]
    assert content[0]["type"] == "text" and "JSON" in content[0]["text"]
    assert content[1]["type"] == "image_url"
    url = content[1]["image_url"]["url"]
    assert url.startswith("data:image/png;base64,")
    assert base64.b64decode(url.split(",", 1)[1]) == image
    assert out["source"] == "vision" and out["problems"] == [] and out["confidence"] == "checked"
    assert vb.usage_today()["calls"] == 1                       # same cap and token log as the brain
    assert "nvapi-test" not in vb.log.read_text()
    assert I.VisionBrain(office, env={}).models["vision"] == I.DEFAULT_VISION

    # the vision answer is checked by code too
    bad = ScriptedBrain([dict(GOOD, igst=500)])
    out = I.capture_and_ask(office, png, vision_brain=bad, today=TODAY)
    assert out["check"] is None and out["problems"]
    assert bad.calls[0]["tier"] == "vision"


def test_duplicate_invoice_flagged(office, tmp_path):
    first = I.capture_and_ask(office, BILL, today=TODAY)
    assert first["check"] and first["problems"] == []
    again = I.capture_and_ask(office, BILL, today=TODAY)
    assert again["check"] is None
    assert any(p.startswith("possible duplicate of bill NF/2026/0417") for p in again["problems"])

    # a new number, same supplier and total two days later: still flagged
    near = BILL.replace("NF/2026/0417", "NF/2026/0420").replace("05/12/2026", "07/12/2026")
    out = I.capture_and_ask(office, near, today=TODAY)
    assert any("same total within 3 days" in p for p in out["problems"])
    assert out["check"] is None

    # far enough apart, it's a new bill
    later = BILL.replace("NF/2026/0417", "NF/2026/0431").replace("05/12/2026", "20/12/2026")
    assert I.capture_and_ask(office, later, today=TODAY)["check"]
    assert len(L.Ledger(office).documents("bill")) == 2
    assert len(checks.listing(office)) == 2
