"""Run detection on a log file and write an incident report.

    python -m aiops.run                       # simulate data, detect, score against ground truth
    python -m aiops.run --logs /var/log/app.log --no-truth
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

from aiops.pipeline import correlate, detect, parse
from aiops.simulate import generate


def score(incidents, truth: list[dict]) -> dict:
    """Time to detect for each real incident, and how many pages were false alarms."""
    matched, ttd = set(), {}
    for t in truth:
        start = datetime.fromisoformat(t["start"])
        for i, inc in enumerate(incidents):
            if abs((inc.start - start).total_seconds()) <= 10 * 60:
                matched.add(i)
                ttd[t["name"]] = round(max(0.0, (inc.start - start).total_seconds() / 60) + 1, 1)
                break
    return {
        "incidents_true": len(truth),
        "incidents_detected": len(ttd),
        "time_to_detect_min": ttd,
        "pages_sent": len(incidents),
        "false_alarms": len(incidents) - len(matched),
    }


def report(incidents, events_n: int, templates_n: int, anomalies_n: int, metrics: dict | None) -> str:
    out = ["# Incident report", "", f"- Log lines analysed: **{events_n:,}**",
           f"- Distinct event templates: **{templates_n}**",
           f"- Anomalous template-minutes: **{anomalies_n}**, grouped into **{len(incidents)}** incident(s)", ""]
    if metrics:
        out += ["## Detection quality (vs. injected ground truth)", "", "```json", json.dumps(metrics, indent=2), "```", ""]
    for n, inc in enumerate(incidents, 1):
        rc = inc.root_cause
        out += [f"## Incident {n}: {inc.start:%Y-%m-%d %H:%M} to {inc.end:%H:%M}",
                f"- Services: {', '.join(inc.services)}",
                f"- Correlated alerts folded into this page: {len(inc.anomalies)}",
                f"- **Root-cause candidate:** `{rc.template}` ({rc.reason}, {rc.count}/min vs ~{rc.expected:.0f} normal)"]
        for d in inc.deploys:
            out.append(f"- **Change just before:** {d.ts:%H:%M:%S} `{d.raw}`")
        first: dict = {}
        for a in inc.anomalies:  # earliest minute per template, with its peak count and score
            f = first.setdefault(a.template, a)
            if a.score > f.score:
                first[a.template] = type(a)(f.minute, a.template, a.count, a.expected, a.score, a.reason)
        top = sorted(first.values(), key=lambda a: (a.minute, -a.score))[:5]
        out += ["", "| first seen | template | count/min | normal | score |", "|---|---|---|---|---|"]
        out += [f"| {a.minute:%H:%M} | `{a.template[:90]}` | {a.count} | {a.expected:.0f} | {a.score} |" for a in top]
        out.append("")
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--logs", default="data/app.log")
    ap.add_argument("--truth", default="data/ground_truth.json")
    ap.add_argument("--no-truth", action="store_true")
    ap.add_argument("--z", type=float, default=6.0)
    ap.add_argument("--out", default="reports/incident_report.md")
    args = ap.parse_args()

    if not Path(args.logs).exists():
        generate(Path(args.logs).parent)
    events = parse(Path(args.logs).read_text().splitlines())
    anomalies = detect(events, z=args.z)
    incidents = correlate(anomalies, events)
    metrics = None if args.no_truth else score(incidents, json.loads(Path(args.truth).read_text()))

    text = report(incidents, len(events), len({e.template for e in events}), len(anomalies), metrics)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
