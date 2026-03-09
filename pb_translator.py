"""
pb_translator.py
────────────────
Post Fiat L1 — Protobuf → Hive Mind JSON translation layer.

Two operating modes (selected automatically):

  COMPILED MODE  — requires `pip install protobuf` and running protoc.
                   Uses real generated _pb2 classes. Enabled when the
                   `generated/` package is present.

  MOCK MODE      — zero dependencies. Represents protobuf messages as
                   plain Python dicts that mirror the .proto field names.
                   Identical translation logic runs in both modes; only
                   the source object type differs.

Integration points for the live L1 are labelled INTEGRATION STUB.

Usage:
    from pb_translator import registry, translate_message, MessageType

    # Translate a ValidatorHealth proto (or mock dict)
    json_str = translate_message(MessageType.VALIDATOR_HEALTH, proto_obj)
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable

log = logging.getLogger("pf.pb_translator")


# ─────────────────────────────────────────────────────────────────────────────
# MODE DETECTION
# ─────────────────────────────────────────────────────────────────────────────

def _detect_compiled_mode() -> bool:
    """
    Returns True only when protoc-generated stubs exist in generated/.
    Never raises — falls back to mock mode cleanly.
    """
    try:
        import generated.validator_health_pb2   # noqa: F401
        import generated.yield_signal_pb2       # noqa: F401
        import generated.task_payload_pb2       # noqa: F401
        log.info("pb_translator: COMPILED MODE (generated stubs found)")
        return True
    except ImportError:
        log.info("pb_translator: MOCK MODE (no compiled stubs — using dict representation)")
        return False


COMPILED_MODE = _detect_compiled_mode()


# ─────────────────────────────────────────────────────────────────────────────
# FIELD ACCESSOR
#
# Abstracts over two object models:
#   compiled proto  → attribute access  (msg.node_id)
#   mock dict       → key access        (msg["node_id"])
#
# All translators use get() exclusively — never touch objects directly.
# ─────────────────────────────────────────────────────────────────────────────

def get(msg: Any, field_name: str, default: Any = None) -> Any:
    """
    Unified field accessor for proto Message objects and mock dicts.
    For compiled protos, also accepts dotted paths: get(msg, "consensus.voting_power")
    """
    parts = field_name.split(".", 1)

    if isinstance(msg, dict):
        val = msg.get(parts[0], default)
    else:
        # Compiled protobuf Message
        val = getattr(msg, parts[0], default)

    if len(parts) == 2 and val is not None:
        return get(val, parts[1], default)
    return val


def get_repeated(msg: Any, field_name: str) -> list:
    """Returns a repeated field as a plain Python list."""
    val = get(msg, field_name, [])
    return list(val) if val else []


def get_map(msg: Any, field_name: str) -> dict:
    """Returns a map field as a plain Python dict."""
    val = get(msg, field_name, {})
    return dict(val) if val else {}


# ─────────────────────────────────────────────────────────────────────────────
# ENUM RESOLUTION
#
# Compiled protos expose enums as integers; mock dicts use string names.
# EnumResolver normalises both to canonical string values.
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class EnumResolver:
    """Maps integer enum values → canonical string names for one enum type."""
    mapping: dict[int, str]
    default: str = "UNSPECIFIED"

    def resolve(self, val: Any) -> str:
        if isinstance(val, str):
            return val                        # mock dict already a string
        return self.mapping.get(int(val), self.default)


_NODE_STATUS = EnumResolver({
    0: "NODE_STATUS_UNSPECIFIED",
    1: "NODE_STATUS_HEALTHY",
    2: "NODE_STATUS_DEGRADED",
    3: "NODE_STATUS_JAILED",
    4: "NODE_STATUS_SYNCING",
    5: "NODE_STATUS_ISOLATED",
})

_SEVERITY = EnumResolver({
    0: "SEVERITY_UNSPECIFIED",
    1: "SEVERITY_INFO",
    2: "SEVERITY_WARNING",
    3: "SEVERITY_CRITICAL",
}, default="SEVERITY_UNSPECIFIED")

# Normalise severity to the short form used by downstream consumers
_SEVERITY_SHORT: dict[str, str] = {
    "SEVERITY_INFO":        "INFO",
    "SEVERITY_WARNING":     "WARNING",
    "SEVERITY_CRITICAL":    "CRITICAL",
    "SEVERITY_UNSPECIFIED": "UNSPECIFIED",
}

_SIGNAL_TYPE = EnumResolver({
    0: "SIGNAL_TYPE_UNSPECIFIED",
    1: "SIGNAL_TYPE_APY_DRIFT",
    2: "SIGNAL_TYPE_TVL_DECLINE",
    3: "SIGNAL_TYPE_UTIL_SPIKE",
    4: "SIGNAL_TYPE_MATURITY",
    5: "SIGNAL_TYPE_POSITION_DRIFT",
    6: "SIGNAL_TYPE_LIQUIDITY_DROP",
})

# Strip prefix for downstream readability
_SIGNAL_TYPE_SHORT: dict[str, str] = {
    "SIGNAL_TYPE_APY_DRIFT":      "APY_DRIFT",
    "SIGNAL_TYPE_TVL_DECLINE":    "TVL_DECLINE",
    "SIGNAL_TYPE_UTIL_SPIKE":     "UTILIZATION_SPIKE",
    "SIGNAL_TYPE_MATURITY":       "MATURITY_COUNTDOWN",
    "SIGNAL_TYPE_POSITION_DRIFT": "POSITION_DRIFT",
    "SIGNAL_TYPE_LIQUIDITY_DROP": "LIQUIDITY_DROP",
    "SIGNAL_TYPE_UNSPECIFIED":    "UNSPECIFIED",
}

_TASK_TYPE = EnumResolver({
    0: "TASK_TYPE_UNSPECIFIED",
    1: "TASK_TYPE_REBALANCE",
    2: "TASK_TYPE_VOTE_PROPOSAL",
    3: "TASK_TYPE_ALERT_DISPATCH",
    4: "TASK_TYPE_MONITOR_LOG",
})

_TASK_TYPE_SHORT: dict[str, str] = {
    "TASK_TYPE_REBALANCE":      "REBALANCE_TASK",
    "TASK_TYPE_VOTE_PROPOSAL":  "VOTE_PROPOSAL",
    "TASK_TYPE_ALERT_DISPATCH": "ALERT_DISPATCH",
    "TASK_TYPE_MONITOR_LOG":    "MONITOR_LOG",
    "TASK_TYPE_UNSPECIFIED":    "UNSPECIFIED",
}

_TASK_PRIORITY = EnumResolver({
    0: "PRIORITY_UNSPECIFIED",
    1: "PRIORITY_LOW",
    2: "PRIORITY_NORMAL",
    3: "PRIORITY_HIGH",
    4: "PRIORITY_URGENT",
})

_PRIORITY_SHORT: dict[str, str] = {
    "PRIORITY_URGENT":      "URGENT",
    "PRIORITY_HIGH":        "HIGH",
    "PRIORITY_NORMAL":      "NORMAL",
    "PRIORITY_LOW":         "LOW",
    "PRIORITY_UNSPECIFIED": "UNSPECIFIED",
}


def _ts_to_iso(unix_ts: Any) -> str:
    """Convert a Unix timestamp (int/float) to ISO-8601 UTC string."""
    try:
        return datetime.fromtimestamp(int(unix_ts), tz=timezone.utc)\
                       .isoformat().replace("+00:00", "Z")
    except (TypeError, ValueError, OSError):
        return "INVALID_TIMESTAMP"


# ─────────────────────────────────────────────────────────────────────────────
# TRANSLATOR FUNCTIONS
#
# One function per message type.  Each accepts a proto Message OR mock dict
# and returns a plain Python dict ready for json.dumps().
# Adding a new message type = write one function + register it below.
# ─────────────────────────────────────────────────────────────────────────────

def translate_validator_health(msg: Any) -> dict:
    """
    ValidatorHealth proto → pf-validator-signal-v1 JSON dict.
    Maps consensus sub-message and repeated peers list.
    """
    consensus = get(msg, "consensus") or {}
    peers_raw = get_repeated(msg, "peers")

    severity_raw   = _SEVERITY.resolve(get(msg, "severity", 0))
    severity_short = _SEVERITY_SHORT.get(severity_raw, severity_raw)

    status_raw = _NODE_STATUS.resolve(get(msg, "status", 0))

    peers = [
        {
            "peer_id":    get(p, "peer_id", ""),
            "address":    get(p, "address", ""),
            "latency_ms": get(p, "latency_ms", 0),
        }
        for p in peers_raw
    ]

    missed = int(get(consensus, "missed_blocks", 0))
    total  = int(get(consensus, "total_blocks",  1))
    miss_rate = round(missed / max(total, 1) * 100, 4)

    return {
        "schema_version":              "pf-validator-signal-v1",
        "message_type":                "ValidatorHealth",
        "node_id":                     get(msg, "node_id", ""),
        "moniker":                     get(msg, "moniker", ""),
        "network":                     get(msg, "network", ""),
        "version":                     get(msg, "version", ""),
        "status":                      status_raw,
        "severity":                    severity_short,
        "uptime_pct":                  round(float(get(msg, "uptime_pct", 0)), 4),
        "latency_ms":                  round(float(get(msg, "latency_ms", 0)), 2),
        "consensus": {
            "participation_pct":  round(float(get(consensus, "participation_pct", 0)), 4),
            "last_vote_height":   int(get(consensus, "last_vote_height", 0)),
            "current_height":     int(get(consensus, "current_height", 0)),
            "missed_blocks":      missed,
            "total_blocks":       total,
            "miss_rate_pct":      miss_rate,
            "voting_power":       int(get(consensus, "voting_power", 0)),
        },
        "peers":      peers,
        "peer_count": len(peers),
        "sampled_at": _ts_to_iso(get(msg, "sampled_at", 0)),
        "labels":     get_map(msg, "labels"),
        "_source":    "protobuf" if COMPILED_MODE else "mock_dict",
    }


def translate_yield_signal(msg: Any) -> dict:
    """
    YieldSignal proto → pf-signal-v1 JSON dict.
    Flattens the nested ThresholdBreach sub-message.
    """
    breach = get(msg, "breach") or {}

    severity_raw   = _SEVERITY.resolve(get(msg, "severity", 0))
    severity_short = _SEVERITY_SHORT.get(severity_raw, severity_raw)

    stype_raw   = _SIGNAL_TYPE.resolve(get(msg, "signal_type", 0))
    stype_short = _SIGNAL_TYPE_SHORT.get(stype_raw, stype_raw)

    return {
        "schema_version":     "pf-signal-v1",
        "message_type":       "YieldSignal",
        "signal_id":          get(msg, "signal_id", ""),
        "signal_type":        stype_short,
        "severity":           severity_short,
        "protocol":           get(msg, "protocol", ""),
        "pool_id":            get(msg, "pool_id", ""),
        "pool_name":          get(msg, "pool_name", ""),
        "position_usd":       round(float(get(msg, "position_usd", 0)), 2),
        "metric_name":        get(breach, "metric_name", ""),
        "current_value":      round(float(get(breach, "current_value",   0)), 6),
        "threshold_value":    round(float(get(breach, "threshold_value", 0)), 6),
        "baseline_value":     round(float(get(breach, "baseline_value",  0)), 6),
        "drift_pct":          round(float(get(breach, "drift_pct",       0)), 4),
        "recommended_action": get(msg, "recommended_action", ""),
        "timestamp":          _ts_to_iso(get(msg, "timestamp", 0)),
        "is_stale_data":      bool(get(msg, "is_stale_data", False)),
        "metadata":           get_map(msg, "metadata"),
        "_source":            "protobuf" if COMPILED_MODE else "mock_dict",
    }


def translate_task_payload(msg: Any) -> dict:
    """
    TaskPayload proto → pf-task-v1 JSON dict.
    Resolves the oneof TaskInstructions variant via field presence.
    """
    task_type_raw   = _TASK_TYPE.resolve(get(msg, "task_type", 0))
    task_type_short = _TASK_TYPE_SHORT.get(task_type_raw, task_type_raw)

    priority_raw   = _TASK_PRIORITY.resolve(get(msg, "priority", 0))
    priority_short = _PRIORITY_SHORT.get(priority_raw, priority_raw)

    # Resolve oneof instructions
    instr_msg = get(msg, "instructions") or {}
    rebalance = get(instr_msg, "rebalance")
    vote      = get(instr_msg, "vote")

    if rebalance:
        instructions = {
            "type":             "rebalance",
            "action":           get(rebalance, "action", ""),
            "exit_pct":         int(get(rebalance, "exit_pct", 0)),
            "max_slippage_bps": int(get(rebalance, "max_slippage_bps", 0)),
            "use_aggregator":   bool(get(rebalance, "use_aggregator", False)),
        }
    elif vote:
        instructions = {
            "type":              "vote",
            "proposal_type":     get(vote, "proposal_type", ""),
            "quorum_required":   round(float(get(vote, "quorum_required", 0)), 4),
            "voting_window_hrs": int(get(vote, "voting_window_hrs", 0)),
        }
    else:
        instructions = {}

    return {
        "schema_version":     "pf-task-v1",
        "message_type":       "TaskPayload",
        "task_id":            get(msg, "task_id", ""),
        "task_type":          task_type_short,
        "priority":           priority_short,
        "validator_id":       get(msg, "validator_id", ""),
        "source_signal_id":   get(msg, "source_signal_id", ""),
        "protocol":           get(msg, "protocol", ""),
        "pool_id":            get(msg, "pool_id", ""),
        "position_usd":       round(float(get(msg, "position_usd", 0)), 2),
        "confidence":         round(float(get(msg, "confidence", 0)), 4),
        "rationale":          get(msg, "rationale", ""),
        "recommended_action": get(msg, "recommended_action", ""),
        "instructions":       instructions,
        "created_at":         _ts_to_iso(get(msg, "created_at", 0)),
        "ttl_seconds":        int(get(msg, "ttl_seconds", 0)),
        "metadata":           get_map(msg, "metadata"),
        "_source":            "protobuf" if COMPILED_MODE else "mock_dict",
    }


# ─────────────────────────────────────────────────────────────────────────────
# TRANSLATOR REGISTRY
#
# Maps MessageType → translator function.
# Adding a new message type = one entry here.
# ─────────────────────────────────────────────────────────────────────────────

class MessageType(str, Enum):
    VALIDATOR_HEALTH = "ValidatorHealth"
    YIELD_SIGNAL     = "YieldSignal"
    TASK_PAYLOAD     = "TaskPayload"


_TRANSLATORS: dict[MessageType, Callable[[Any], dict]] = {
    MessageType.VALIDATOR_HEALTH: translate_validator_health,
    MessageType.YIELD_SIGNAL:     translate_yield_signal,
    MessageType.TASK_PAYLOAD:     translate_task_payload,
}


def translate_message(
    msg_type:      MessageType,
    msg:           Any,
    pretty_print:  bool = False,
) -> str:
    """
    Public entry point.
    Accepts a MessageType enum value and either a compiled proto Message
    object (COMPILED_MODE) or a plain dict (MOCK_MODE).
    Returns a JSON string.
    """
    translator = _TRANSLATORS.get(msg_type)
    if translator is None:
        raise ValueError(f"No translator registered for MessageType: {msg_type!r}. "
                         f"Available: {list(_TRANSLATORS)}")
    result = translator(msg)
    return json.dumps(result, indent=2 if pretty_print else None)


def register_translator(
    msg_type:   MessageType,
    translator: Callable[[Any], dict],
) -> None:
    """
    Extension hook: register a translator for a new message type at runtime.
    Allows downstream packages to add message types without modifying this file.

    Example:
        def translate_governance_vote(msg): ...
        register_translator(MessageType.GOVERNANCE_VOTE, translate_governance_vote)
    """
    _TRANSLATORS[msg_type] = translator
    log.info("Registered translator for %s", msg_type)


# ─────────────────────────────────────────────────────────────────────────────
# INTEGRATION STUB — Live proto Message injection
#
# [INTEGRATION STUB]
# In compiled mode, proto objects arrive from one of these sources:
#
#   1. gRPC stream from a running L1 node:
#        import grpc
#        import generated.postfiat_l1_pb2_grpc as stub_grpc
#        channel = grpc.insecure_channel("localhost:9090")
#        # client = stub_grpc.ValidatorServiceStub(channel)
#        # for msg in client.StreamHealth(request): translate_message(...)
#
#   2. Deserialized from raw bytes (e.g. from a message queue):
#        from generated.validator_health_pb2 import ValidatorHealth
#        msg = ValidatorHealth()
#        msg.ParseFromString(raw_bytes)
#        translate_message(MessageType.VALIDATOR_HEALTH, msg)
#
#   3. google.protobuf.json_format bridge (useful for debugging):
#        from google.protobuf.json_format import MessageToDict
#        raw_dict = MessageToDict(msg)
#        translate_message(MessageType.VALIDATOR_HEALTH, raw_dict)
#
# ─────────────────────────────────────────────────────────────────────────────
