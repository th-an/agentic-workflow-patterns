# Test Data — All Calls Processed by Model & Tool (Exercise-4)

> Generated `Exercise-4/TEST_DATA_ALL_CALLS.json` — **2000 records** from `Exercise-4/agent.py:37` `dispatch_tool` (PreToolUse → impl → PostToolUse). Each record: `tool`/`input`/`preToolUse_decision`/`executed`/`raw_tool_output`/`normalised_output`/`model_sees_tool_result`. Blocked `_executed:false` never reached impl. Seed `1337` deterministic. Full table: `Exercise-4/TEST_DATA_FULL.md` (2,000 rows).

## Summary — 2000 records

- **Normalisation 800**: `tool_a_lookup 267` + `tool_b_lookup 267` + `tool_c_lookup 266` — varied IDs `C-*/ORD-*/SHP-*`; raw `1710504000`/`200` and `15/03/2024`/`S` → model sees `2024-03-15T12:00:00Z`/`active`/`shipped` (`hooks.py:handle_post_tool_use` `STATUS_MAP`/`DD_MM_YYYY_RE`)
- **Threshold 600**: `process_refund` amounts `1–1000` — `>500` blocked `ESC-` (`_executed:false`), `≤500` allowed `refunded`
- **AML workflow 600**: 150 cycles × (`transfer blocked` without AML → `aml_check pass` (PostToolUse records `is_aml_verified`) → `2× transfer allowed` `transferred`)

Counts: {'tool_a_lookup': 267, 'tool_b_lookup': 267, 'tool_c_lookup': 266, 'process_refund': 600, 'transfer_funds': 450, 'aml_check': 150}
ISO normalised where applicable: 950/950

## Sample — first 10 (full 2,000 in `TEST_DATA_FULL.md` → `cat TEST_DATA_FULL.md` or `TEST_DATA_ALL_CALLS.json`)

| # | tool | input | Pre | executed | raw → model |
| 1 | `tool_a_lookup` | `{"customer_id": "C-8738"}` | allow | True | 1710504000/200 | 2024-03-15T12:00:00Z/active |
| 2 | `tool_b_lookup` | `{"order_id": "ORD-2998"}` | allow | True | 2024-03-15T12:00:00Z/active | 2024-03-15T12:00:00Z/active |
| 3 | `tool_c_lookup` | `{"shipment_id": "SHP-4678"}` | allow | True | 15/03/2024/S | 2024-03-15T12:00:00Z/shipped |
| 4 | `tool_a_lookup` | `{"customer_id": "C-9598"}` | allow | True | 1710504000/200 | 2024-03-15T12:00:00Z/active |
| 5 | `tool_b_lookup` | `{"order_id": "ORD-1358"}` | allow | True | 2024-03-15T12:00:00Z/active | 2024-03-15T12:00:00Z/active |
| 6 | `tool_c_lookup` | `{"shipment_id": "SHP-2727"}` | allow | True | 15/03/2024/S | 2024-03-15T12:00:00Z/shipped |
| 7 | `tool_a_lookup` | `{"customer_id": "C-6287"}` | allow | True | 1710504000/200 | 2024-03-15T12:00:00Z/active |
| 8 | `tool_b_lookup` | `{"order_id": "ORD-2948"}` | allow | True | 2024-03-15T12:00:00Z/active | 2024-03-15T12:00:00Z/active |
| 9 | `tool_c_lookup` | `{"shipment_id": "SHP-2521"}` | allow | True | 15/03/2024/S | 2024-03-15T12:00:00Z/shipped |
| 10 | `tool_a_lookup` | `{"customer_id": "C-6416"}` | allow | True | 1710504000/200 | 2024-03-15T12:00:00Z/active |

## Full data

- `Exercise-4/TEST_DATA_ALL_CALLS.json` — 2000 JSON array (pretty)
- `Exercise-4/TEST_DATA_ALL_CALLS.ndjson` — 2000 NDJSON lines (streaming)
- Live model trace (Messages API `claude-haiku-4-5-20251001`) — see `python Exercise-4/agent.py --live` (normalised before `tool_result`, threshold `750→BLOCKED`, transfer after `aml_check→allowed`)

## Hook invariants

- PostToolUse `updatedToolOutput` after execution, before model — only correct for normalisation
- PreToolUse `decision:block` before impl — only correct for policy; blocked `_executed:false` proves no side effects
- Session `gate.py:SessionState is_aml_verified()` set by PostToolUse on `aml_check:pass`
