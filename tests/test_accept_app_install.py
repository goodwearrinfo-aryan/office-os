"""Acceptance test, written before the module. It is skipped until the module exists; the module must pass it as it is."""
import json

import pytest

app_install = pytest.importorskip("office_os.app_install")


def test_manifest_installs_as_its_own_app():
    m = json.loads(app_install.manifest("Acme office"))
    assert m["name"] == "Acme office" and m["short_name"] == "Office"
    assert m["display"] == "standalone" and m["start_url"] == "./" and m["scope"] == "./" and m["id"] == "./"
    assert {i["sizes"] for i in m["icons"]} == {"192x192", "512x512"}
    assert all(not i["src"].startswith(("/", "http")) for i in m["icons"])
    assert [s["url"] for s in m["shortcuts"]] == ["./#approvals", "./#work"]
    assert len(json.loads(app_install.manifest("x" * 200))["name"]) <= 45


def test_service_worker_keeps_the_shell_and_never_office_data():
    sw = app_install.service_worker(["./", "layout.css", "client.js"], version="abc123")
    assert '"office-shell-abc123"' in sw
    for f in ('"./"', '"layout.css"', '"client.js"'):
        assert f in sw
    assert "/api/" in sw                       # the one rule that sends office data straight to the network
    assert 'request.method !== "GET"' in sw    # writes are never touched
    assert "caches.delete" in sw               # an old version's files go when a new one starts
    assert "http://" not in sw and "https://" not in sw and "importScripts" not in sw


def test_a_file_name_cannot_break_out_of_the_script():
    with pytest.raises(ValueError):
        app_install.service_worker(['x");alert(1)//'], version="abc123")
    with pytest.raises(ValueError):
        app_install.service_worker(["./"], version='a"b')


def test_steps_for_each_device():
    assert "Share" in app_install.steps("iphone") and "Add to Home Screen" in app_install.steps("iphone")
    assert "Install" in app_install.steps("android") and "Install" in app_install.steps("laptop")
    assert app_install.device("Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X)") == "iphone"
    assert app_install.device("Mozilla/5.0 (Linux; Android 15; Pixel 9)") == "android"
    assert app_install.device("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)") == "laptop"
    assert app_install.device("") == "laptop"
