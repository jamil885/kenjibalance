"""Limpieza controlada de verificaciones vencidas."""

import argparse
import json
import os

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.services.retention import cleanup_expired_verifications


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    database_url = os.environ.get("DATABASE_URL")

    if not database_url:
        raise SystemExit(
            "ERROR: DATABASE_URL no está configurada."
        )

    if database_url.startswith("postgres://"):
        database_url = database_url.replace(
            "postgres://", "postgresql+psycopg://", 1
        )
    elif database_url.startswith("postgresql://"):
        database_url = database_url.replace(
            "postgresql://", "postgresql+psycopg://", 1
        )

    engine = create_engine(database_url, pool_pre_ping=True)

    try:
        with Session(engine) as db:
            result = cleanup_expired_verifications(
                db,
                apply=args.apply,
            )

        print(
            json.dumps(
                {
                    "mode": "apply" if args.apply else "dry-run",
                    "rows": result,
                },
                indent=2,
            )
        )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
