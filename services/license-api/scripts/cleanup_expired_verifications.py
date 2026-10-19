"""Run from services/license-api: python scripts/cleanup_expired_verifications.py [--apply]."""
import argparse
import json

from app.db.session import SessionLocal
from app.services.retention import cleanup_expired_verifications


def main() -> None:
    parser = argparse.ArgumentParser(description="Prune OTP verifications expired >24h ago.")
    parser.add_argument(
        "--apply", action="store_true",
        help="Commit deletions (without this flag only counts are returned)",
    )
    args = parser.parse_args()
    with SessionLocal() as db:
        result = cleanup_expired_verifications(db, apply=args.apply)
    print(json.dumps({"mode": "apply" if args.apply else "dry-run", "rows": result}))


if __name__ == "__main__":
    main()
