from office_os.agency import watch


PAGE1 = "<html><script>var x=1</script><h1>n8n automation services</h1><p>Bank reconciliation for SMEs</p></html>"
PAGE2 = PAGE1.replace("</html>", "<p>New: WhatsApp voice agent with live calls</p><p>Our team photo gallery</p></html>")


def test_agency_pages_are_watched_for_new_services(office):
    pages = {"n": 0}

    def fetch(url):
        return PAGE1 if pages["n"] == 0 else PAGE2
    first = watch.check(office, fetch)
    assert any(r["status"] == "first copy kept" for r in first)
    pages["n"] = 1
    second = watch.check(office, fetch)
    hit = [r for r in second if r.get("new")][0]
    assert hit["new"] == ["New: WhatsApp voice agent with live calls"]  # the photo line isn't a service
    assert "var x" not in " ".join(watch.readable_lines(PAGE1))


def test_summary_page():
    page = watch.summary(watch.scores([]), [{"agency": "Satva", "status": "no new services"}])
    assert page.startswith("# Office compared with the agencies") and "Satva" in page
