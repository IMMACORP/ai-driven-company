"""Embed job — sinh vector(1024) cho case_study_chunks chưa có embedding.

Chạy sau seeders (002_case_study_chunks.sql) — các chunk insert với
`embedding = NULL`. Job này gọi AWS Bedrock Titan Embed v2 rồi UPDATE.

Usage:
    cd backend && uv run python scripts/embed_case_studies.py [--force]

ENV: DATABASE_URL, AWS_REGION, BEDROCK_EMBED_MODEL_ID (xem .env.example).
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import boto3
import psycopg

EMBED_MODEL = os.getenv("BEDROCK_EMBED_MODEL_ID", "amazon.titan-embed-text-v2:0")
AWS_REGION = os.getenv("AWS_REGION", "ap-northeast-1")
EMBED_DIM = 1024


def _dsn() -> str:
    url = os.getenv(
        "DATABASE_URL",
        "postgresql://postgres:postgres@localhost:5432/ai_revenue",
    )
    # psycopg dùng DSN thuần, bỏ driver SQLAlchemy (+asyncpg)
    return url.replace("+asyncpg", "")


def embed_text(client, text: str) -> list[float]:
    """Gọi Bedrock Titan Embed v2 → list[float] 1024 chiều."""
    body = json.dumps({"inputText": text, "dimensions": EMBED_DIM, "normalize": True})
    resp = client.invoke_model(modelId=EMBED_MODEL, body=body)
    payload = json.loads(resp["body"].read())
    return payload["embedding"]


def main() -> int:
    parser = argparse.ArgumentParser(description="Embed case_study_chunks via Bedrock Titan v2")
    parser.add_argument("--force", action="store_true", help="re-embed cả chunk đã có embedding")
    args = parser.parse_args()

    where = "" if args.force else "WHERE embedding IS NULL"
    bedrock = boto3.client("bedrock-runtime", region_name=AWS_REGION)

    with psycopg.connect(_dsn()) as conn, conn.cursor() as cur:
        cur.execute(f"SELECT id, content FROM case_study_chunks {where} ORDER BY created_at")
        rows = cur.fetchall()
        if not rows:
            print("No chunks to embed (use --force to re-embed).")
            return 0

        print(f"Embedding {len(rows)} chunk(s) with {EMBED_MODEL}...")
        for chunk_id, content in rows:
            vector = embed_text(bedrock, content)
            cur.execute(
                """
                UPDATE case_study_chunks
                SET embedding = %s::vector,
                    embedding_model = %s,
                    embedded_at = now()
                WHERE id = %s
                """,
                (str(vector), EMBED_MODEL, chunk_id),
            )
            print(f"  ✓ {chunk_id}")
        conn.commit()

    print(f"Done — {len(rows)} chunk(s) embedded.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
