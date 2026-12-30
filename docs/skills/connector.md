keywords: connectors/, connector, api, oauth, erp, tally, sap, netsuite, sage, zoho, quickbooks, xero
How to write an accounting connector
- Subclass `Connector` from `office_os/agency/connectors/base.py` and use its helpers: `require_url`, `same_host`, `make_doc`, `money`, `MAX_PAGES`.
- Money helpers come from `connectors/base.py`. `office_os/agency/accounting.py` has `parse_amount`, `parse_date` and `to_paise`, and no `money`.
- Secrets come from environment variables only, https only, and never appear in an error, repr or log.
- Follow next-page links only on the same host, at most MAX_PAGES pages.
- Pushes are drafts where the app has them, and only after the voucher passed `self.ready(v)`.
- Tests use a fake transport that records each call; check the method, URL and body it sent.
