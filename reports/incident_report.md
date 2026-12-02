# Incident report

- Log lines analysed: **72,180**
- Distinct event templates: **16**
- Anomalous template-minutes: **94**, grouped into **2** incident(s)

## Detection quality (vs. injected ground truth)

```json
{
  "incidents_true": 2,
  "incidents_detected": 2,
  "time_to_detect_min": {
    "db-connection-exhaustion": 1.0,
    "credential-stuffing": 1.0
  },
  "pages_sent": 2,
  "false_alarms": 0
}
```

## Incident 1: 2026-11-30 09:12 to 09:29
- Services: api, db, worker
- Correlated alerts folded into this page: 71
- **Root-cause candidate:** `db FATAL remaining connection slots are reserved for non-replication superuser connections` (spike, 8/min vs ~0 normal)
- **Change just before:** 09:08:05 `release v2.31.0 rolled out to api (db pool_size 50 -> 20)`

| first seen | template | count/min | normal | score |
|---|---|---|---|---|
| 09:12 | `worker ERROR Job SyncInventory#<ID> failed: SQLSTATE[<NUM>] connection timed out` | 3 | 0 | 99.0 |
| 09:12 | `api ERROR SQLSTATE[<NUM>] could not connect to server: Connection timed out in <NUM>ms` | 51 | 0 | 51.0 |
| 09:12 | `db FATAL remaining connection slots are reserved for non-replication superuser connections` | 31 | 0 | 31.0 |
| 09:13 | `api INFO GET /api/orders/<NUM> <NUM> in <NUM>ms user=<NUM>` | 46 | 10 | 11.4 |

## Incident 2: 2026-11-30 17:40 to 17:51
- Services: auth
- Correlated alerts folded into this page: 23
- **Root-cause candidate:** `auth WARN login failed user=<NUM> ip=<IP> reason=bad_password` (spike, 18/min vs ~0 normal)

| first seen | template | count/min | normal | score |
|---|---|---|---|---|
| 17:40 | `auth WARN login failed user=<NUM> ip=<IP> reason=bad_password` | 77 | 0 | 77.0 |
| 17:41 | `auth WARN rate limit hit ip=<IP> route=/login` | 19 | 0 | 19.0 |
