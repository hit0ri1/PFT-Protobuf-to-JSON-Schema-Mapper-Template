# 🔄 Post Fiat — Protobuf ↔ JSON Translation Layer

> Translates Post Fiat L1 Protobuf messages into standardised JSON payloads
> consumable by the Hive Mind Intelligence Layer, Validator Health Dashboard,
> and web tooling.

**Status:** L1 schemas are pending finalisation. The module runs today in
**MOCK MODE** (zero dependencies) using plain dicts that mirror `.proto`
field names. When `protoc`-generated stubs are placed in `generated/`,
the same translator functions operate on real `Message` objects automatically.

---

## File Structure

```
pf-proto-translator/
├── proto/
│   ├── validator_health.proto   ← ValidatorHealth message definition
│   ├── yield_signal.proto       ← YieldSignal message definition
│   └── task_payload.proto       ← TaskPayload message definition
├── generated/                   ← protoc output goes here (gitignored until L1 ships)
│   ├── __init__.py
│   ├── validator_health_pb2.py
│   ├── yield_signal_pb2.py
│   └── task_payload_pb2.py
├── pb_translator.py             ← translation module (this is the core)
├── test_translator.py           ← test suite + mock data generator
└── README.md
```

---

## Architecture

```
  Raw bytes / gRPC stream / mock dict
              │
              ▼
  ┌─────────────────────────────────────────────────────┐
  │                   pb_translator.py                  │
  │                                                     │
  │  FieldAccessor  ──►  get(msg, "field")              │
  │  (proto attr OR dict key, dotted paths supported)   │
  │                                                     │
  │  EnumResolver   ──►  int 3  →  "SEVERITY_CRITICAL"  │
  │                       →  short form  →  "CRITICAL"  │
  │                                                     │
  │  Translator Fn  ──►  translate_validator_health()   │
  │                       translate_yield_signal()      │
  │                       translate_task_payload()      │
  │                                                     │
  │  Registry       ──►  MessageType → Callable         │
  │  (extensible)        register_translator() hook     │
  └──────────────────────────────┬──────────────────────┘
                                 │  JSON string
              ┌──────────────────┼──────────────────┐
              ▼                  ▼                  ▼
        Hive Mind          Validator           Web tools /
        agent              Dashboard           monitoring UI
        (pf-task-v1)       (pf-validator-      (any consumer)
                            signal-v1)
```

---

## Mock Proto Schemas

Three `.proto` files define the expected L1 message shapes:

| File | Message | Key Fields |
|---|---|---|
| `validator_health.proto` | `ValidatorHealth` | uptime, latency, `ConsensusMetrics` sub-msg, repeated `PeerInfo`, map labels |
| `yield_signal.proto` | `YieldSignal` | signal type enum, severity, `ThresholdBreach` sub-msg, position USD, stale flag |
| `task_payload.proto` | `TaskPayload` | task type, priority, oneof `TaskInstructions` (rebalance / vote), confidence, TTL |

All enums follow `PREFIX_VALUE` convention so the translator can strip
prefixes to short form (e.g. `SEVERITY_CRITICAL` → `CRITICAL`) for
downstream JSON consumers.

---

## Output JSON Schemas

### `pf-validator-signal-v1`
```json
{
  "schema_version": "pf-validator-signal-v1",
  "message_type":   "ValidatorHealth",
  "node_id":        "pf1val_c3d4e5f6a1b2",
  "moniker":        "chorus-one",
  "severity":       "WARNING",
  "status":         "NODE_STATUS_DEGRADED",
  "uptime_pct":     95.31,
  "latency_ms":     412.7,
  "consensus": {
    "participation_pct": 82.5,
    "miss_rate_pct":     8.0,
    "voting_power":      1100000
  },
  "peers":      [{ "peer_id": "peer_abc", "latency_ms": 38 }],
  "peer_count": 2,
  "sampled_at": "2025-11-14T09:22:41Z",
  "labels":     { "region": "us-east-1" }
}
```

### `pf-signal-v1`
```json
{
  "schema_version":  "pf-signal-v1",
  "message_type":    "YieldSignal",
  "signal_type":     "UTILIZATION_SPIKE",
  "severity":        "CRITICAL",
  "protocol":        "Morpho",
  "position_usd":    4000.0,
  "metric_name":     "utilization_ratio",
  "current_value":   0.93,
  "threshold_value": 0.90,
  "drift_pct":       55.0,
  "is_stale_data":   false,
  "timestamp":       "2025-11-14T09:22:41Z"
}
```

### `pf-task-v1`
```json
{
  "schema_version": "pf-task-v1",
  "message_type":   "TaskPayload",
  "task_type":      "REBALANCE_TASK",
  "priority":       "URGENT",
  "confidence":     0.90,
  "instructions": {
    "type":             "rebalance",
    "exit_pct":         100,
    "max_slippage_bps": 50,
    "use_aggregator":   true
  },
  "ttl_seconds": 300
}
```

---

## Quick Start

```bash
# MOCK MODE — zero dependencies
python test_translator.py            # run 7 tests, assertion output
python test_translator.py --json     # tests + full JSON payloads printed

# COMPILED MODE — requires protobuf library and protoc
pip install protobuf grpcio-tools

# Compile all three schemas
protoc --python_out=generated/ proto/validator_health.proto
protoc --python_out=generated/ proto/yield_signal.proto
protoc --python_out=generated/ proto/task_payload.proto
touch generated/__init__.py

# Translator auto-detects compiled stubs on import
python test_translator.py
```

---

## Extending with New Message Types

1. Write `proto/your_message.proto`
2. Compile: `protoc --python_out=generated/ proto/your_message.proto`
3. Write a translator function in `pb_translator.py`:

```python
def translate_your_message(msg: Any) -> dict:
    return {
        "schema_version": "pf-your-schema-v1",
        "field_one": get(msg, "field_one", ""),
        "nested":    get(msg, "nested.sub_field", 0),
    }
```

4. Add an entry to `MessageType` enum and register:

```python
class MessageType(str, Enum):
    YOUR_MESSAGE = "YourMessage"   # add this line

# Or at runtime from another module:
from pb_translator import register_translator, MessageType
register_translator(MessageType.YOUR_MESSAGE, translate_your_message)
```

No other files need changing.

---

## Integration Stubs

Search `INTEGRATION STUB` in `pb_translator.py` for the two live integration points:

| Stub | Replaces with |
|---|---|
| gRPC stream block | Actual `channel = grpc.insecure_channel(...)` + service stub |
| Raw bytes block | `msg.ParseFromString(raw_bytes)` from message queue / gossip layer |

---

## Design Decisions

**Why a unified `get()` accessor?**
Proto `Message` objects use attribute access; dicts use key access. A single
`get(msg, "field")` function with dotted-path support means every translator
function works identically in both modes without `isinstance` checks scattered
throughout the code.

**Why strip enum prefixes?**
`SEVERITY_CRITICAL` is unambiguous in a proto descriptor but noisy in JSON
consumed by web tools. The `EnumResolver` + short-form lookup is a one-line
change per enum type and keeps downstream consumers clean.

**Why a registry instead of a class hierarchy?**
Translators are pure functions — no shared state, easy to test in isolation,
and trivially extensible via `register_translator()` from any downstream
package without touching this file.
