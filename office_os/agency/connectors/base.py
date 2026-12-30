"""What every accounting connector shares: the interface, HTTP, money and dates.

A connector reads documents out of an accounting app or ERP (`fetch_invoices`,
`fetch_bills`, each giving `ledger.Document`s) and writes one double-entry
`ledger.Voucher` into it (`push_voucher`, giving the app's own id).

Writing to someone's books changes a record, so nothing is pushed on its own:
`ask_push` puts the voucher on the Approvals tab as a `connector.push` check,
and `push_approved` carries out an approved one exactly once (claim, push,
finish ok or failed).

Secrets come from environment variables only. They are kept on the connector
object, never put in an error message, a check, a repr or a log line.
Every outside address must be https; Tally's own local server is the one
exception, and only on localhost.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional

from .. import checks
from ..accounting import AccountingError, parse_amount, parse_date
from ..ledger import Document, Voucher

PUSH_ACTION = "connector.push"
MAX_PAGES = 50          # a runaway paging loop stops here
MAX_BODY = 8 * 1024 * 1024
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")

# method, url, headers, body (a dict or list for JSON, or None) -> parsed JSON
Transport = Callable[[str, str, Dict[str, str], Any], Any]
# method, url, headers, body text -> response text (Tally speaks XML)
TextTransport = Callable[[str, str, Dict[str, str], str], str]


class ConnectorError(RuntimeError):
    pass


# --- HTTP -------------------------------------------------------------------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect could carry the token to another host, so none are followed."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _send(method: str, url: str, headers: Dict[str, str], data: Optional[bytes]) -> bytes:
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    where = urllib.parse.urlsplit(url).hostname or "the app"
    try:
        with _OPENER.open(req, timeout=30) as resp:
            return resp.read(MAX_BODY + 1)[:MAX_BODY]
    except urllib.error.HTTPError as exc:
        try:
            detail = exc.read(400).decode("utf-8", "replace")
        except Exception:  # pragma: no cover - a broken error body
            detail = ""
        detail = " ".join(detail.split())[:300]
        raise ConnectorError(f"{where} answered {exc.code}" + (f": {detail}" if detail else ""))
    except (urllib.error.URLError, OSError) as exc:
        raise ConnectorError(f"couldn't reach {where}: {getattr(exc, 'reason', exc)}")


def http_json(method: str, url: str, headers: Dict[str, str], body: Any) -> Any:
    """The real JSON transport. Tests pass a fake with the same signature."""
    data = json.dumps(body).encode() if body is not None else None
    raw = _send(method, url, headers, data).decode("utf-8", "replace")
    if not raw.strip():
        return {}
    try:
        return json.loads(raw)
    except ValueError:
        raise ConnectorError(f"{urllib.parse.urlsplit(url).hostname} sent something that isn't JSON")


def http_text(method: str, url: str, headers: Dict[str, str], body: str) -> str:
    """The real text transport (Tally). Tally can answer in UTF-16."""
    raw = _send(method, url, headers, body.encode("utf-8") if body is not None else None)
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    return raw.decode("utf-8", "replace").lstrip("\ufeff")


def require_url(url: str, var: str, allow_local_http: bool = False) -> str:
    """An https address (or http on this machine, where allowed), without a trailing slash."""
    url = str(url or "").strip()
    parts = urllib.parse.urlsplit(url)
    if not parts.hostname:
        raise ConnectorError(f"{var} must be a full address such as https://erp.example.com")
    if parts.username or parts.password:
        raise ConnectorError(f"{var} must not hold a user name or password; use the key variables")
    if parts.scheme == "https":
        pass
    elif parts.scheme == "http" and allow_local_http and parts.hostname in LOCAL_HOSTS:
        pass
    elif allow_local_http:
        raise ConnectorError(f"{var} must be https:// (plain http is allowed only for localhost)")
    else:
        raise ConnectorError(f"{var} must be an https:// address")
    if parts.query or parts.fragment:
        raise ConnectorError(f"{var} must not carry a query or fragment")
    return url.rstrip("/")


def same_host(url: str, base: str) -> str:
    """A next-page link must stay on the app's own https host."""
    a, b = urllib.parse.urlsplit(url), urllib.parse.urlsplit(base)
    if a.scheme != "https" or a.hostname != b.hostname:
        raise ConnectorError("the app pointed the next page at another address; stopped")
    return url


