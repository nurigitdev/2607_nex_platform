"""Deterministic scheduled attendance; no inferred payroll or disciplinary fact."""

from .daily_attendance import OFFSITE_KINDS, PAID_LEAVE_CLASSES


def _segments(events, window):
    start, end = window["scheduled_start"], window["scheduled_end"]
    opened = None
    segments, issues = [], set()
    for event in sorted(events, key=lambda e: (e["occurred_at"], e["event_id"])):
        at = event["occurred_at"]
        if event["event_type"] == "ACCESS_IN":
            if opened is not None and start <= at < end:
                issues.add("AMBIGUOUS_ACCESS_SEQUENCE")
            opened = at
        elif opened is None:
            if start < at <= end:
                issues.add("INCOMPLETE_EVIDENCE")
        else:
            left, right = max(opened, start), min(at, end)
            if left < right:
                if (at - opened).total_seconds() > 86400:
                    issues.add("AMBIGUOUS_ACCESS_SEQUENCE")
                else:
                    segments.append((left, right))
            opened = None
    if opened is not None and start <= opened < end:
        issues.add("INCOMPLETE_EVIDENCE")
    return segments, issues


def derive_scheduled_day(evidence):
    window = evidence["schedule"]["window"]
    required = window["required_minutes"]
    segments, issues = _segments(evidence["events"], window)
    paid = sum(
        int(e["quantity_minutes"])
        for e in evidence["leave_events"]
        if e["event_kind"] == "USE" and e["leave_class"] in PAID_LEAVE_CLASSES
    )
    unpaid = sum(
        int(e["quantity_minutes"])
        for e in evidence["leave_events"]
        if e["event_kind"] == "USE" and e["leave_class"] == "UNPAID_LEAVE"
    )
    if paid + unpaid > required:
        issues.add("LEAVE_CAPACITY_CONFLICT")
    schedule_class = "NOT_APPLICABLE"
    if segments:
        span = int((segments[-1][1] - segments[0][0]).total_seconds() // 60)
        actual = sum(
            int((right - left).total_seconds() // 60) for left, right in segments
        )
        break_budget = window["break_minutes"]
        if paid or unpaid:
            break_budget = min(
                break_budget, max(0, span - max(0, required - paid - unpaid))
            )
        remaining_break = max(0, break_budget - (span - actual))
        recognized = max(0, actual - remaining_break)
        if required:
            recognized = min(required, recognized)
        presence = "ONSITE"
        first, last = segments[0][0], segments[-1][1]
        schedule_class = "ON_TIME"
        if not paid and not unpaid and required:
            if first > window["core_start"]:
                issues.add("LATE_CANDIDATE")
                schedule_class = "LATE_CANDIDATE"
            if last < window["core_end"]:
                issues.add("EARLY_LEAVE_CANDIDATE")
                if schedule_class == "ON_TIME":
                    schedule_class = "EARLY_LEAVE_CANDIDATE"
    else:
        presence = "INCOMPLETE_EVIDENCE" if issues else "NO_EVIDENCE"
        recognized = 0
    offsite = [
        e for e in evidence["exceptions"] if e["exception_kind"] in OFFSITE_KINDS
    ]
    corrected = False
    corrections = [
        e
        for e in evidence["exceptions"]
        if e["exception_kind"]
        in {"MISSING_IN", "MISSING_OUT", "DEVICE_FAILURE", "ATTENDANCE_CORRECTION"}
    ]
    if corrections:
        latest_time = max(e["decided_at"] for e in corrections)
        latest = [e for e in corrections if e["decided_at"] == latest_time]
        candidate = latest[0]
        if len({e["recognized_minutes"] for e in latest}) != 1:
            issues.add("APPROVED_CORRECTION_CONFLICT")
        elif candidate["recognized_minutes"] is None:
            issues.add("EXCEPTION_MINUTES_MISSING")
        elif (
            candidate["effective_from"] > window["scheduled_start"]
            or candidate["effective_until"] < window["scheduled_end"]
        ):
            issues.add("PARTIAL_CORRECTION_REVIEW")
        else:
            recognized = (
                min(required, int(candidate["recognized_minutes"]))
                if required
                else int(candidate["recognized_minutes"])
            )
            issues.difference_update(
                {
                    "INCOMPLETE_EVIDENCE",
                    "AMBIGUOUS_ACCESS_SEQUENCE",
                    "LATE_CANDIDATE",
                    "EARLY_LEAVE_CANDIDATE",
                }
            )
            schedule_class = "NOT_APPLICABLE"
            corrected = True
    if offsite:
        if any(e.get("recognized_minutes") is None for e in offsite):
            issues.add("EXCEPTION_MINUTES_MISSING")
        else:
            approved = sum(int(e["recognized_minutes"]) for e in offsite)
            if segments:
                issues.add("OVERLAPPING_WORK_EVIDENCE")
            recognized = max(recognized, min(required, approved))
            if not segments:
                presence = "APPROVED_OFFSITE"
    if recognized and (paid or unpaid) and paid + unpaid + recognized > required:
        issues.add("WORK_LEAVE_OVERLAP")
    if required == 0 and recognized and not corrected:
        issues.add("NON_WORKDAY_ATTENDANCE_REVIEW")
    claimable = min(max(0, required - paid - unpaid), recognized)
    non_project = min(required, paid)
    if claimable + non_project + unpaid < required:
        issues.add("WORK_MINUTES_SHORTFALL" if recognized else "ABSENCE_CANDIDATE")
    if issues:
        capacity, review = "UNRESOLVED", "UNRESOLVED"
    elif claimable:
        capacity, review = "PROJECT_CLAIMABLE", "AUTOMATIC"
    elif non_project:
        capacity, review = "NON_PROJECT_PAID", "AUTOMATIC"
    else:
        capacity, review = "UNAVAILABLE", "AUTOMATIC"
    if corrected and not issues:
        review = "HR_CONFIRMED"
        if required == 0 and recognized:
            capacity = "OVERTIME_SEPARATE"
    pay = (
        "UNPAID"
        if unpaid
        else "PAID_WORK"
        if recognized
        else "PAID_LEAVE"
        if paid
        else "UNRESOLVED"
    )
    return {
        "presence_class": presence,
        "schedule_class": schedule_class,
        "pay_class": pay,
        "capacity_class": capacity,
        "review_state": review,
        "required_minutes": required,
        "recognized_minutes": recognized,
        "paid_leave_minutes": paid,
        "unpaid_minutes": unpaid,
        "project_claimable_minutes": claimable,
        "non_project_paid_minutes": non_project,
        "unresolved_codes": sorted(issues),
    }
