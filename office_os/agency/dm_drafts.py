"""DM drafts for agency messages.

Classifies a customer message into one of several categories and, when enabled,
prepares a short draft reply for order status or size help only.

The draft is never sent; it is only prepared for a person to review.

Only the owner can enable this feature with OFFICE_DM_DRAFTS=on.
"""
from __future__ import annotations

import re
from typing import Callable, Optional


class DM_Drafts:
    """Prepare draft replies for simple customer intents.

    Args:
        model: Callable that receives (message: str, order: Optional[str], ask: bool) and returns a draft string or None.
        enabled: Whether draft preparation is turned on.
    """

    def __init__(self, model: Callable[[str, Optional[str], bool], Optional[str]], enabled: bool):
        self.model = model
        self.enabled = enabled

    def classify(self, message: str) -> str:
        """Classify a customer message into one of the known categories.

        Returns:
            "order status", "size help", "return or refund", "complaint", or "other".
        """
        text = message.strip().lower()
        if not text:
            return "other"
        if any(word in text for word in ("order", "status", "where", "when", "how long")):
            return "order status"
        if any(word in text for word in ("size", "measure", "fit", "height", "width", "length")):
            return "size help"
        if any(word in text for word in ("return", "refund", "exchange")):
            return "return or refund"
        if any(word in text for word in ("defective", "broken", "problem", "issue", "bad")):
            return "complaint"
        return "other"

    def draft(self, message: str, order: Optional[str], ask: bool) -> Optional[str]:
        """Prepare a draft reply if the message is order status or size help and drafts are enabled.

        Args:
            message: The customer's message.
            order: Optional order identifier; ignored unless ask is True.
            ask: Whether the customer is asking for information (True) or status (False).

        Returns:
            A short draft reply, or None if not applicable or drafts are disabled.
        """
        if not self.enabled:
            return None
        category = self.classify(message)
        if category not in ("order status", "size help"):
            return None
        return self.model(message, order, ask)
