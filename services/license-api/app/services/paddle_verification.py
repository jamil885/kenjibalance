"""Independent Paddle transaction verification before any license fulfillment."""
import httpx

from app.config import Settings


class PaddleVerificationError(Exception):
    pass


class PaddleAdjustmentReviewRequired(PaddleVerificationError):
    """Provider confirmed an unresolved or non-full adjustment; do not revoke."""
    pass


class PaddleVerificationClient:
    def __init__(self, settings: Settings, client: httpx.Client | None = None):
        if not settings.paddle_api_key:
            raise PaddleVerificationError("Paddle API key is not configured")
        self.settings = settings
        self.client = client or httpx.Client(timeout=12.0)

    def _get(self, path: str) -> dict:
        base = "https://sandbox-api.paddle.com" if self.settings.paddle_sandbox else "https://api.paddle.com"
        try:
            response = self.client.get(
                base + path,
                headers={
                    "Authorization": f"Bearer {self.settings.paddle_api_key}",
                    "Paddle-Version": "1",
                    "Accept": "application/json",
                },
            )
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
                raise PaddleVerificationError("invalid Paddle API response")
            return payload["data"]
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            raise PaddleVerificationError("Paddle API verification failed") from exc


    def verify_no_refund(self, transaction_id: str) -> None:
        """Fail closed if Paddle reports refunds or disputes, including pending ones."""
        if not transaction_id.startswith("txn_") or len(transaction_id) > 128:
            raise PaddleVerificationError("invalid transaction identifier")
        base = "https://sandbox-api.paddle.com" if self.settings.paddle_sandbox else "https://api.paddle.com"
        url = base + "/adjustments"
        params = {"transaction_id": transaction_id, "per_page": 50}
        for _ in range(20):
            try:
                response = self.client.get(url, params=params, headers={
                    "Authorization": f"Bearer {self.settings.paddle_api_key}",
                    "Paddle-Version": "1",
                    "Accept": "application/json",
                })
                response.raise_for_status()
                payload = response.json()
            except (httpx.HTTPError, ValueError, TypeError) as exc:
                raise PaddleVerificationError("could not verify Paddle refunds") from exc
            if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
                raise PaddleVerificationError("invalid Paddle adjustments response")
            for adjustment in payload["data"]:
                if not isinstance(adjustment, dict) or adjustment.get("transaction_id") != transaction_id:
                    raise PaddleVerificationError("unexpected Paddle adjustment")
                if adjustment.get("action") in {"refund", "chargeback", "chargeback_warning"} and adjustment.get("status") != "rejected":
                    raise PaddleVerificationError("purchase has a refund or dispute")
            pagination = (payload.get("meta") or {}).get("pagination")
            if not isinstance(pagination, dict) or not isinstance(pagination.get("has_more"), bool):
                raise PaddleVerificationError("invalid Paddle pagination")
            if not pagination["has_more"]:
                return
            next_url = pagination.get("next")
            if not isinstance(next_url, str) or not next_url.startswith(base + "/adjustments?"):
                raise PaddleVerificationError("invalid Paddle pagination URL")
            url, params = next_url, None
        raise PaddleVerificationError("Paddle adjustments pagination exceeded safe limit")

    def verify_main_purchase(self, transaction_id: str) -> tuple[str, str]:
        """Return verified transaction ID and buyer email; do not issue a license."""
        if not transaction_id.startswith("txn_") or len(transaction_id) > 128:
            raise PaddleVerificationError("invalid transaction identifier")
        transaction = self._get(f"/transactions/{transaction_id}")
        if transaction.get("id") != transaction_id or transaction.get("status") != "completed":
            raise PaddleVerificationError("transaction is not completed")
        if transaction.get("subscription_id") is not None:
            raise PaddleVerificationError("subscriptions are not supported")
        items = transaction.get("items")
        if not isinstance(items, list) or len(items) != 1:
            raise PaddleVerificationError("purchase must contain one catalog item")
        item = items[0]
        if not isinstance(item, dict) or item.get("quantity") != 1:
            raise PaddleVerificationError("purchase quantity must be one")
        price = item.get("price")
        if not isinstance(price, dict) or price.get("id") != self.settings.paddle_main_price_id:
            raise PaddleVerificationError("transaction price does not match KenjiBalance")
        if price.get("billing_cycle") is not None:
            raise PaddleVerificationError("recurring prices are not supported")
        # Verify the product itself, not only its price ID.
        if price.get("product_id") != self.settings.paddle_main_product_id:
            raise PaddleVerificationError("incorrect KenjiBalance product")
        unit_price = price.get("unit_price")
        if not isinstance(unit_price, dict) or (
            unit_price.get("amount") != "15000"
            or unit_price.get("currency_code") != "USD"
        ):
            raise PaddleVerificationError("incorrect KenjiBalance catalog price")
        customer_id = transaction.get("customer_id")
        if not isinstance(customer_id, str) or not customer_id.startswith("ctm_"):
            raise PaddleVerificationError("missing customer")
        customer = self._get(f"/customers/{customer_id}")
        email = customer.get("email")
        if customer.get("id") != customer_id or not isinstance(email, str) or "@" not in email:
            raise PaddleVerificationError("invalid customer email")
        return transaction_id, email

    def verify_extra_device_purchase(self, transaction_id: str) -> tuple[str, str, str]:
        """Verify payment and identify the existing license; do not modify entitlements."""
        from uuid import UUID

        if not transaction_id.startswith("txn_") or len(transaction_id) > 128:
            raise PaddleVerificationError("invalid transaction ID")
        txn = self._get(f"/transactions/{transaction_id}")
        if txn.get("id") != transaction_id or txn.get("status") != "completed":
            raise PaddleVerificationError("payment is not completed")
        if txn.get("subscription_id") is not None:
            raise PaddleVerificationError("subscription is not supported")
        items = txn.get("items")
        if not isinstance(items, list) or len(items) != 1:
            raise PaddleVerificationError("expected one extra-device item")
        item = items[0]
        if not isinstance(item, dict) or type(item.get("quantity")) is not int or item["quantity"] != 1:
            raise PaddleVerificationError("invalid quantity")
        price = item.get("price")
        if not isinstance(price, dict) or (
            price.get("id") != self.settings.paddle_extra_device_price_id
            or price.get("product_id") != self.settings.paddle_extra_device_product_id
            or price.get("billing_cycle") is not None
        ):
            raise PaddleVerificationError("incorrect extra-device catalog item")
        unit = price.get("unit_price")
        if not isinstance(unit, dict) or unit.get("amount") != "5000" or unit.get("currency_code") != "USD":
            raise PaddleVerificationError("incorrect extra-device amount")
        custom = txn.get("custom_data")
        if not isinstance(custom, dict) or custom.get("purpose") != "extra_device":
            raise PaddleVerificationError("missing extra-device purpose")
        try:
            target_id = str(UUID(str(custom["license_id"])))
        except (KeyError, TypeError, ValueError) as exc:
            raise PaddleVerificationError("invalid target license ID") from exc
        customer_id = txn.get("customer_id")
        if not isinstance(customer_id, str) or not customer_id.startswith("ctm_"):
            raise PaddleVerificationError("invalid customer ID")
        customer = self._get(f"/customers/{customer_id}")
        email = customer.get("email")
        if customer.get("id") != customer_id or not isinstance(email, str) or "@" not in email:
            raise PaddleVerificationError("invalid customer email")
        return transaction_id, email, target_id

    def purchase_kind(self, transaction_id: str) -> str:
        """Classify from Paddle's API, never from untrusted webhook custom data.

        Actual fulfillment repeats all product, amount, buyer and refund checks.
        """
        if not transaction_id.startswith("txn_") or len(transaction_id) > 128:
            raise PaddleVerificationError("invalid transaction identifier")
        txn = self._get(f"/transactions/{transaction_id}")
        if txn.get("id") != transaction_id or txn.get("status") != "completed":
            raise PaddleVerificationError("transaction is not completed")
        if txn.get("subscription_id") is not None:
            raise PaddleVerificationError("subscriptions are not supported")
        items = txn.get("items")
        if not isinstance(items, list) or len(items) != 1:
            raise PaddleVerificationError("expected exactly one purchase item")
        item = items[0]
        if not isinstance(item, dict) or type(item.get("quantity")) is not int or item["quantity"] != 1:
            raise PaddleVerificationError("invalid purchase quantity")
        price = item.get("price")
        if not isinstance(price, dict):
            raise PaddleVerificationError("missing price")
        price_id = price.get("id")
        if price_id == self.settings.paddle_main_price_id:
            return "main"
        if price_id == self.settings.paddle_extra_device_price_id:
            return "extra_device"
        raise PaddleVerificationError("purchase price is not recognized")

    def _verify_full_item_adjustment(
        self, transaction_id: str, adjustment: dict,
    ) -> None:
        """Accept a partial transaction adjustment only when every line item is fully covered."""
        transaction = self._get(f"/transactions/{transaction_id}")
        if transaction.get("id") != transaction_id or transaction.get("status") != "completed":
            raise PaddleAdjustmentReviewRequired("adjustment transaction is not completed")

        details = transaction.get("details")
        line_items = details.get("line_items") if isinstance(details, dict) else None
        adjustment_items = adjustment.get("items")
        transaction_totals = details.get("totals") if isinstance(details, dict) else None
        adjustment_totals = adjustment.get("totals")
        if (
            not isinstance(line_items, list)
            or not line_items
            or not isinstance(adjustment_items, list)
            or not adjustment_items
            or not isinstance(transaction_totals, dict)
            or not isinstance(adjustment_totals, dict)
        ):
            raise PaddleAdjustmentReviewRequired("adjustment line items are incomplete")

        def amount_value(value: object) -> int | None:
            if not isinstance(value, str) or not value.isdigit():
                return None
            return int(value)

        transaction_currency = transaction.get("currency_code")
        if (
            not isinstance(transaction_currency, str)
            or adjustment_totals.get("currency_code") != transaction_currency
        ):
            raise PaddleAdjustmentReviewRequired("adjustment currency does not match")

        expected: dict[str, int] = {}
        for item in line_items:
            if not isinstance(item, dict):
                raise PaddleAdjustmentReviewRequired("invalid original line item")
            item_id = item.get("id")
            totals = item.get("totals")
            amount = amount_value(totals.get("total")) if isinstance(totals, dict) else None
            if (
                not isinstance(item_id, str)
                or not item_id.startswith("txnitm_")
                or item_id in expected
                or amount is None
                or amount <= 0
            ):
                raise PaddleAdjustmentReviewRequired("invalid original line item totals")
            expected[item_id] = amount

        grand_total = amount_value(transaction_totals.get("grand_total"))
        adjustment_total = amount_value(adjustment_totals.get("total"))
        if (
            grand_total is None
            or grand_total <= 0
            or sum(expected.values()) != grand_total
            or adjustment_total != grand_total
        ):
            raise PaddleAdjustmentReviewRequired("adjustment does not cover transaction total")

        covered: dict[str, int] = {}
        for item in adjustment_items:
            if not isinstance(item, dict) or item.get("type") != "full":
                raise PaddleAdjustmentReviewRequired("adjustment contains a partial line item")
            item_id = item.get("item_id")
            totals = item.get("totals")
            raw_amount = item.get("amount")
            amount = amount_value(raw_amount) if raw_amount is not None else None
            item_total = amount_value(totals.get("total")) if isinstance(totals, dict) else None
            if (
                not isinstance(item_id, str)
                or item_id not in expected
                or item_id in covered
                or item_total is None
                or item_total != expected[item_id]
                or (raw_amount is not None and amount != expected[item_id])
            ):
                raise PaddleAdjustmentReviewRequired("adjustment line item does not match purchase")
            covered[item_id] = item_total

        if covered != expected or sum(covered.values()) != grand_total:
            raise PaddleAdjustmentReviewRequired("adjustment does not fully cover every purchase item")

    def verify_full_adverse_adjustment(self, transaction_id: str) -> None:
        """Require one approved full refund/chargeback, including full coverage of partial-type adjustments.

        Pending, multiple, or incompletely covered adjustments remain in manual review.
        """
        if (
            not isinstance(transaction_id, str)
            or not transaction_id.startswith("txn_")
            or len(transaction_id) > 128
        ):
            raise PaddleVerificationError("invalid transaction identifier")
        base = (
            "https://sandbox-api.paddle.com"
            if self.settings.paddle_sandbox
            else "https://api.paddle.com"
        )
        url = base + "/adjustments"
        params = {"transaction_id": transaction_id, "per_page": 50}
        adverse_adjustments: list[dict] = []
        for _ in range(20):
            try:
                response = self.client.get(url, params=params, headers={
                    "Authorization": f"Bearer {self.settings.paddle_api_key}",
                    "Paddle-Version": "1",
                    "Accept": "application/json",
                })
                response.raise_for_status()
                payload = response.json()
            except (httpx.HTTPError, ValueError, TypeError) as exc:
                raise PaddleVerificationError("could not verify Paddle adjustments") from exc
            if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
                raise PaddleVerificationError("invalid Paddle adjustments response")
            for adj in payload["data"]:
                if not isinstance(adj, dict) or adj.get("transaction_id") != transaction_id:
                    raise PaddleVerificationError("unexpected Paddle adjustment")
                action = adj.get("action")
                status = adj.get("status")
                if action == "chargeback_warning" and status not in {"rejected", "reversed"}:
                    raise PaddleAdjustmentReviewRequired(
                        "Paddle chargeback warning requires manual review"
                    )
                if action in {"refund", "chargeback"} and status not in {"rejected", "reversed"}:
                    if status != "approved":
                        raise PaddleAdjustmentReviewRequired(
                            "Paddle adjustment requires manual review"
                        )
                    adverse_adjustments.append(adj)
            pagination = (payload.get("meta") or {}).get("pagination")
            if not isinstance(pagination, dict) or not isinstance(pagination.get("has_more"), bool):
                raise PaddleVerificationError("invalid Paddle pagination")
            if not pagination["has_more"]:
                if len(adverse_adjustments) != 1:
                    raise PaddleAdjustmentReviewRequired(
                        "expected exactly one approved adverse adjustment"
                    )
                adjustment = adverse_adjustments[0]
                if adjustment.get("type") == "full":
                    return
                if adjustment.get("type") == "partial":
                    self._verify_full_item_adjustment(transaction_id, adjustment)
                    return
                raise PaddleAdjustmentReviewRequired("Paddle adjustment requires manual review")
            next_url = pagination.get("next")
            if not isinstance(next_url, str) or not next_url.startswith(base + "/adjustments?"):
                raise PaddleVerificationError("invalid Paddle pagination URL")
            url, params = next_url, None
        raise PaddleVerificationError("Paddle adjustments pagination exceeded safe limit")
