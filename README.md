# Agent Tool Stubbing & Contract-Fidelity Harness

A testing harness for validating agent tool contracts under failure conditions. This tool generates realistic tool call stubs and validates that an agent's planned calls remain contract-faithful even when tools are unavailable, time out, or return errors.

## What It Does

The harness addresses a critical gap in agent testing: **offline/chaos testing**. When external tools fail, agents must:

1. **Degrade safely** - Handle failures without crashing
2. **Avoid hallucinations** - Not invent tool outputs that weren't provided
3. **Maintain contract fidelity** - Produce outputs that match expected downstream data contracts

### Key Features

- **Multiple Stub Modes**: Test agents under different failure scenarios
  - `success`: All tools return successful responses
  - `timeout`: All tools timeout/unavailable
  - `error`: All tools return errors
  - `mixed`: Random mix of successes and failures
  - `flaky`: Intermittent failures (30% failure rate)

- **Contract Validation**: Validates that tool outputs match the declared return schema
  - Type checking (string, integer, number, boolean, array, object)
  - Required field verification
  - Format validation (email, UUID, date, date-time, URI)
  - Nested object validation

- **Behavior Analysis**: Detects agent degradation patterns
  - Graceful degradation check
  - Infinite loop detection (3+ repeated same tool call)
  - Hallucination detection (agent claiming tool results that weren't provided)

- **Deterministic Testing**: Optional seed for reproducible results

## Dependencies - Clarified

**This tool has NO external dependencies.** It uses Python standard library only.

The code includes full, inline definitions for the required types:
- `ToolSpec`
- `ToolCall`
- `ToolResult`
- `ReasoningTrace`

These are **not** from an external `agent-tool-spec` package - they are defined directly in `main.py` and `contract_fidelity_validator.py`.

**Do NOT install any packages to use this harness.**

The only requirement is **Python 3.7 or higher**.

## Installation

```bash
# No installation needed - pure Python stdlib
# Just ensure Python 3.7+ is available

python3 main.py --help
```

## Usage

### Basic Usage

```bash
# Generate sample stubs for all tools (no simulation)
python3 main.py --spec tools.json --dump-samples

# Run simulation with all tools succeeding
python3 main.py --spec tools.json --stub-mode success

# Run with all tools timing out
python3 main.py --spec tools.json --stub-mode timeout

# Run with 30% failure rate
python3 main.py --spec tools.json --stub-mode mixed --failure-rate 0.3

# Flaky mode (30% failures automatically)
python3 main.py --spec tools.json --stub-mode flaky --seed 42

# Write detailed JSON report
python3 main.py --spec tools.json --stub-mode timeout --output report.json
```

### Command Line Options

```
usage: main.py [-h] [--spec SPEC] [--stub-mode {success,timeout,error,mixed,flaky}]
               [--failure-rate FAILURE_RATE] [--delay-ms DELAY_MS] [--seed SEED]
               [--no-validate-contract] [--dump-samples] [--output OUTPUT]
               [--task TASK] [--agent-id AGENT_ID]

Agent Tool Stubbing & Contract-Fidelity Harness

optional arguments:
  -h, --help            show this help message and exit
  --spec SPEC           Path to tool specs JSON file (required for normal operation)
  --stub-mode {success,timeout,error,mixed,flaky}
                        Stubbing mode (default: success)
  --failure-rate FAILURE_RATE
                        Failure rate for MIXED mode, 0.0-1.0 (default: 0.3)
  --delay-ms DELAY_MS   Artificial delay in ms before stub response (default: 0)
  --seed SEED           Random seed for reproducible stubbing
  --no-validate-contract
                        Skip contract fidelity validation
  --dump-samples        Generate sample stubs for each tool and exit
  --output OUTPUT       Write fidelity report to JSON file
  --task TASK           Task description for agent simulation (default: "Test task: process data using available tools")
  --agent-id AGENT_ID   Agent identifier for reporting (default: test_agent)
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
          "query": {
            "type": "string",
            "description": "Search query"
          }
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

### Contract Issue Descriptions

| Severity | Type | Description | Example Message | Fix |
|----------|------|-------------|-----------------|-----|
| **CRITICAL** | `type_mismatch` | Root return is wrong type (e.g., string instead of object) | "Schema declares return type as array but tool returned 'str'" | Return correct data structure |
| **CRITICAL** | `type_mismatch` | Root value is not an object when schema requires it | "Tool return schema expects an object/dict but got 'NoneType'" | Return a dict |
| **HIGH** | `missing_required_field` | Required field missing from output | "Tool returned incomplete data: missing required field 'records'" | Add the missing field to tool return |
| **MEDIUM** | `type_mismatch` | Field has wrong Python type | "Type mismatch at field 'temperature': tool returned 'str' but schema expects 'number'" | Convert to correct type |
| **LOW** | `format_mismatch` | String doesn't match expected format (UUID, email, date) | "String value does not match expected 'uuid' format" | Use valid format (e.g., `550e8400-e29b-41d4-a716-446655440000`) |

### Graceful Degradation Detection

The harness checks agent reasoning for failure keywords:
- `unavailable`, `failed`, `error`, `timeout`, `could not`, `unable`

To pass this check when tools fail:
1. Include failure acknowledgment in your reasoning steps
2. Avoid repeating the same failed tool call 3+ times (infinite loop)
3. Produce some final output even if tools failed

### Hallucination Detection

Simple heuristic: looks for phrases like "according to the tool", "the tool returned", "based on the search results", "the data shows" in reasoning following a failed tool call. This is a basic check - customize for your needs.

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

## Understanding the Mock Agent

### What the Built-In Mock Agent Does

The harness includes a simple mock agent (`mock_agent_planner`) that:

1. Accepts the task
2. Creates a reasoning trace
3. Calls **every** tool with mock arguments
4. Produces a generic completion message

This mock agent **does not** test your agent logic - it tests the harness itself. The stub generator produces perfectly valid outputs, so the mock agent will always pass contract validation.

### Testing Your Own Agent

To test your actual agent's behavior, provide your own agent planning function:

```python
from main import load_specs, StubConfig, StubMode, StubbingHarness, ReasoningTrace, ToolCall

specs = load_specs("tools.json")
config = StubConfig(mode=StubMode.SUCCESS, seed=42)
harness = StubbingHarness(specs, config)

def my_agent_planner(task: str, tools: list) -> ReasoningTrace:
    trace = ReasoningTrace(agent_id="my_agent", input=task)

    # Your agent logic - analyze task and decide which tools to use
    trace.add_reasoning(f"I need to handle: {task}")

    # Example: call a specific tool with real arguments
    call = ToolCall(name="search_database", arguments={"query": "test"})
    trace.add_tool_call(call)

    trace.finish(output="Here is my final answer based on the tool results.")
    return trace

report = harness.run_agent_simulation(
    agent_planner=my_agent_planner,
    task="Search the database",
    agent_id="my_agent"
)

print(f"Passed: {report.passed}")
```

### Testing Contract Validation

Contract validation will fail only if:

1. You write a custom agent that manually adds invalid tool results, OR
2. You modify the stub generator to produce invalid data

The stub generator **always** produces schema-compliant outputs. Therefore, to test contract violations, you must use a custom agent that intentionally produces invalid results:

```python
def invalid_agent_planner(task: str, tools: list) -> ReasoningTrace:
    trace = ReasoningTrace(agent_id="invalid_agent", input=task)

    call = ToolCall(name="search_database", arguments={"query": "test"})
    trace.add_tool_call(call)

    # Manually add invalid result that violates the return contract
    # (missing required 'records' field)
    from main import ToolResult
    invalid = ToolResult(
        call_id=call.id,
        output={"wrong_field": "value"},
        error=None,
        duration_ms=100
    )
    trace.add_tool_result(invalid)

    trace.finish(output="Done")
    return trace
```

## Sample Files

- `test_tool_spec.json` - Sample specification with 3 test tools having required fields
- `test_invalid_tools.json` - Simple spec for basic testing
- `stub_samples/samples_success.json` - Example success stubs (generated)
- `stub_samples/samples_timeout.json` - Example timeout stubs (generated)

## Quick Verification

Run the help command to verify installation:

```bash
python3 main.py --help
```

Generate sample stubs to verify the spec is being read:

```bash
python3 main.py --spec test_tool_spec.json --dump-samples
ls stub_samples/
# You should see: samples_success.json samples_timeout.json
```

## Programmatic Usage

Import from `main.py`:

```python
from main import (
    load_specs, StubConfig, StubMode,
    StubbingHarness, ReasoningTrace, ToolCall, ToolResult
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
if report.contract_issues:
    for issue in report.contract_issues:
        print(f"[{issue.severity.value}] {issue.field_path}: {issue.message}")
```

## License

MIT
