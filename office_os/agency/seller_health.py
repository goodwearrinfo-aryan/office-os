from __future__ import annotations

from typing import List, Dict, Any, Tuple


class SellerHealth:
    def __init__(self, seller_id: str) -> None:
        self.seller_id = seller_id

    def score(self, metrics: Dict[str, Any]) -> Tuple[int, str]:
        # Extract metrics with defaults
        orders = metrics.get("orders", 0)
        returns = metrics.get("returns", 0)
        cancellations = metrics.get("cancellations", 0)
        late_shipments = metrics.get("late_shipments", 0)
        stockouts = metrics.get("stockouts", 0)
        avg_rating = metrics.get("avg_rating", 0)
        gross = metrics.get("gross", 0)

        # Compute component scores, clamped between 0 and 100
        order_score = max(0, min(orders * 10, 100))
        return_score = max(0, min(returns * 5, 100))
        cancellation_score = max(0, min(cancellations * 10, 100))
        late_score = max(0, min(late_shipments * 10, 100))
        stockout_score = max(0, min(stockouts * 10, 100))
        rating_score = max(0, min(avg_rating * 0.2, 100))
        gross_score = max(0, min(gross * 0.0001, 100))

        # Priority order for tie-breaking: avg_rating first, then gross, then orders, etc.
        components = [
            ("avg_rating", rating_score),
            ("gross", gross_score),
            ("orders", order_score),
            ("returns", return_score),
            ("cancellations", cancellation_score),
            ("late_shipments", late_score),
            ("stockouts", stockout_score),
        ]

        max_score = max(score for _, score in components)
        highest_factor = next(name for name, score in components if score == max_score)

        total_score = int(max_score)
        return total_score, highest_factor

    def trend(self, weeks: List[Dict[str, Any]]) -> str:
        if len(weeks) <= 1:
            return "stable"
        first_orders = weeks[0].get("orders", 0)
        last_orders = weeks[-1].get("orders", 0)
        if first_orders < last_orders:
            return "rising"
        elif first_orders > last_orders:
            return "falling"
        else:
            return "stable"
