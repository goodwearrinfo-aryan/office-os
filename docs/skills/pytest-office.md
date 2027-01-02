keywords: tests/, test_, pytest, fixture, office
How to write the test file
- Take settings from the `office` fixture and folders from `tmp_path`. `office` is a Settings object, never a dict.
- Import only names the module really defines, and call them with the arguments it really takes.
- Work out every expected value by hand first: count list items, add the paise, check the dates.
- No network, no real sleeps, no keys. Pass fake callables and a fixed clock.
- Each test checks one behaviour, with a name that says it: `test_a_late_bill_is_listed_first`.
- Three to eight tests are enough. A failing edge case teaches more than five happy paths.
From ECC (MIT, see THIRD_PARTY.md):
- Check a refusal with `pytest.raises(FooError, match="...")`, not try/except.
- Many inputs, one check: `@pytest.mark.parametrize`.
- Tests share no state.
- Still failing after a fix? Find the cause again from that one test, then change code.
