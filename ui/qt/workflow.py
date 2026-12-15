"""Operator-facing states. The engine retains final command admission."""


def status(s):
    e = s.experiment
    if e.workflow_phase == "recovery_required":
        return "Recovery required · Open Maintenance"
    if e.manual_play_state in ("paused", "pause_requested"):
        return (
            "Paused · review before resuming"
            if e.manual_play_state == "paused"
            else "Pause requested · finishing this stage"
        )
    if e.manual_play_plan_index is not None:
        stage = getattr(s, "running_stage", None) or e.manual_play_next_stage
        if stage:
            return (
                f"Experiment {e.manual_play_plan_index} of {e.manual_play_plan_count} · "
                + ("Ready to " if e.manual_play_state == "inactive" else "")
                + stage
            )
    return s.operation or e.operation or e.workflow_phase.replace("_", " ").capitalize()


def message(error):
    code = getattr(error, "code", None)
    if code in {
        "OperationStoppedError",
        "SequenceStoppedError",
        "MeasurementAbortedError",
    }:
        return "Run interrupted. Check Maintenance before continuing."
    if code:
        return error.detail
    # Older, already running engines return only text.
    kind, sep, reason = str(error).partition(": ")
    if sep and kind.endswith("Error"):
        if kind in {"OperationStoppedError", "SequenceStoppedError"}:
            return "Run interrupted. Check Maintenance before continuing."
        return reason
    return str(error)
