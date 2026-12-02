# log-anomaly-detector

AIOps pipeline that reads raw application logs and turns them into **a small number of correlated incidents with a root-cause candidate**, instead of hundreds of alerts.

```
raw logs ─► template mining ─► per-minute series ─► robust anomaly detection ─► correlation ─► incident report
             (mask ids, IPs,     (one series per       (median/MAD z-score,       (time window,     (root cause,
              numbers, ms)        event template)        new error types)           deploy linking)   MTTD)
```

## Result on 24 h of simulated multi-service logs

Two incidents are injected with known start times, so detection quality is measured, not guessed.

| metric | value |
|---|---|
| log lines analysed | 72,180 |
| distinct event templates | 16 |
| anomalous template-minutes | 94 |
| pages sent to on-call | **2** (one per real incident) |
| false alarms | **0** |
| time to detect | **1 min** for both incidents |

For the database incident the report names `db FATAL remaining connection slots are reserved...` as the root-cause candidate and links the deploy that happened 4 minutes earlier (`db pool_size 50 -> 20`), folding 71 anomalies across `api`, `db` and `worker` into one page.

## How it works

* **Template mining** (`aiops/pipeline.py`): variable parts are masked, so `GET /api/orders/123 200 in 45ms` and `GET /api/orders/9876 200 in 3ms` become the same event type.
* **Detection**: per template, a robust z-score against the trailing 60 minutes (median and MAD, with a Poisson floor for rare events). An ERROR/FATAL template that has never been seen before is flagged on first appearance.
* **Correlation**: anomalies less than 5 minutes apart join one incident. The earliest, most severe template is the root-cause candidate, and deploys in the previous 15 minutes are attached as suspected changes.

## Run

```bash
pip install -r requirements.txt
python -m aiops.run                         # simulate logs, detect, score against ground truth
python -m aiops.run --logs /var/log/app.log --no-truth
pytest -q
```

The log format is `<ISO timestamp> <service> <LEVEL> <message>`; adapt the `LINE` regex for other formats.
