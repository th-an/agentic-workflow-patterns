"""
Multi-Tool Agent Loop - Claude Certified Foundations
Covers all 6 exam steps with correct stop_reason lifecycle
"""
import os
import anthropic

# === STEP 1: Tool Implementations ===
def calculator(expression: str) -> str:
    """Evaluate math expression."""
    try:
        result = eval(expression, {"__builtins__": {}}, {})
        return str(result)
    except Exception as e:
        return f"Error evaluating '{expression}': {e}"

def web_search(query: str) -> str:
    """Stub - returns mock results."""
    mock_db = {
        "population of france": "France population is ~68 million (2024)",
        "price of bitcoin": "Bitcoin price is ~$67,000",
        "default": f"Mock search results for '{query}'"
    }
    q = query.lower()
    for k in mock_db:
        if k in q:
            return mock_db[k]
    return mock_db["default"]

# === STEP 1: Tool Definitions (JSON Schema) ===
TOOLS = [
    {
        "name": "calculator",
        "description": "Evaluate a mathematical expression and return the result. Use for arithmetic, percentages, calculations.",
        "input_schema": {
            "type": "object",
            "properties": {
                "expression": {
                    "type": "string",
                    "description": "The mathematical expression to evaluate, e.g. '68 * 0.15' or '(100 + 50) / 2'"
                }
            },
            "required": ["expression"]
        }
    },
    {
        "name": "web_search",
        "description": "Search the web for information. Returns mock results in this stub. Use to look up facts, prices, populations, etc.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The search query, e.g. 'population of France 2024'"
                }
            },
            "required": ["query"]
        }
    }
]

# === STEP 6: Safety cap (fallback only, NOT primary stop) ===
MAX_ITERATIONS = 20

# === STEPS 2,3,4: Agentic Loop with stop_reason handling ===
def run_agent_loop(user_prompt: str, client: anthropic.Anthropic, max_iterations: int = MAX_ITERATIONS):
    """
    Lifecycle:
    1. Send messages to Claude
    2. Inspect response.stop_reason (authoritative)
    3. If tool_use -> execute tool, append tool_result, continue
    4. If end_turn -> extract final text and return
    """
    messages = [{"role": "user", "content": user_prompt}]

    # STEP 2: while loop + client.messages.create + stop_reason check
    for iteration in range(max_iterations):
        print(f"\n--- Iteration {iteration+1} ---")
        response = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=1024,
            tools=TOOLS,
            messages=messages
        )
        print(f"stop_reason: {response.stop_reason}")
        print(f"content types: {[b.type for b in response.content]}")

        # STEP 3: Handle tool_use
        if response.stop_reason == "tool_use":
            # Append assistant response (with tool_use blocks) to history
            messages.append({"role": "assistant", "content": response.content})
            # Extract and execute each tool_use block
            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    print(f"  -> Claude requested tool: {block.name} with {block.input}")
                    if block.name == "calculator":
                        result = calculator(**block.input)
                    elif block.name == "web_search":
                        result = web_search(**block.input)
                    else:
                        result = f"Unknown tool: {block.name}"
                    print(f"  <- Tool result: {result}")
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": result
                    })
            # Append tool results as USER message
            messages.append({"role": "user", "content": tool_results})

        # STEP 4: Handle end_turn
        elif response.stop_reason == "end_turn":
            final_text = "".join(b.text for b in response.content if b.type == "text")
            print(f"\n[END_TURN] Final answer: {final_text}")
            return final_text

        else:
            print(f"Unexpected stop_reason: {response.stop_reason}")
            break

    # STEP 6: Warning if cap triggered (should never happen normally)
    print(f"\n[WARNING] Hit MAX_ITERATIONS ({max_iterations}) without end_turn. Safety cap triggered!")
    return None

if __name__ == "__main__":
    # Verify Step 1
    print("TOOLS registered:", [t["name"] for t in TOOLS])
    if not os.getenv("ANTHROPIC_API_KEY"):
        print("Set API key: source ~/.zshrc && export ANTHROPIC_API_KEY=...")
        print("Mock flow for Step 5: search -> calculate -> end_turn")
    else:
        client = anthropic.Anthropic()
        # STEP 5: Test sequential multi-tool prompt (requires 2 tool calls before end_turn)
        test_prompt = "Search for the population of France, then calculate 15% of that population."
        print(f"\n=== Testing sequential prompt: {test_prompt} ===")
        result = run_agent_loop(test_prompt, client)
        print(f"\nFinal result: {result}")
