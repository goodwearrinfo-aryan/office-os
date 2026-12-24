"""CRM sync for the WhatsApp agent and pipelines: contacts and notes.

Three back ends, same two calls (`upsert_contact`, `add_note`):

  JsonlCRM     a local file, for trying it out or for a spreadsheet import
  WebhookCRM   POSTs JSON to any URL: an n8n or Zapier webhook, or a CRM's
               own inbound hook. Optional shared secret sent as a header
  HubSpotCRM   HubSpot's CRM v3 API with a private-app token: finds the
               contact by phone, creates it if missing, adds notes to it

Writing to a CRM changes a record, so the agent asks first unless the owner
has written a policy that lets CRM notes go in on their own.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, Optional

Transport = Callable[[str, str, Dict[str, str], Optional[Dict[str, Any]]], Dict[str, Any]]


class CRMError(RuntimeError):
    pass


def _http(method: str, url: str, headers: Dict[str, str], body: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode()
    except urllib.error.HTTPError as exc:
        raise CRMError(f"CRM answered {exc.code}")
    except (urllib.error.URLError, OSError) as exc:
        raise CRMError(f"couldn't reach the CRM: {exc}")
    try:
        return json.loads(raw) if raw else {}
    except ValueError:
        return {"raw": raw[:200]}


class JsonlCRM:
    def __init__(self, path: Path):
        self.path = Path(path)

    def _write(self, row: Dict[str, Any]) -> Dict[str, Any]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a") as fh:
            fh.write(json.dumps(dict(row, ts=time.time())) + "\n")
        return row

    def upsert_contact(self, phone: str, name: str = "", fields: Optional[Dict[str, Any]] = None):
        return self._write({"kind": "contact", "phone": phone, "name": name, "fields": fields or {}})

    def add_note(self, phone: str, text: str):
        return self._write({"kind": "note", "phone": phone, "text": text})


class WebhookCRM:
    def __init__(self, url: str, secret: str = "", transport: Optional[Transport] = None):
        if not url.startswith("https://"):
            raise ValueError("the CRM webhook must be an https:// address")
        self.url, self.secret, self.transport = url, secret, transport or _http

    def _post(self, body: Dict[str, Any]) -> Dict[str, Any]:
        headers = {"Content-Type": "application/json"}
        if self.secret:
            headers["X-Office-Secret"] = self.secret
        return self.transport("POST", self.url, headers, body)

    def upsert_contact(self, phone, name="", fields=None):
        return self._post({"event": "contact", "phone": phone, "name": name, "fields": fields or {}})

    def add_note(self, phone, text):
        return self._post({"event": "note", "phone": phone, "text": text})


class HubSpotCRM:
    BASE = "https://api.hubapi.com"

    def __init__(self, token: str, transport: Optional[Transport] = None):
        if not token:
            raise ValueError("set HUBSPOT_TOKEN (a private-app token)")
        self.headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        self.transport = transport or _http

    def _find(self, phone: str) -> Optional[str]:
        body = {"filterGroups": [{"filters": [{"propertyName": "phone", "operator": "EQ", "value": phone}]}],
                "limit": 1}
        out = self.transport("POST", f"{self.BASE}/crm/v3/objects/contacts/search", self.headers, body)
        results = out.get("results") or []
        return str(results[0]["id"]) if results else None

    def upsert_contact(self, phone, name="", fields=None):
        cid = self._find(phone)
        props = dict(fields or {}, phone=phone)
        if name:
            first, _, last = name.partition(" ")
            props.update(firstname=first, **({"lastname": last} if last else {}))
        if cid:
            self.transport("PATCH", f"{self.BASE}/crm/v3/objects/contacts/{cid}", self.headers,
                           {"properties": props})
            return {"id": cid, "created": False}
        out = self.transport("POST", f"{self.BASE}/crm/v3/objects/contacts", self.headers, {"properties": props})
        return {"id": str(out.get("id")), "created": True}

    def add_note(self, phone, text):
        cid = self._find(phone) or self.upsert_contact(phone)["id"]
        body = {"properties": {"hs_note_body": text, "hs_timestamp": int(time.time() * 1000)},
                "associations": [{"to": {"id": cid}, "types": [
                    {"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": 202}]}]}
        out = self.transport("POST", f"{self.BASE}/crm/v3/objects/notes", self.headers, body)
        return {"id": str(out.get("id")), "contact": cid}
