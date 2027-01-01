"""Office payment link parts for Razorpay test mode."""

import base64
import re
from urllib.parse import urlsplit

class PayError(RuntimeError):
    """Raised when a payment link operation fails."""

WORDS = {
    'created': 'Not paid yet',
    'partially_paid': 'Paid in part',
    'paid': 'Paid (test)',
    'expired': 'Expired',
    'cancelled': 'Cancelled',
}

LIVE_OFF = 'Only Razorpay test keys work here. Live payments are switched off.'

def _check_key(key_id: str) -> None:
    """Raise PayError unless key_id is a test key."""
    if not isinstance(key_id, str) or not key_id.startswith('rzp_test_'):
        raise PayError(LIVE_OFF)

test_key = _check_key
test_key.__test__ = False  # prevent pytest from collecting this as a test

def hide(text: str, key_id: str = '', secret: str = '') -> str:
    """Replace key_id, secret and their base64 encoding with [hidden]."""
    result = text
    if key_id:
        result = result.replace(key_id, '[hidden]')
    if secret:
        result = result.replace(secret, '[hidden]')
    if key_id and secret:
        encoded = base64.b64encode(f'{key_id}:{secret}'.encode()).decode()
        result = result.replace(encoded, '[hidden]')
    return result

def body(
    paise: int,
    ref: str,
    about: str = '',
    customer: str = '',
    days: int = 7,
    now: float = 0.0,
) -> dict:
    """Build a payment link request body after validating inputs."""
    if type(paise) is not int:
        raise PayError('paise must be an integer')
    if paise < 100 or paise > 50000000:
        raise PayError('paise must be between 100 and 50000000')
    if not isinstance(ref, str) or not re.fullmatch(r'[A-Za-z0-9/_-]{1,40}', ref):
        raise PayError('ref must be 1 to 40 characters, each a letter, digit, /, _ or -')
    if type(days) is not int:
        raise PayError('days must be an integer')
    if days < 1 or days > 180:
        raise PayError('days must be between 1 and 180')

    about_clean = about.replace('\n', ' ')[:200]
    customer_clean = customer.replace('\n', ' ')[:80]

    result = {
        'amount': paise,
        'currency': 'INR',
        'accept_partial': False,
        'reference_id': ref,
        'description': about_clean,
        'notify': {'sms': False, 'email': False},
        'reminder_enable': False,
        'expire_by': int(now) + days * 86400,
    }
    if customer_clean:
        result['customer'] = {'name': customer_clean}
    return result

def read_answer(answer: dict, paise: int) -> dict:
    """Parse a Razorpay payment link answer into a standard dict."""
    try:
        link_id = answer['id']
        short_url = answer['short_url']
        status = answer['status']
        amount = answer['amount']
        amount_paid = answer['amount_paid']
    except KeyError:
        raise PayError("Razorpay sent an answer Office can't read.")

    if not re.fullmatch(r'plink_[A-Za-z0-9]+', link_id):
        raise PayError("Razorpay sent an answer Office can't read.")

    parsed = urlsplit(short_url)
    if parsed.scheme != 'https' or parsed.hostname != 'rzp.io':
        raise PayError("Razorpay sent an answer Office can't read.")

    if status not in WORDS:
        raise PayError("Razorpay sent an answer Office can't read.")

    if amount != paise:
        raise PayError("Razorpay sent an answer Office can't read.")

    if type(amount_paid) is not int or amount_paid < 0:
        raise PayError("Razorpay sent an answer Office can't read.")

    return {
        'id': link_id,
        'url': short_url,
        'status': status,
        'words': WORDS[status],
        'paid_paise': amount_paid,
    }

def rupees(paise: int) -> str:
    """Format paise as Indian rupees with symbol and two decimals."""
    return '₹' + f'{paise / 100:,.2f}'
