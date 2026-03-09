"""
test_translator.py
──────────────────
Generates dummy Protobuf-shaped mock dicts, runs them through pb_translator,
and validates the resulting JSON against expected shapes.

Runs in two modes:
  MOCK MODE    — no dependencies; default
  COMPILED MODE — set COMPILED_MODE=1 and have generated/ stubs on the path

Usage:
    python test_translator.py            # all tests, pretty output
    python test_translator.py --json     # emit raw JSON payloads only
"""

from __future__ import annotations

import json
import sys
import time
import uuid
from typing import Any

from pb_translator import (
    MessageType,
    translate_message,
    COMPILED_MODE,
)


# ─────────────────────────────────────────────────────────────────────────────
# MOCK PROTO FACTORIES
#
# These functions return plain dicts whose keys mirror the .proto field names
# exactly. In compiled mode, swap the return value for a real Message object
# populated with the same data.
# ─────────────────────────────────────────────────────────────────────────────

def _mock_validator_health(
    node_id:        str  = "pf1val_c3d4e5f6a1b2",
    moniker:        str  = "chorus-one",
    status:         str  = "NODE_STATUS_DEGRADED",
    severity:       str  = "SEVERITY_WARNING",
    uptime_pct:     float = 95.31,
    latency_ms:     float = 412.7,
    missed_blocks:  int  = 8,
    total_blocks:   int  = 100,
    participation:  float = 82.5,
    last_vote:      int  = 1_000_088,
    height:         int  = 1_000_100,
    voting_power:   int  = 1_100_000,
    peers:          list | None = None,
) -> dict:
    if peers is None:
        peers = [
            {"peer_id": "peer_abc", "address": "10.0.0.1:26656", "latency_ms": 38},
            {"peer_id": "peer_def", "address": "10.0.0.2:26656", "latency_ms": 91},
        ]
    return {
        "node_id":    node_id,
        "moniker":    moniker,
        "network":    "postfiat-testnet-1",
        "version":    "v0.1.0-testnet",
        "status":     status,
        "severity":   severity,
        "uptime_pct": uptime_pct,
        "latency_ms": latency_ms,
        "consensus": {
            "participation_pct": participation,
            "last_vote_height":  last_vote,
            "current_height":    height,
            "missed_blocks":     missed_blocks,
            "total_blocks":      total_blocks,
            "voting_power":      voting_power,
        },
        "peers":      peers,
        "sampled_at": int(time.time()),
        "labels":     {"region": "us-east-1", "operator": "chorus-one"},
    }


def _mock_yield_signal(
    signal_id:   str   = None,
    signal_type: str   = "SIGNAL_TYPE_UTIL_SPIKE",
    severity:    str   = "SEVERITY_CRITICAL",
    protocol:    str   = "Morpho",
    pool_id:     str   = "0xBEEF01735c132Ada46AA9aA4c54623cAA92A64CB",
    pool_name:   str   = "Morpho USDC/wstETH",
    position_usd: float = 4000.0,
    metric_name: str   = "utilization_ratio",
    current:     float = 0.93,
    threshold:   float = 0.90,
    baseline:    float = 0.60,
    drift_pct:   float = 55.0,
    stale:       bool  = False,
) -> dict:
    return {
        "signal_id":          signal_id or str(uuid.uuid4()),
        "signal_type":        signal_type,
        "severity":           severity,
        "protocol":           protocol,
        "pool_id":            pool_id,
        "pool_name":          pool_name,
        "position_usd":       position_usd,
        "breach": {
            "metric_name":     metric_name,
            "current_value":   current,
            "threshold_value": threshold,
            "baseline_value":  baseline,
            "drift_pct":       drift_pct,
        },
        "recommended_action": (
            f"Utilization at {current:.0%} on {protocol} — withdrawal capacity "
            "severely constrained. Stage exit immediately."
        ),
        "timestamp":    int(time.time()),
        "is_stale_data": stale,
        "metadata":     {"source": "yield_sentinel", "version": "1.0.0"},
    }


def _mock_task_payload(
    task_id:     str   = None,
    task_type:   str   = "TASK_TYPE_REBALANCE",
    priority:    str   = "PRIORITY_URGENT",
    signal_id:   str   = "sig-morpho-util-001",
    protocol:    str   = "Morpho",
    pool_id:     str   = "0xBEEF01735c132Ada46AA9aA4c54623cAA92A64CB",
    position_usd: float = 4000.0,
    confidence:  float = 0.90,
    use_vote:    bool  = False,
) -> dict:
    if use_vote:
        instructions = {
            "vote": {
                "proposal_type":     "REBALANCE_VOTE",
                "quorum_required":   0.51,
                "voting_window_hrs": 24,
            }
        }
        task_type = "TASK_TYPE_VOTE_PROPOSAL"
        priority  = "PRIORITY_HIGH"
    else:
        instructions = {
            "rebalance": {
                "action":           "EXIT_AND_REDEPLOY",
                "exit_pct":         100,
                "max_slippage_bps": 50,
                "use_aggregator":   True,
            }
        }

    return {
        "task_id":            task_id or str(uuid.uuid4()),
        "task_type":          task_type,
        "priority":           priority,
        "validator_id":       "pf1val_operator_001",
        "source_signal_id":   signal_id,
        "protocol":           protocol,
        "pool_id":            pool_id,
        "position_usd":       position_usd,
        "confidence":         confidence,
        "rationale":          (
            f"CRITICAL UTILIZATION_SPIKE on {protocol}. "
            "Position within auto-rebalance limit. Automated exit warranted."
        ),
        "recommended_action": "EXIT_AND_REDEPLOY to highest-APY safe venue.",
        "instructions":       instructions,
        "created_at":         int(time.time()),
        "ttl_seconds":        300,
        "metadata":           {"schema_version": "pf-task-v1"},
    }


