"""Independent Paddle transaction verification before any license fulfillment."""
import httpx

from app.config import Settings


class PaddleVerificationError(Exception):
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
        if price.get("product_id") != "pro_01m5dze00fnh7drcyt8dpcp7gy":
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
