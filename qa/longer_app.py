"""
The app with a made-up record: two acts a week for three months. Only for the checks of the sweep.
"""

import json
import runpy
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from trade_defence_desk import desk_data  # noqa: E402

LONGER = Path(__file__).with_name("report") / "longer.json"


def longer_record() -> dict:
    """
    The real record, then a check on every day, and one of its acts again each Tuesday and Friday.
    """
    record = json.loads((desk_data.PAGE / "feed.json").read_text(encoding="utf-8"))
    real, day = record["acts"], date.fromisoformat(record["checks"][-1]["day"])
    for n in range(1, 91):
        on = (day + timedelta(days=n)).isoformat()
        record["checks"].append({"day": on, "at": f"{on}T13:00:00Z"})
        if (day + timedelta(days=n)).weekday() in (1, 4):
            act = {**real[n % len(real)], "act": f"2027/{n}", "celex": f"32027R{n:04}"}
            record["acts"].insert(0, {**act, "published": on, "found": on})
    return record


if not LONGER.exists():
    LONGER.parent.mkdir(exist_ok=True)
    LONGER.write_text(json.dumps(longer_record()), encoding="utf-8")
desk_data.FEED = LONGER
desk_data.ONLINE = "http://localhost:1/none"
runpy.run_path(str(ROOT / "streamlit_app.py"), run_name="__main__")