# ─────────────────────────────────────────────────────────────────────────────
# COMPILED MODE FACTORIES  (used when generated stubs are present)
# ─────────────────────────────────────────────────────────────────────────────

def _compiled_validator_health(data: dict):
    """
    [INTEGRATION STUB]
    Populate a real ValidatorHealth proto from the mock dict.
    Uncomment and extend once protoc stubs are generated.

    from generated.validator_health_pb2 import (
        ValidatorHealth, ConsensusMetrics, PeerInfo, NodeStatus, SignalSeverity
    )
    msg = ValidatorHealth(
        node_id    = data["node_id"],
        moniker    = data["moniker"],
        network    = data["network"],
        version    = data["version"],
        status     = NodeStatus.Value(data["status"]),
        severity   = SignalSeverity.Value(data["severity"]),
        uptime_pct = data["uptime_pct"],
        latency_ms = data["latency_ms"],
        sampled_at = data["sampled_at"],
    )
    c = data["consensus"]
    msg.consensus.CopyFrom(ConsensusMetrics(
        participation_pct = c["participation_pct"],
        last_vote_height  = c["last_vote_height"],
        current_height    = c["current_height"],
        missed_blocks     = c["missed_blocks"],
        total_blocks      = c["total_blocks"],
        voting_power      = c["voting_power"],
    ))
    for p in data["peers"]:
        msg.peers.add(peer_id=p["peer_id"], address=p["address"], latency_ms=p["latency_ms"])
    msg.labels.update(data["labels"])
    return msg
    """
    return data   # mock passthrough


# ─────────────────────────────────────────────────────────────────────────────
# ASSERTION HELPERS
# ─────────────────────────────────────────────────────────────────────────────

_PASS = 0
_FAIL = 0


def _assert(condition: bool, description: str) -> None:
    global _PASS, _FAIL
    if condition:
        print(f"  ✓  {description}")
        _PASS += 1
    else:
        print(f"  ✗  FAIL: {description}")
        _FAIL += 1


def _section(title: str) -> None:
    print(f"\n{'─'*60}")
    print(f"  {title}")
    print(f"{'─'*60}")


# ─────────────────────────────────────────────────────────────────────────────
# TESTS
# ─────────────────────────────────────────────────────────────────────────────

def test_validator_health_translation(emit_json: bool = False) -> dict:
    _section("TEST 1 — ValidatorHealth (DEGRADED node)")

    mock = _mock_validator_health()
    src  = _compiled_validator_health(mock) if COMPILED_MODE else mock
    raw  = translate_message(MessageType.VALIDATOR_HEALTH, src, pretty_print=True)
    out  = json.loads(raw)

    _assert(out["schema_version"] == "pf-validator-signal-v1",
            "schema_version == pf-validator-signal-v1")
    _assert(out["message_type"] == "ValidatorHealth",
            "message_type == ValidatorHealth")
    _assert(out["severity"] == "WARNING",
            "severity normalised to short form (WARNING)")
    _assert(out["status"] == "NODE_STATUS_DEGRADED",
            "status preserved as full enum name")
    _assert(out["latency_ms"] == 412.7,
            "latency_ms round-tripped correctly")
    _assert(out["consensus"]["miss_rate_pct"] == 8.0,
            "miss_rate_pct derived correctly (8/100 = 8.0%)")
    _assert(out["consensus"]["voting_power"] == 1_100_000,
            "voting_power preserved")
    _assert(len(out["peers"]) == 2,
            "repeated peers list translated (2 entries)")
    _assert(out["labels"]["region"] == "us-east-1",
            "map<string,string> labels translated")
    _assert(out["_source"] in ("protobuf", "mock_dict"),
            "_source field present")

    if emit_json:
        print(raw)
    return out