# --- environment ------------------------------------------------------------

def need(env: Mapping[str, str], label: str, *names: str) -> Dict[str, str]:
    missing = [n for n in names if not str(env.get(n) or "").strip()]
    if missing:
        word = "variable" if len(missing) == 1 else "variables"
        raise ConnectorError(f"{label} needs the environment {word} {', '.join(missing)}")
    return {n: str(env[n]).strip() for n in names}


def account_map(env: Mapping[str, str], var: str) -> Dict[str, Any]:
    raw = str(env.get(var) or "").strip() if var else ""
    if not raw:
        return {}
    try:
        out = json.loads(raw)
    except ValueError:
        raise ConnectorError(f"{var} must be JSON like {{\"Bank\": \"1000\"}}")
    if not isinstance(out, dict):
        raise ConnectorError(f"{var} must be a JSON object of account name -> the app's account")
    return {str(k): v for k, v in out.items()}


# --- money and dates --------------------------------------------------------

def to_paise(value: Any) -> int:
    """An app's amount (number or text, in rupees or the app's currency) -> paise."""
    if value is None or value == "":
        return 0
    if isinstance(value, bool):
        raise ConnectorError(f"can't read the amount {value!r}")
    try:
        return parse_amount(value if isinstance(value, str) else format(value, ".6f")
                            if isinstance(value, float) else str(value))
    except AccountingError as exc:
        raise ConnectorError(str(exc))


def money(paise: int) -> float:
    """Paise -> a JSON number in rupees, two places."""
    return round(paise / 100, 2)


def money_text(paise: int) -> str:
    """Paise -> '1180.50', exact (no float)."""
    sign = "-" if paise < 0 else ""
    p = abs(int(paise))
    return f"{sign}{p // 100}.{p % 100:02d}"


_MS_DATE = re.compile(r"^/Date\((-?\d+)([+-]\d{4})?\)/$")


def to_date(value: Any) -> date:
    """date, 'YYYY-MM-DD', 'YYYY-MM-DDT..', 'YYYYMMDD' (Tally), '/Date(ms)/' (Xero), or any accounting format."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = str(value or "").strip()
    if not s:
        raise ConnectorError("a record has no date")
    m = _MS_DATE.match(s)
    if m:
        return datetime.fromtimestamp(int(m.group(1)) / 1000, tz=timezone.utc).date()
    if re.match(r"^\d{8}$", s):
        try:
            return datetime.strptime(s, "%Y%m%d").date()
        except ValueError:
            pass
    if re.match(r"^\d{4}-\d{2}-\d{2}[T ]", s):
        s = s[:10]
    try:
        return parse_date(s)
    except AccountingError as exc:
        raise ConnectorError(str(exc))


def since_date(since: Any) -> Optional[date]:
    return None if since in (None, "") else to_date(since)


def make_doc(kind: str, *, number: Any, party: Any, issued: Any, due: Any = None, total: Any = 0,
             tax: Any = 0, taxable: Any = None, paid: Any = None, balance: Any = None,
             gstin: Any = "", extra: Optional[Dict[str, Any]] = None) -> Document:
    """Build a Document from an app's raw values (amounts in rupees, any date form)."""
    total_p, tax_p = to_paise(total), to_paise(tax)
    taxable_p = to_paise(taxable) if taxable not in (None, "") else total_p - tax_p
    if not total_p:
        total_p = taxable_p + tax_p
    if paid not in (None, ""):
        paid_p = to_paise(paid)
    elif balance not in (None, ""):
        paid_p = total_p - to_paise(balance)
    else:
        paid_p = 0
    when = to_date(issued)
    return Document(kind, str(number or ""), str(party or ""), when,
                    to_date(due) if due not in (None, "") else when,
                    taxable_p, tax_p, total_p, paid_p, str(gstin or ""), "", [], dict(extra or {}))


