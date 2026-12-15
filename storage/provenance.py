"""Read-only aggregation for experiment archives, reports and headless clients."""

import json
from pathlib import Path


def archives(root):
    # The current checkpoint wins if a crash interrupted its archive copy.
    root = Path(root)
    seen = set()
    for path in [
        root / "campaign.json",
        *sorted((root / "campaigns").glob("*.json"), reverse=True),
    ]:
        try:
            state = json.loads(path.read_text())
            if (
                isinstance(state, dict)
                and {"spec", "records", "id", "status"} <= state.keys()
            ):
                if isinstance(state["id"], str) and state["id"] not in seen:
                    seen.add(state["id"])
                    yield state
        except (OSError, ValueError):
            continue


def provenance(root, records):
    result = []
    ids = {run.mixture_id for run, _ in records}
    decisions = {}
    events = []
    if ids:
        for state in archives(root):
            for record in state["records"]:
                if record.get("mixture_id") in ids:
                    decisions[record["mixture_id"]] = dict(
                        campaign_id=state["id"],
                        specification=state["spec"],
                        observation=record,
                        exclusions=state.get("excluded", []),
                    )
        log = Path(root) / "workflow-events.jsonl"
        if log.exists():
            with log.open(encoding="utf-8") as stream:
                for line in stream:
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if event.get("mixture_id") in ids:
                        events.append(event)
    for run, m in records:
        result.append(
            dict(
                mixture_id=run.mixture_id,
                measurement_id=m.measurement_id,
                name=m.measurement_name,
                method=m.measurement_type,
                created=m.created_at,
                settings=m.settings,
                status=m.status,
                measurement=m.context,
                mixture=run.mixture_context,
                protocol=run.protocol_snapshot,
                decision=decisions.get(run.mixture_id),
                events=[e for e in events if e["mixture_id"] == run.mixture_id],
            )
        )
    return result
