"""Reconcile one completed Corvus Scribe intake with ElevenLabs credit analytics."""
from decimal import Decimal, ROUND_HALF_UP
import json

from urllib.request import Request, urlopen
from engine import key
import storage

# Local Scribe v3 estimate. The analytics query still reports the real charge.
V3_CREDITS_PER_MINUTE = Decimal("18.34")


def v3_credit_estimate(seconds):
    amount = seconds if isinstance(seconds, Decimal) else Decimal(str(seconds))
    return (amount / 60 * V3_CREDITS_PER_MINUTE).quantize(Decimal(1), rounding=ROUND_HALF_UP)


def check(srt):
    marker = srt.parent.parent / "scribe-call" / "scribe-submitted.json"
    reply = srt.parent / "scribe-response.json"
    if srt.parent.parent.parent == storage.ROOT / "Jobs":
        job = storage.Job(srt.parent.parent.name)
        marker, reply = job.marker, job.response
    elif srt.name != "transcript.srt" or not marker.exists():
        job = storage.Job(storage.fingerprint(srt))
        marker, reply = job.marker, job.response
    submission = json.loads(marker.read_text())
    seconds = Decimal(str(submission["upload"]["duration"]))
    start = int(marker.stat().st_mtime) // 60 * 60
    end = (int(reply.stat().st_mtime) // 60 + 1) * 60
    if not 0 < end - start <= 86400:
        raise ValueError("Check the original submission and completion times in the request log.")
    request = Request("https://api.elevenlabs.io/v1/workspace/analytics/query/usage-by-product-over-time",
                      headers={"xi-api-key": key(), "Content-Type": "application/json"},
                      data=json.dumps({"start_time":start*1000, "end_time":end*1000-1,
                                       "interval_seconds":60, "group_by":["product_type"]}).encode())
    with urlopen(request, timeout=20) as response:
        result = json.loads(response.read(), parse_float=Decimal)
    units = dict(zip(result["columns"], result["column_units"]))
    if units.get("total_usage") != "credits" or units.get("total_minutes") != "min":
        raise ValueError("Analytics did not return speech usage in credits and minutes.")
    rows = [dict(zip(result["columns"], row)) for row in result["rows"]]
    active = [row for row in rows if row["product_type"] == "STT" and row["usage_count"]]
    if (len(active) != 1 or active[0]["usage_count"] != 1
            or abs(active[0]["total_minutes"] * 60 - seconds) > 1):
        raise ValueError("No unique speech-to-text charge matches the submission window and duration.")
    row = active[0]
    print(f"Actual: {row['total_usage']} credits at {row['timestamp']} "
          f"for {seconds / 60:.3f} minutes.")
    if submission["settings"]["model_id"] == "scribe_v3":
        estimate = v3_credit_estimate(seconds)
        print(f"Estimate: {estimate} credits. Difference: {row['total_usage'] - estimate:+} credits.")