def keep_since(docs: Iterable[Document], since: Optional[date]) -> List[Document]:
    return [d for d in docs if since is None or d.issued >= since]


# --- the interface ----------------------------------------------------------

class Connector:
    """One accounting app or ERP. Subclasses fill in the three calls and `from_env`."""

    name = ""
    label = ""
    map_env = ""                # JSON of Office account name -> the app's account
    strict_accounts = False     # True: every leg's account must be mapped

    def __init__(self, transport: Optional[Callable] = None, accounts: Optional[Dict[str, Any]] = None):
        self.transport = transport or http_json
        self.accounts = dict(accounts or {})

    @classmethod
    def from_env(cls, env: Mapping[str, str], transport: Optional[Callable] = None) -> "Connector":
        raise NotImplementedError

    def fetch_invoices(self, since: Any = None) -> List[Document]:
        raise NotImplementedError

    def fetch_bills(self, since: Any = None) -> List[Document]:
        raise NotImplementedError

    def push_voucher(self, v: Voucher) -> Dict[str, Any]:
        raise NotImplementedError

    # helpers for subclasses
    def ready(self, v: Voucher) -> None:
        probs = v.problems()
        if probs:
            raise ConnectorError("; ".join(probs))
        if self.strict_accounts:
            missing = sorted({l.account for l in v.legs if l.account not in self.accounts})
            if missing:
                raise ConnectorError(
                    f"{self.label} needs its own account for: {', '.join(missing)}; "
                    f"add them to {self.map_env} (JSON of name -> {self.label} account)")

    def account(self, name: str) -> Any:
        return self.accounts.get(name, name)

    def __repr__(self) -> str:  # never shows a secret
        return f"<{type(self).__name__} {self.name}>"


# --- checks -----------------------------------------------------------------

def ask_push(settings, connector_name: str, voucher: Voucher, risk: str = "medium") -> Dict[str, Any]:
    """Put 'push this voucher to <app>' on the Approvals tab. Nothing is sent yet."""
    from . import CONNECTORS, canonical
    name = canonical(connector_name)
    if name not in CONNECTORS:
        raise ConnectorError(f"no connector called {connector_name!r}; pick one of {', '.join(CONNECTORS)}")
    probs = voucher.problems()
    if probs:
        raise ConnectorError("; ".join(probs))
    total = sum(l.amount for l in voucher.legs if l.amount > 0)
    label = CONNECTORS[name].label
    ref = f"push:{name}:{voucher.when}:{voucher.kind}:{voucher.ref or voucher.narration[:40]}:{total}"
    return checks.ask(settings, f"connector:{name}", PUSH_ACTION,
                      {"connector": name, "voucher": voucher.to_dict()},
                      f"Send {voucher.kind} ₹{total / 100:,.2f} on {voucher.when} to {label}: "
                      f"{voucher.narration[:60]}", risk=risk, ref=ref)


def push_approved(settings, connector: Connector, check_id: Any) -> Dict[str, Any]:
    """Carry out one approved `connector.push` check, once.

    A check for another action, or for another app, is refused before it is
    touched, so it stays usable for what it was meant for. A check that isn't
    approved raises `checks.CheckError` from `claim`.
    """
    c = checks.get(settings, check_id)
    if c is None:
        raise ConnectorError(f"no check #{check_id}")
    if c.get("action") != PUSH_ACTION:
        raise ConnectorError(f"check #{check_id} is a {c.get('action')} check, not a connector push")
    if (c.get("args") or {}).get("connector") != connector.name:
        raise ConnectorError(f"check #{check_id} is for {(c.get('args') or {}).get('connector')}, "
                             f"not {connector.name}")
    c = checks.claim(settings, check_id)
    try:
        result = connector.push_voucher(Voucher.from_dict(c["args"]["voucher"]))
    except Exception as exc:
        checks.finish(settings, check_id, False, str(exc)[:500] or type(exc).__name__)
        raise
    checks.finish(settings, check_id, True, result)
    return result
