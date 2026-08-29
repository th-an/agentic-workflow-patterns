# CCAR-F-Exercises - Claude Certified Foundations

Multi-Tool Agent Loop (45 min exercise) — demonstrates the agentic loop lifecycle with Claude Messages API.

## What you'll learn
- Agentic loop lifecycle with Messages API
- Why `stop_reason` is the authoritative signal for loop control
- Handle `tool_use` and `end_turn` correctly
- Append tool results to conversation history for multi-turn execution
- Safety iteration caps vs primary stopping mechanisms

## Exercise Structure
- `Exercise-1/agent_loop.py` - Full agent loop with 2 tools (calculator + web_search stub)

## Tools
| Tool | Input | Description |
|------|-------|-------------|
| `calculator` | `expression: string` | Evaluates math expression |
| `web_search` | `query: string` | Stub returning mock results |

## Run
```bash
cd Exercise-1
python3 -m venv venv && source venv/bin/activate
pip install anthropic
export ANTHROPIC_API_KEY="sk-ant-..."
python agent_loop.py
```

Expected flow for `Search for population of France, then calculate 15%`:
```
Iter 1: stop_reason=tool_use -> web_search -> 68 million
Iter 2: stop_reason=tool_use -> calculator -> 10200000.0
Iter 3: stop_reason=end_turn -> final answer
```

## Model
`claude-haiku-4-5-20251001` (current as of 2026-08-29)
