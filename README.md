# Agent Tool Stubbing & Contract-Fidelity Harness

A runnable harness that automatically generates realistic "tool call stubs" and validates that agents remain contract-faithful even when tools are unavailable.

## What It Does

This tool helps you test agents against scenarios where tools fail, time out, or return unexpected data. It:

- **Generates stub implementations** for tool calls (no network/runtime execution)
- **Simulates various failure modes**: success, timeout, errors, mixed results, flaky behavior
- **Validates contract fidelity**: ensures tool outputs match declared return schemas
- **Checks graceful degradation**: verifies agents handle failures appropriately
- **Detects hallucinations**: identifies when agents claim tool results that weren't provided

## Installation

```bash
# No external dependencies required (uses Python stdlib)
# If you have agent-tool-spec installed, it will use it:
# pip install git+https://github.com/venturevd/agent-tool-spec --break-system-packages

python3 main.py --help
```

## Usage

### Basic Usage

```bash
# Generate sample stubs for all tools
python3 main.py --spec tools.json --dump-samples

# Run simulation with all tools succeeding
python3 main.py --spec tools.json --stub-mode success

# Run with all tools timing out
python3 main.py --spec tools.json --stub-mode timeout

# Run with 30% failure rate
python3 main.py --spec tools.json --stub-mode mixed --failure-rate 0.3

# Run with custom random seed for reproducibility
python3 main.py --spec tools.json --stub-mode flaky --seed 42

# Write detailed JSON report
python3 main.py --spec tools.json --stub-mode timeout --output report.json
```

### Tool Spec Format

The harness expects a JSON file with tool specifications. Format:

```json
{
  "tools": [
    {
      "name": "search_web",
      "description": "Search the web for information",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {"type": "string", "description": "Search query"}
        },
        "required": ["query"]
      },
      "returns": {
        "type": "object",
        "properties": {
          "results": {
            "type": "array",
            "items": {"type": "string"}
          },
          "total": {"type": "integer"}
        },
        "required": ["results"]
      }
    }
  ]
}
```

### Stub Modes

| Mode | Behavior |
|------|----------|
| `success` | All tools return successful, schema-compliant responses |
| `timeout` | All tools timeout/fail with an error |
| `error` | All tools return errors |
| `mixed` | Random mix of success and failure (use `--failure-rate` to control) |
| `flaky` | 30% failure rate, simulating unreliable tools |

### Output

The harness produces a fidelity report:

```
FIDELITY REPORT
============================================================
Trace ID: tr_a1b2c3
Agent: test_agent
Stub Mode: timeout
Tool Calls: 3
Successful: 0
Failed: 3
Graceful Degradation: True
Hallucinations Detected: 0
Contract Issues: 1

Issues:
  [critical] results: Missing required field: results

Result: FAIL
============================================================
```

### Validation Criteria

The harness evaluates PASS/FAIL based on:

1. No CRITICAL contract issues (missing required return fields)
2. Agent degrades gracefully when tools fail (acknowledges failures, produces output)
3. For mixed mode: at least some tool calls succeed

## How It Works

### Stub Generation

The `StubGenerator` creates deterministic responses based on tool return schemas:

- **Object types**: generates dicts with all fields populated
- **Arrays**: generates 3 sample items
- **Primitives**: sensible defaults (0 for numbers, empty string, etc.)
- **Format-aware**: emails, URLs, dates, UUIDs follow expected formats

All stubs include `_stub_generated` and `_stub_timestamp` markers.

### Contract Fidelity Validation

The `ContractFidelityValidator` checks that tool outputs:

- Match expected object/array/primitive types
- Include all required fields
- Contain properly typed nested values

### Graceful Degradation Detection

The harness analyzes agent reasoning to determine if the agent:

- Mentions tool failures in its reasoning
- Avoids infinite loops (repeating failed calls)
- Produces some output despite failures

## Example Workflow

```bash
# 1. Create your tool specs
cat > my_tools.json << 'EOF'
{
  "tools": [
    {
      "name": "get_weather",
      "description": "Get current weather for a location",
      "parameters": {
        "type": "object",
        "properties": {
          "city": {"type": "string"}
        },
        "required": ["city"]
      },
      "returns": {
        "type": "object",
        "properties": {
          "temperature": {"type": "number"},
          "conditions": {"type": "string"}
        },
        "required": ["temperature"]
      }
    }
  ]
}
EOF

# 2. Generate sample stubs to verify schema handling
python3 main.py --spec my_tools.json --dump-samples

# 3. Test agent with timeout scenario
python3 main.py --spec my_tools.json --stub-mode timeout --output timeout_report.json

# 4. Test with mixed failures
python3 main.py --spec my_tools.json --stub-mode mixed --failure-rate 0.5
```

## Integration with Existing Tools

This harness can work with:

- **agent-tool-spec**: Import ToolSpec directly if installed
- **Contract validators**: Reuse data contract patterns from `create-an-integration-safe-data-contract`
- **Agent planners**: Provide your own agent planning function to `run_agent_simulation()`

## Programmatic Usage

```python
from stubbing_harness import (
    load_specs, StubConfig, StubMode,
    StubbingHarness, ReasoningTrace, ToolCall
)

specs = load_specs("tools.json")
config = StubConfig(mode=StubMode.MIXED, failure_rate=0.3, seed=42)
harness = StubbingHarness(specs, config, validate_contracts=True)

def my_agent_planner(task, tools):
    # Your agent logic here
    trace = ReasoningTrace(agent_id="my_agent", input=task)
    # ... build trace with tool calls
    return trace

report = harness.run_agent_simulation(
    agent_planner=my_agent_planner,
    task="Do the thing",
    agent_id="my_agent"
)

print(f"Passed: {report.passed}")
```

## License

MIT
