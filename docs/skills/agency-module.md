keywords: office_os/agency, module, settings, store, injected, clock
How to write an Office agency module
- Python 3.9+, standard library only. Put `from __future__ import annotations` at the top.
- Every outside call (HTTP, a model, the clock, a file reader) comes in as an argument with a safe default, so tests can pass a fake.
- Settings are an Office Settings object. Files belong under `store.agency_root(settings)`, never in the repo.
- Money is whole paise as int. Show rupees only when printing.
- Small functions with one-line docstrings. Raise a named error (class FooError(RuntimeError)) with a plain message.
- Nothing sends, pays, deletes or merges. Anything that would reaches a person goes to `checks` as a draft that waits for a yes.
From ECC (MIT, see THIRD_PARTY.md):
- Catch the exact exception and keep its cause: `raise FooError("...") from e`. Never a bare `except:`.
- No list or dict as a default argument; use None.
