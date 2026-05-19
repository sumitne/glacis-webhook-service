#!/usr/bin/env python3
"""POST all appendix sample payloads to the ingestion API."""

import json
import sys
import time
from pathlib import Path

import httpx

API_BASE = "http://localhost:8000"
FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "sample_payloads.json"

ORDER = [
    "maersk_picked_up",
    "maersk_in_transit",
    "gfp_issued",
    "gfp_paid",
    "one_delivered",
    "marine_advisory",
]


def main() -> None:
    payloads = json.loads(FIXTURES.read_text())
    client = httpx.Client(base_url=API_BASE, timeout=30.0)

    health = client.get("/health")
    health.raise_for_status()
    print("API healthy")

    receipt_ids: list[str] = []
    for key in ORDER:
        payload = payloads[key]
        resp = client.post("/webhooks", json=payload)
        resp.raise_for_status()
        data = resp.json()
        receipt_ids.append(data["receipt_id"])
        print(f"Posted {key} -> receipt {data['receipt_id']}")

    print("\nWaiting for worker to process (up to 90s)...")
    for rid in receipt_ids:
        for _ in range(30):
            status = client.get(f"/webhooks/{rid}").json()
            if status["status"] in ("processed", "duplicate", "failed"):
                print(f"  {rid}: {status['status']}")
                break
            time.sleep(3)
        else:
            print(f"  {rid}: still pending")

    print("\nQuerying entities (URL-encode keys if needed):")
    examples = [
        "/shipments/shipment:MAEU240498712:MSKU7748112",
        "/invoices/invoice:GFP-INV-2026-Q2-08821",
    ]
    for path in examples:
        try:
            r = client.get(path)
            if r.status_code == 200:
                e = r.json()
                print(f"  {path} -> state={e.get('current_state')}, events={len(e.get('events', []))}")
            else:
                print(f"  {path} -> {r.status_code} (may need worker/LLM)")
        except Exception as exc:
            print(f"  {path} -> error: {exc}")

    client.close()


if __name__ == "__main__":
    try:
        main()
    except httpx.ConnectError:
        print("Cannot connect to API. Run: docker compose up --build", file=sys.stderr)
        sys.exit(1)
