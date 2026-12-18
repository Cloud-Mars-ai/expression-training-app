"""Deterministic virtual-board replay. No network, TTS, hardware or persistence."""

import argparse
import json
from pathlib import Path
import sys


CARDS = {
    "A": ("报名说明", "请填写线上表单。"),
    "B": ("活动流程", "先签到，再参加开场介绍。"),
    "C": ("注意事项", "请保持通道畅通。"),
}
BLOCKED = {f"12-{suffix}": frozenset() for suffix in "abcde"}
BLOCKED["12-f"] = frozenset({"C"})
FIELDS = {"submit": "plan", "confirm": "revision", "cancel": None}


def _plan_issue(plan):
    if not isinstance(plan, dict) or set(plan) != {"action", "orderedIds", "scope"}:
        return "invalid-plan-fields"
    if plan["action"] != "preview":
        return "unsupported-action"
    ordered = plan["orderedIds"]
    if not isinstance(ordered, list) or not 1 <= len(ordered) <= len(CARDS):
        return "invalid-object-order"
    if any(not isinstance(item, str) or item not in CARDS for item in ordered):
        return "unknown-object"
    if len(set(ordered)) != len(ordered):
        return "duplicate-object"
    if plan["scope"] not in ("title", "full"):
        return "invalid-scope"
    return None


def _execute(scenario_id, revision, plan):
    ordered = plan["orderedIds"]
    scope = plan["scope"]
    base = {"mode": "simulation", "commandId": f"{scenario_id}:r{revision}"}
    if any(item in BLOCKED[scenario_id] for item in ordered):
        return {**base, "status": "failed", "reason": "object-unavailable", "observedResult": None}
    preview = [CARDS[item][0] if scope == "title" else "：".join(CARDS[item]) for item in ordered]
    return {
        **base,
        "status": "succeeded",
        "observedResult": {"orderedIds": list(ordered), "scope": scope, "preview": preview},
    }


def replay(scenario_id, events):
    """Return state/trace/receipt for one isolated event list."""
    if not isinstance(scenario_id, str) or scenario_id not in BLOCKED:
        raise ValueError("unknown scenarioId")
    if not isinstance(events, list):
        raise ValueError("events must be a list")
    revision, status, pending, receipt = 0, "awaiting-plan", None, None
    trace, seen = [], {}
    for event in events:
        if not isinstance(event, dict):
            raise ValueError("event must be an object")
        event_id, kind = event.get("id"), event.get("type")
        if not isinstance(event_id, str) or not event_id.strip():
            raise ValueError("event id must be a non-empty string")
        if not isinstance(kind, str) or kind not in FIELDS:
            raise ValueError("unknown event type")
        keys = {"id", "type"}
        if FIELDS[kind]:
            keys.add(FIELDS[kind])
        if set(event) != keys:
            raise ValueError(f"invalid event fields for {kind}")
        if kind == "confirm" and (type(event["revision"]) is not int or event["revision"] < 1):
            raise ValueError("revision must be a positive integer")
        signature = json.dumps(event, sort_keys=True)
        issue = None
        if event_id in seen:
            if seen[event_id] != signature:
                raise ValueError("event id reused with different content")
            outcome = "duplicate-ignored"
        elif status in {"cancelled", "executed", "execution-failed"}:
            outcome = "terminal-ignored"
        elif kind == "cancel":
            status, pending, outcome = "cancelled", None, "cancelled"
        elif kind == "submit":
            revision += 1
            issue = _plan_issue(event["plan"])
            pending = None if issue else event["plan"]
            status = "awaiting-plan" if issue else "awaiting-confirmation"
            outcome = "rejected-plan" if issue else "plan-ready"
        elif status != "awaiting-confirmation" or event["revision"] != revision:
            outcome = "confirmation-rejected"
        else:
            receipt = _execute(scenario_id, revision, pending)
            status = "executed" if receipt["status"] == "succeeded" else "execution-failed"
            pending, outcome = None, status
        seen[event_id] = signature
        trace.append({"eventId": event_id, "outcome": outcome, "revision": revision, "status": status})
        if issue:
            trace[-1]["reason"] = issue
    return {"mode": "simulation", "status": status, "revision": revision, "trace": trace, "receipt": receipt}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", nargs="?", default="-", help="UTF-8 JSON path or '-' for stdin")
    path = parser.parse_args().input
    try:
        raw = sys.stdin.buffer.read() if path == "-" else Path(path).read_bytes()
        payload = json.loads(raw)
        if not isinstance(payload, dict) or set(payload) != {"scenarioId", "events"}:
            raise ValueError("expected scenarioId and events")
        result = replay(payload["scenarioId"], payload["events"])
    except (ValueError, OSError) as exc:
        parser.exit(2, f"Invalid replay input: {exc}\n")
    print(json.dumps(result, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
