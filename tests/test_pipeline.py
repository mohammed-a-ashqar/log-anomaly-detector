import json
from pathlib import Path

from aiops.pipeline import correlate, detect, parse, template
from aiops.run import score
from aiops.simulate import generate


def test_template_masks_variables():
    a = template("GET /api/orders/123 200 in 45ms user=9 ip 10.0.0.1")
    b = template("GET /api/orders/9876 200 in 3ms user=42 ip 10.0.3.77")
    assert a == b


def test_detects_both_incidents_without_false_alarms(tmp_path: Path):
    generate(tmp_path, seed=3)
    events = parse((tmp_path / "app.log").read_text().splitlines())
    incidents = correlate(detect(events), events)
    m = score(incidents, json.loads((tmp_path / "ground_truth.json").read_text()))
    assert m["incidents_detected"] == 2
    assert m["false_alarms"] == 0
    assert all(t <= 3 for t in m["time_to_detect_min"].values())


def test_deploy_is_linked_to_the_db_incident(tmp_path: Path):
    generate(tmp_path, seed=3)
    events = parse((tmp_path / "app.log").read_text().splitlines())
    incidents = correlate(detect(events), events)
    db = next(i for i in incidents if "db" in i.services)
    assert db.deploys and "pool_size" in db.deploys[0].raw