def test_yield_signal_translation(emit_json: bool = False) -> dict:
    _section("TEST 2 — YieldSignal (CRITICAL utilization spike)")

    mock = _mock_yield_signal()
    raw  = translate_message(MessageType.YIELD_SIGNAL, mock, pretty_print=True)
    out  = json.loads(raw)

    _assert(out["schema_version"] == "pf-signal-v1",
            "schema_version == pf-signal-v1")
    _assert(out["signal_type"] == "UTILIZATION_SPIKE",
            "signal_type prefix stripped to short form")
    _assert(out["severity"] == "CRITICAL",
            "severity normalised to CRITICAL")
    _assert(out["protocol"] == "Morpho",
            "protocol string preserved")
    _assert(out["position_usd"] == 4000.0,
            "position_usd round-tripped")
    _assert(out["metric_name"] == "utilization_ratio",
            "nested breach.metric_name flattened to top-level")
    _assert(out["current_value"] == 0.93,
            "nested breach.current_value flattened")
    _assert(out["drift_pct"] == 55.0,
            "breach.drift_pct flattened")
    _assert(out["is_stale_data"] is False,
            "bool is_stale_data preserved as Python bool")
    _assert(out["metadata"]["source"] == "yield_sentinel",
            "map<string,string> metadata translated")

    if emit_json:
        print(raw)
    return out


def test_task_payload_rebalance(emit_json: bool = False) -> dict:
    _section("TEST 3 — TaskPayload (REBALANCE_TASK / URGENT)")

    mock = _mock_task_payload()
    raw  = translate_message(MessageType.TASK_PAYLOAD, mock, pretty_print=True)
    out  = json.loads(raw)

    _assert(out["schema_version"] == "pf-task-v1",
            "schema_version == pf-task-v1")
    _assert(out["task_type"] == "REBALANCE_TASK",
            "task_type prefix stripped to REBALANCE_TASK")
    _assert(out["priority"] == "URGENT",
            "priority normalised to URGENT")
    _assert(out["instructions"]["type"] == "rebalance",
            "oneof instructions resolved to rebalance variant")
    _assert(out["instructions"]["exit_pct"] == 100,
            "rebalance.exit_pct present and correct")
    _assert(out["instructions"]["use_aggregator"] is True,
            "rebalance.use_aggregator is Python bool True")
    _assert(out["confidence"] == 0.9,
            "confidence float preserved")
    _assert(out["ttl_seconds"] == 300,
            "ttl_seconds preserved")

    if emit_json:
        print(raw)
    return out


def test_task_payload_vote(emit_json: bool = False) -> dict:
    _section("TEST 4 — TaskPayload (VOTE_PROPOSAL / HIGH)")

    mock = _mock_task_payload(use_vote=True)
    raw  = translate_message(MessageType.TASK_PAYLOAD, mock, pretty_print=True)
    out  = json.loads(raw)

    _assert(out["task_type"] == "VOTE_PROPOSAL",
            "task_type == VOTE_PROPOSAL")
    _assert(out["priority"] == "HIGH",
            "priority == HIGH")
    _assert(out["instructions"]["type"] == "vote",
            "oneof resolved to vote variant")
    _assert(out["instructions"]["quorum_required"] == 0.51,
            "vote.quorum_required preserved")
    _assert(out["instructions"]["voting_window_hrs"] == 24,
            "vote.voting_window_hrs preserved")

    if emit_json:
        print(raw)
    return out


def test_stale_signal_flag(emit_json: bool = False) -> None:
    _section("TEST 5 — is_stale_data flag passthrough")

    mock = _mock_yield_signal(stale=True)
    raw  = translate_message(MessageType.YIELD_SIGNAL, mock, pretty_print=False)
    out  = json.loads(raw)
    _assert(out["is_stale_data"] is True,
            "is_stale_data=True passes through correctly")


def test_unknown_message_type() -> None:
    _section("TEST 6 — Unknown MessageType raises ValueError")

    try:
        translate_message("NonExistentType", {})
        _assert(False, "should have raised ValueError")
    except ValueError:
        _assert(True, "ValueError raised for unregistered MessageType")


def test_timestamp_conversion() -> None:
    _section("TEST 7 — Unix timestamp → ISO-8601 conversion")

    mock = _mock_validator_health()
    mock["sampled_at"] = 1_700_000_000   # 2023-11-14T22:13:20Z
    raw = translate_message(MessageType.VALIDATOR_HEALTH, mock)
    out = json.loads(raw)
    _assert(out["sampled_at"].startswith("2023-11-14"),
            f"timestamp 1700000000 → {out['sampled_at']}")
    _assert(out["sampled_at"].endswith("Z"),
            "timestamp ends with Z (UTC)")


# ─────────────────────────────────────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    emit = "--json" in sys.argv

    print(f"\n{'═'*60}")
    print(f"  Post Fiat pb_translator — Test Suite")
    print(f"  Mode: {'COMPILED' if COMPILED_MODE else 'MOCK (dict)'}")
    print(f"{'═'*60}")

    test_validator_health_translation(emit_json=emit)
    test_yield_signal_translation(emit_json=emit)
    test_task_payload_rebalance(emit_json=emit)
    test_task_payload_vote(emit_json=emit)
    test_stale_signal_flag()
    test_unknown_message_type()
    test_timestamp_conversion()

    print(f"\n{'═'*60}")
    print(f"  Results: {_PASS} passed  |  {_FAIL} failed")
    print(f"{'═'*60}\n")

    sys.exit(0 if _FAIL == 0 else 1)
