"""Tests for office_os.agency.pay_link_parts."""

import pytest
from office_os.agency.pay_link_parts import (
    PayError,
    WORDS,
    LIVE_OFF,
    test_key,
    hide,
    body,
    read_answer,
    rupees,
)


def test_test_key_with_live_key_raises_payerror():
    """A live key (not starting with rzp_test_) raises PayError with LIVE_OFF."""
    with pytest.raises(PayError) as exc:
        test_key('rzp_live_abcdefghijklmn')
    assert str(exc.value) == LIVE_OFF


def test_test_key_with_test_key_passes():
    """A test key starting with rzp_test_ does not raise."""
    # key built from pieces to avoid a real key in the repo
    key = 'rzp_' + 'test_' + 'a' * 14
    test_key(key)  # should not raise


def test_hide_replaces_key_and_secret_and_encoding():
    """hide replaces key_id, secret, and their base64 encoding with [hidden]."""
    key = 'rzp_test_abcdefghijklmn'
    secret = 'secret123'
    text = f'key={key} secret={secret} auth={key}:{secret}'
    result = hide(text, key_id=key, secret=secret)
    assert key not in result
    assert secret not in result
    # base64 encoding of 'key:secret' should also be hidden
    import base64
    encoded = base64.b64encode(f'{key}:{secret}'.encode()).decode()
    assert encoded not in result
    assert '[hidden]' in result


def test_hide_with_empty_key_leaves_text_unchanged():
    """If key_id and secret are empty, hide returns the original text."""
    text = 'some text with no secrets'
    assert hide(text) == text
    assert hide(text, key_id='') == text
    assert hide(text, secret='') == text


def test_body_with_valid_paise_and_ref_returns_expected_dict():
    """body returns a dict with the correct fields for valid inputs."""
    paise = 118000
    ref = 'abc'
    result = body(paise, ref, now=0.0)
    expected = {
        'amount': paise,
        'currency': 'INR',
        'accept_partial': False,
        'reference_id': ref,
        'description': '',
        'notify': {'sms': False, 'email': False},
        'reminder_enable': False,
        'expire_by': 7 * 86400,
    }
    assert result == expected


def test_body_with_customer_adds_customer_field():
    """When customer is non-empty, the result includes a customer dict."""
    paise = 100
    ref = 'ref1'
    customer = 'Acme'
    result = body(paise, ref, customer=customer, now=0.0)
    assert 'customer' in result
    assert result['customer'] == {'name': customer}


def test_body_with_bool_paise_raises_payerror():
    """paise as bool (True/False) raises PayError."""
    with pytest.raises(PayError) as exc:
        body(True, 'ref')
    assert 'paise must be an integer' in str(exc.value)
    with pytest.raises(PayError) as exc:
        body(False, 'ref')
    assert 'paise must be an integer' in str(exc.value)


def test_body_with_paise_out_of_range_raises_payerror():
    """paise < 100 or > 50000000 raises PayError."""
    with pytest.raises(PayError) as exc:
        body(99, 'ref')
    assert 'paise must be between 100 and 50000000' in str(exc.value)
    with pytest.raises(PayError) as exc:
        body(50000001, 'ref')
    assert 'paise must be between 100 and 50000000' in str(exc.value)


def test_body_with_invalid_ref_chars_raises_payerror():
    """ref with invalid characters raises PayError."""
    with pytest.raises(PayError) as exc:
        body(100, 'invalid ref!')
    assert 'ref must be 1 to 40 characters' in str(exc.value)
    with pytest.raises(PayError) as exc:
        body(100, '')
    assert 'ref must be 1 to 40 characters' in str(exc.value)
    with pytest.raises(PayError) as exc:
        body(100, 'a' * 41)
    assert 'ref must be 1 to 40 characters' in str(exc.value)


def test_body_with_days_out_of_range_raises_payerror():
    """days < 1 or > 180 raises PayError."""
    with pytest.raises(PayError) as exc:
        body(100, 'ref', days=0)
    assert 'days must be between 1 and 180' in str(exc.value)
    with pytest.raises(PayError) as exc:
        body(100, 'ref', days=181)
    assert 'days must be between 1 and 180' in str(exc.value)
    with pytest.raises(PayError) as exc:
        body(100, 'ref', days=True)
    assert 'days must be an integer' in str(exc.value)


def test_read_answer_with_valid_answer_returns_parsed_dict():
    """read_answer returns a dict with id, url, status, words, paid_paise."""
    paise = 118000
    answer = {
        'id': 'plink_ABC123',
        'short_url': 'https://rzp.io/xyz',
        'status': 'paid',
        'amount': paise,
        'amount_paid': paise,
    }
    result = read_answer(answer, paise)
    assert result['id'] == 'plink_ABC123'
    assert result['url'] == 'https://rzp.io/xyz'
    assert result['status'] == 'paid'
    assert result['words'] == WORDS['paid']
    assert result['paid_paise'] == paise


def test_read_answer_with_bad_status_raises_payerror():
    """status not in WORDS raises PayError."""
    answer = {
        'id': 'plink_ABC123',
        'short_url': 'https://rzp.io/xyz',
        'status': 'unknown',
        'amount': 100,
        'amount_paid': 0,
    }
    with pytest.raises(PayError) as exc:
        read_answer(answer, 100)
    assert "Razorpay sent an answer Office can't read." in str(exc.value)


def test_read_answer_with_bad_amount_raises_payerror():
    """amount not equal to paise raises PayError."""
    answer = {
        'id': 'plink_ABC123',
        'short_url': 'https://rzp.io/xyz',
        'status': 'paid',
        'amount': 200,
        'amount_paid': 200,
    }
    with pytest.raises(PayError) as exc:
        read_answer(answer, 100)
    assert "Razorpay sent an answer Office can't read." in str(exc.value)


def test_rupees_formats_paise_correctly():
    """rupees returns the Indian rupee format with symbol and two decimals."""
    assert rupees(118000) == '₹1,180.00'
    assert rupees(100) == '₹1.00'
    assert rupees(123456) == '₹1,234.56'
