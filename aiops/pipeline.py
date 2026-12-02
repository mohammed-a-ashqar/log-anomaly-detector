"""Log -> templates -> per-minute series -> anomalies -> correlated incidents.

1. Template mining: variable parts (ids, numbers, IPs, durations) are masked,
   so 100k raw lines collapse into a few dozen event types (like Drain).
2. Detection: for each template, a robust z-score (median / MAD over a
   trailing window) flags minutes whose count is far above normal.
   A template never seen before that appears at ERROR/FATAL level is flagged too.
3. Correlation: anomalies close in time are grouped into one incident, so an
   on-call engineer gets 1 page instead of 40. The earliest anomalous
   template, and any deploy just before it, are reported as root-cause candidates.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import numpy as np

LINE = re.compile(r"^(\S+) (\S+) (DEBUG|INFO|WARN|ERROR|FATAL) (.*)$")
MASKS = [
    (re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b"), "<IP>"),
    (re.compile(r"#\d+"), "#<ID>"),
    (re.compile(r"\b\d+(?:\.\d+)?(ms|s|%)"), r"<NUM>\1"),
    (re.compile(r"(?<=[=/])\d+\b"), "<NUM>"),
    (re.compile(r"\b\d+\b"), "<NUM>"),
]
SEVERITY = {"DEBUG": 0, "INFO": 1, "WARN": 2, "ERROR": 3, "FATAL": 4}


def template(message: str) -> str:
    for rx, repl in MASKS:
        message = rx.sub(repl, message)
    return message


@dataclass
class Event:
    ts: datetime
    service: str
    level: str
    template: str
    raw: str


def parse(lines) -> list[Event]:
    out = []
    for line in lines:
        m = LINE.match(line.strip())
        if m:
            ts, svc, level, msg = m.groups()
            out.append(Event(datetime.fromisoformat(ts), svc, level, f"{svc} {level} {template(msg)}", msg))
    return out


@dataclass
class Anomaly:
    minute: datetime
    template: str
    count: int
    expected: float
    score: float
    reason: str


@dataclass
class Incident:
    start: datetime
    end: datetime
    anomalies: list[Anomaly] = field(default_factory=list)
    deploys: list[Event] = field(default_factory=list)

    @property
    def services(self) -> list[str]:
        return sorted({a.template.split()[0] for a in self.anomalies})

    @property
    def root_cause(self) -> Anomaly:
        # earliest first, then most severe, then strongest
        return min(self.anomalies, key=lambda a: (a.minute, -SEVERITY[a.template.split()[1]], -a.score))


def series(events: list[Event]) -> tuple[list[datetime], dict[str, np.ndarray]]:
    t0 = min(e.ts for e in events).replace(second=0, microsecond=0)
    n = int((max(e.ts for e in events) - t0).total_seconds() // 60) + 1
    counts: dict[str, np.ndarray] = defaultdict(lambda: np.zeros(n))
    for e in events:
        counts[e.template][int((e.ts - t0).total_seconds() // 60)] += 1
    return [t0 + timedelta(minutes=i) for i in range(n)], dict(counts)


def detect(events: list[Event], window: int = 60, z: float = 6.0, min_count: int = 5) -> list[Anomaly]:
    minutes, counts = series(events)
    first_seen: dict[str, int] = {}
    anomalies = []
    for tpl, ys in counts.items():
        level = tpl.split()[1]
        first_seen[tpl] = int(np.argmax(ys > 0))
        for i in range(window, len(ys)):
            hist = ys[i - window : i]
            med = float(np.median(hist))
            mad = float(np.median(np.abs(hist - med))) * 1.4826
            # floor on the spread: Poisson noise for low-volume templates
            spread = max(mad, np.sqrt(max(med, 1.0)))
            score = (ys[i] - med) / spread
            if ys[i] >= min_count and score >= z:
                anomalies.append(Anomaly(minutes[i], tpl, int(ys[i]), med, round(score, 1), "spike"))
            elif i == first_seen[tpl] and SEVERITY[level] >= 3 and ys[i] >= 1 and hist.sum() == 0:
                anomalies.append(Anomaly(minutes[i], tpl, int(ys[i]), 0.0, 99.0, "new error type"))
    return sorted(anomalies, key=lambda a: a.minute)


def correlate(
    anomalies: list[Anomaly],
    events: list[Event],
    gap_min: int = 5,
    deploy_lookback: int = 15,
) -> list[Incident]:
    # Anomalies close in time are one incident, not N pages.
    incidents: list[Incident] = []
    for a in anomalies:
        last = incidents[-1] if incidents else None
        if last and a.minute - last.end <= timedelta(minutes=gap_min):
            last.anomalies.append(a)
            last.end = max(last.end, a.minute)
        else:
            incidents.append(Incident(a.minute, a.minute, [a]))

    # A deploy shortly before an incident is the first suspect.
    deploys = [e for e in events if e.service == "deploy"]
    lookback = timedelta(minutes=deploy_lookback)
    for inc in incidents:
        inc.deploys = [
            d for d in deploys
            if timedelta(0) <= inc.start - d.ts <= lookback
        ]
    return incidents
