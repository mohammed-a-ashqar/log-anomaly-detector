"""Generate 24 h of realistic multi-service logs with known incidents injected.

Because we know exactly when each incident starts, the detector's
time-to-detect and false-alarm rate can be measured instead of guessed.
"""
from __future__ import annotations

import json
import random
from datetime import datetime, timedelta
from pathlib import Path

START = datetime(2026, 11, 30, 0, 0, 0)

NORMAL = {
    "api": [
        ("INFO", "GET /api/orders/{id} 200 in {ms}ms user={user}", 40),
        ("INFO", "POST /api/orders 201 in {ms}ms user={user}", 12),
        ("INFO", "GET /api/products?page={n} 200 in {ms}ms", 30),
        ("WARN", "Slow request GET /api/reports/{id} took {slow}ms", 1),
    ],
    "worker": [
        ("INFO", "Job SendInvoice#{id} processed in {ms}ms", 10),
        ("INFO", "Job SyncInventory#{id} processed in {ms}ms", 6),
        ("ERROR", "Job SendInvoice#{id} failed: SMTP 421 try again later", 0.2),
    ],
    "db": [
        ("INFO", "checkpoint complete: wrote {n} buffers ({pct}%)", 2),
        ("INFO", "connection received: host={ip} port={port}", 8),
    ],
    "auth": [
        ("INFO", "login ok user={user} ip={ip}", 6),
        ("WARN", "login failed user={user} ip={ip} reason=bad_password", 0.6),
    ],
}

# (name, start minute, duration minutes, root service, extra log lines per minute)
INCIDENTS = [
    {
        "name": "db-connection-exhaustion",
        "start": 9 * 60 + 12,
        "duration": 18,
        "deploy_before": 4,
        "lines": [
            ("db", "FATAL", "remaining connection slots are reserved for non-replication superuser connections", 25),
            ("api", "ERROR", "SQLSTATE[08006] could not connect to server: Connection timed out in {ms}ms", 40),
            ("worker", "ERROR", "Job SyncInventory#{id} failed: SQLSTATE[08006] connection timed out", 12),
            ("api", "INFO", "GET /api/orders/{id} 503 in {slow}ms user={user}", 30),
        ],
    },
    {
        "name": "credential-stuffing",
        "start": 17 * 60 + 40,
        "duration": 12,
        "deploy_before": None,
        "lines": [
            ("auth", "WARN", "login failed user={user} ip={attacker} reason=bad_password", 60),
            ("auth", "WARN", "rate limit hit ip={attacker} route=/login", 15),
        ],
    },
]


def fill(tpl: str, rng: random.Random, attacker: str) -> str:
    return tpl.format(
        id=rng.randint(1000, 99999),
        ms=rng.randint(8, 180),
        slow=rng.randint(2500, 30000),
        user=rng.randint(1, 4000),
        n=rng.randint(100, 9000),
        pct=round(rng.random() * 10, 1),
        ip=f"10.0.{rng.randint(0, 9)}.{rng.randint(2, 254)}",
        port=rng.randint(30000, 65000),
        attacker=attacker,
    )


def generate(out: Path, seed: int = 7, minutes: int = 24 * 60) -> None:
    rng = random.Random(seed)
    out.mkdir(parents=True, exist_ok=True)
    lines: list[tuple[datetime, str]] = []
    traffic = lambda m: 0.4 + 0.6 * max(0.0, 1 - abs(m - 13 * 60) / (9 * 60))  # daily curve

    for m in range(minutes):
        t0 = START + timedelta(minutes=m)
        for svc, events in NORMAL.items():
            for level, tpl, rate in events:
                n = sum(rng.random() < rate * traffic(m) / 10 for _ in range(10))
                for _ in range(n):
                    ts = t0 + timedelta(seconds=rng.random() * 60)
                    lines.append((ts, f"{ts.isoformat(timespec='milliseconds')} {svc} {level} {fill(tpl, rng, '')}"))
        for inc in INCIDENTS:
            if inc["deploy_before"] and m == inc["start"] - inc["deploy_before"]:
                ts = t0 + timedelta(seconds=5)
                lines.append((ts, f"{ts.isoformat(timespec='milliseconds')} deploy INFO release v2.31.0 rolled out to api (db pool_size 50 -> 20)"))
            if inc["start"] <= m < inc["start"] + inc["duration"]:
                ramp = min(1.0, (m - inc["start"] + 1) / 3)
                attacker = f"185.220.{inc['start'] % 200}.{17}"
                for svc, level, tpl, rate in inc["lines"]:
                    for _ in range(int(rate * ramp * rng.uniform(0.7, 1.3))):
                        ts = t0 + timedelta(seconds=rng.random() * 60)
                        lines.append((ts, f"{ts.isoformat(timespec='milliseconds')} {svc} {level} {fill(tpl, rng, attacker)}"))

    lines.sort()
    (out / "app.log").write_text("\n".join(l for _, l in lines) + "\n")
    truth = [
        {"name": i["name"], "start": (START + timedelta(minutes=i["start"])).isoformat(), "duration_min": i["duration"]}
        for i in INCIDENTS
    ]
    (out / "ground_truth.json").write_text(json.dumps(truth, indent=2))
    print(f"wrote {len(lines):,} log lines to {out / 'app.log'}")


if __name__ == "__main__":
    generate(Path("data"))
