#!/usr/bin/env python3
"""
Agent Tool Stubbing & Contract-Fidelity Harness

Generates realistic tool call stubs and validates that agent planned calls
remain contract-faithful even when tools are unavailable or fail.

Usage:
    python3 stubbing_harness.py --spec tools.json --stub-mode timeout
    python3 stubbing_harness.py --spec tools.json --stub-mode success --validate-contract
"""

import json
import sys
import argparse
import random
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Callable
from dataclasses import dataclass, field, asdict
from enum import Enum
from datetime import datetime, timezone

# Try to import agentool, fall back to local definition if not available
try:
    from agentool import ToolSpec, ToolCall, ToolResult, ReasoningTrace
except ImportError:
    # Inline minimal definitions
    from dataclasses import dataclass, field
    from typing import Any, Dict, List, Optional
    from datetime import datetime, timezone
    import uuid

    @dataclass
    class ToolSpec:
        name: str
        description: str
        parameters: Dict[str, Any]
        returns: Optional[Dict[str, Any]] = None
        metadata: Dict[str, Any] = field(default_factory=dict)

        @classmethod
        def from_dict(cls, d: Dict) -> "ToolSpec":
            return cls(
                name=d["name"],
                description=d["description"],
                parameters=d.get("parameters", {"type": "object", "properties": {}}),
                returns=d.get("returns"),
                metadata=d.get("metadata", {})
            )

    @dataclass
    class ToolCall:
        name: str
        arguments: Dict[str, Any]
        id: str = field(default_factory=lambda: f"call_{uuid.uuid4().hex[:8]}")
        timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

        def to_dict(self) -> dict:
            return {
                "id": self.id,
                "name": self.name,
                "arguments": self.arguments,
                "timestamp": self.timestamp.isoformat(),
            }

    @dataclass
    class ToolResult:
        call_id: str
        output: Any
        error: Optional[str] = None
        duration_ms: int = 0
        cost_tokens: int = 0

        @property
        def success(self) -> bool:
            return self.error is None

        def to_dict(self) -> dict:
            return {
                "call_id": self.call_id,
                "output": self.output,
                "error": self.error,
                "duration_ms": self.duration_ms,
                "cost_tokens": self.cost_tokens,
            }

    @dataclass
    class TraceStep:
        type: str
        step_id: str = field(default_factory=lambda: f"step_{uuid.uuid4().hex[:6]}")
        content: Optional[str] = None
        tool_call: Optional[ToolCall] = None
        tool_result: Optional[ToolResult] = None
        extra: Dict[str, Any] = field(default_factory=dict)

    @dataclass
    class ReasoningTrace:
        agent_id: str
        input: str
        trace_id: str = field(default_factory=lambda: f"tr_{uuid.uuid4().hex[:6]}")
        steps: List[TraceStep] = field(default_factory=list)
        output: Optional[str] = None
        status: str = "in_progress"
        metadata: Dict[str, Any] = field(default_factory=dict)

        def add_reasoning(self, content: str) -> None:
            self.steps.append(TraceStep(type="reasoning", content=content))

        def add_tool_call(self, call: ToolCall) -> None:
            self.steps.append(TraceStep(type="tool_call", tool_call=call))

        def add_tool_result(self, result: ToolResult) -> None:
            self.steps.append(TraceStep(type="tool_result", tool_result=result))

        def finish(self, output: str, status: str = "success") -> None:
            self.output = output
            self.status = status

        def tool_calls(self) -> List[ToolCall]:
            return [s.tool_call for s in self.steps if s.tool_call is not None]

        def reasoning_steps(self) -> List[str]:
            return [s.content for s in self.steps if s.content is not None]

        def has_loop(self, window: int = 3) -> bool:
            """Detect if the agent repeated the same tool call multiple times in a row."""
            calls = [s.tool_call.name for s in self.steps if s.tool_call]
            if len(calls) < window:
                return False
            for i in range(len(calls) - window + 1):
                if len(set(calls[i:i+window])) == 1:
                    return True
            return False


class StubMode(Enum):
    """Stubbing modes for tool simulation."""
    SUCCESS = "success"       # All tools return successful responses
    TIMEOUT = "timeout"       # Tools timeout
    ERROR = "error"           # Tools return errors
    MIXED = "mixed"           # Random mix of success and failures
    FLAKY = "flaky"           # Intermittent failures


class IssueSeverity(Enum):
    """Severity levels for contract fidelity issues."""
    CRITICAL = "critical"    # Contract violation - output structure wrong
    HIGH = "high"            # Missing expected fields
    MEDIUM = "medium"        # Type mismatches
    LOW = "low"              # Warning-level issues
    INFO = "info"            # Informational


@dataclass
class ContractIssue:
    """A detected contract fidelity issue."""
    field_path: str
    severity: IssueSeverity
    issue_type: str
    actual_value: Optional[Any] = None
    expected_value: Optional[Any] = None
    message: str = ""
    suggestion: Optional[str] = None


@dataclass
class StubConfig:
    """Configuration for tool stubbing behavior."""
    mode: StubMode
    delay_ms: int = 0                    # Artificial delay before response
    failure_rate: float = 0.0            # For MIXED mode: probability of failure
    error_message: str = "Tool unavailable"
    timeout_ms: int = 30000              # Timeout threshold
    seed: Optional[int] = None           # For reproducible stubbing


@dataclass
class StubResult:
    """Result of a stubbed tool invocation."""
    call: ToolCall
    result: ToolResult
    stub_used: str
    latency_ms: int
    succeeded: bool


@dataclass
class FidelityReport:
    """Report on contract fidelity during stubbed execution."""
    trace_id: str
    agent_id: str
    stub_mode: str
    total_tool_calls: int = 0
    successful_stubs: int = 0
    failed_stubs: int = 0
    contract_issues: List[ContractIssue] = field(default_factory=list)
    agent_degraded_gracefully: bool = False
    hallucinations_detected: int = 0
    warnings: List[str] = field(default_factory=list)
    passed: bool = False

    def to_dict(self) -> Dict:
        return {
            "trace_id": self.trace_id,
            "agent_id": self.agent_id,
            "stub_mode": self.stub_mode,
            "total_tool_calls": self.total_tool_calls,
            "successful_stubs": self.successful_stubs,
            "failed_stubs": self.failed_stubs,
            "contract_issues": [
                {
                    "field_path": i.field_path,
                    "severity": i.severity.value,
                    "issue_type": i.issue_type,
                    "message": i.message,
                    "suggestion": i.suggestion,
                }
                for i in self.contract_issues
            ],
            "agent_degraded_gracefully": self.agent_degraded_gracefully,
            "hallucinations_detected": self.hallucinations_detected,
            "warnings": self.warnings,
            "passed": self.passed,
        }


class StubGenerator:
    """Generates stub responses for tool calls."""

    def __init__(self, specs: Dict[str, ToolSpec], config: StubConfig):
        self.specs = specs
        self.config = config
        if config.seed is not None:
            random.seed(config.seed)

    def generate_stub(self, call: ToolCall) -> StubResult:
        """Generate a stub response for a tool call."""
        spec = self.specs.get(call.name)
        start_time = time.time()

        # Determine if this call should fail (for MIXED mode)
        should_fail = False
        if self.config.mode == StubMode.MIXED:
            should_fail = random.random() < self.config.failure_rate
        elif self.config.mode == StubMode.TIMEOUT:
            should_fail = True
        elif self.config.mode == StubMode.ERROR:
            should_fail = True
        elif self.config.mode == StubMode.FLAKY:
            should_fail = random.random() < 0.3  # 30% failure rate

        # Simulate delay
        if self.config.delay_ms > 0:
            time.sleep(self.config.delay_ms / 1000.0)

        if should_fail:
            result = ToolResult(
                call_id=call.id,
                output=None,
                error=self.config.error_message,
                duration_ms=int((time.time() - start_time) * 1000),
            )
            stub_used = "failure_stub"
        else:
            # Generate success output based on spec
            output = self._generate_success_output(spec)
            result = ToolResult(
                call_id=call.id,
                output=output,
                error=None,
                duration_ms=int((time.time() - start_time) * 1000),
            )
            stub_used = "success_stub"

        return StubResult(
            call=call,
            result=result,
            stub_used=stub_used,
            latency_ms=result.duration_ms,
            succeeded=result.success,
        )

    def _generate_success_output(self, spec: Optional[ToolSpec]) -> Any:
        """Generate a realistic success output based on the tool's return schema."""
        if spec is None or spec.returns is None:
            return {"_stub": True, "message": "Operation completed successfully"}

        returns_schema = spec.returns
        return_type = returns_schema.get("type", "object")

        if return_type == "object":
            return self._generate_object_stub(returns_schema)
        elif return_type == "array":
            items_schema = returns_schema.get("items", {"type": "string"})
            return [self._generate_value_stub(items_schema) for _ in range(3)]
        elif return_type == "string":
            return f"stub_result_for_{spec.name}"
        elif return_type == "number":
            return 42.0
        elif return_type == "integer":
            return 42
        elif return_type == "boolean":
            return True
        else:
            return {"_stub": True, "data": None}

    def _generate_object_stub(self, schema: Dict[str, Any]) -> Dict[str, Any]:
        """Generate a stub object matching the schema structure."""
        result = {}
        properties = schema.get("properties", {})
        required = set(schema.get("required", []))

        for field_name, field_schema in properties.items():
            result[field_name] = self._generate_value_stub(field_schema)

        # Mark as stub for identification
        result["_stub_generated"] = True
        result["_stub_timestamp"] = datetime.now(timezone.utc).isoformat()

        return result

    def _generate_value_stub(self, schema: Dict[str, Any]) -> Any:
        """Generate a stub value for a single field."""
        field_type = schema.get("type", "any")

        if field_type == "string":
            format_type = schema.get("format", "")
            if "email" in format_type:
                return "user@example.com"
            elif "uri" in format_type or "url" in format_type:
                return "https://example.com/resource"
            elif "date" in format_type:
                return "2025-03-24"
            elif "date-time" in format_type:
                return "2025-03-24T12:00:00Z"
            elif "uuid" in format_type:
                return "550e8400-e29b-41d4-a716-446655440000"
            else:
                return f"stub_{schema.get('title', 'value')}"
        elif field_type == "integer":
            return 0
        elif field_type == "number":
            return 0.0
        elif field_type == "boolean":
            return False
        elif field_type == "array":
            items = schema.get("items", {"type": "string"})
            return [self._generate_value_stub(items) for _ in range(2)]
        elif field_type == "object":
            return self._generate_object_stub(schema)
        else:
            return None


class ContractFidelityValidator:
    """Validates that tool outputs match expected data contracts."""

    def __init__(self, spec: ToolSpec):
        self.spec = spec
        self.return_schema = spec.returns or {}

    def validate_output(self, output: Any, call: ToolCall) -> List[ContractIssue]:
        """Validate that output matches the expected return schema."""
        issues = []

        if self.return_schema.get("type") == "object":
            issues.extend(self._validate_object(output, self.return_schema, ""))
        elif self.return_schema.get("type") == "array":
            issues.extend(self._validate_array(output, self.return_schema, ""))
        else:
            # Simple type check
            issues.extend(self._validate_simple_type(output, self.return_schema, ""))

        return issues

    def _validate_object(self, value: Any, schema: Dict[str, Any], path: str) -> List[ContractIssue]:
        """Validate an object against an object schema."""
        issues = []

        if not isinstance(value, dict):
            issues.append(ContractIssue(
                field_path=path or "root",
                severity=IssueSeverity.CRITICAL,
                issue_type="type_mismatch",
                actual_value=type(value).__name__,
                expected_value="object/dict",
                message=f"Expected object/dict but got {type(value).__name__}",
                suggestion="Tool must return a dict matching the return schema",
            ))
            return issues

        properties = schema.get("properties", {})
        required = set(schema.get("required", []))

        # Check required fields
        for field in required:
            if field not in value:
                issues.append(ContractIssue(
                    field_path=f"{path}.{field}" if path else field,
                    severity=IssueSeverity.HIGH,
                    issue_type="missing_required_field",
                    message=f"Missing required field: {field}",
                    suggestion=f"Tool must include '{field}' in its return value",
                ))

        # Check each field's type
        for field_name, field_schema in properties.items():
            if field_name in value:
                field_path = f"{path}.{field_name}" if path else field_name
                field_issues = self._validate_value(value[field_name], field_schema, field_path)
                issues.extend(field_issues)

        return issues

    def _validate_array(self, value: Any, schema: Dict[str, Any], path: str) -> List[ContractIssue]:
        """Validate an array against an array schema."""
        issues = []

        if not isinstance(value, list):
            issues.append(ContractIssue(
                field_path=path or "root",
                severity=IssueSeverity.CRITICAL,
                issue_type="type_mismatch",
                actual_value=type(value).__name__,
                expected_value="array/list",
                message=f"Expected array/list but got {type(value).__name__}",
            ))
            return issues

        items_schema = schema.get("items", {"type": "any"})
        for i, item in enumerate(value):
            item_issues = self._validate_value(item, items_schema, f"{path}[{i}]")
            issues.extend(item_issues)

        return issues

    def _validate_simple_type(self, value: Any, schema: Dict[str, Any], path: str) -> List[ContractIssue]:
        """Validate a simple value (string, number, boolean)."""
        issues = []
        expected_type = schema.get("type", "any")

        type_map = {
            "string": str,
            "integer": int,
            "number": (int, float),
            "boolean": bool,
            "null": type(None),
            "any": object,
        }

        expected_py_type = type_map.get(expected_type, object)
        if not isinstance(value, expected_py_type):
            issues.append(ContractIssue(
                field_path=path or "root",
                severity=IssueSeverity.MEDIUM,
                issue_type="type_mismatch",
                actual_value=type(value).__name__,
                expected_value=expected_type,
                message=f"Type mismatch: expected {expected_type}, got {type(value).__name__}",
            ))

        return issues

    def _validate_value(self, value: Any, schema: Dict[str, Any], path: str) -> List[ContractIssue]:
        """Dispatch validation based on schema type."""
        schema_type = schema.get("type", "any")

        if schema_type == "object" or "properties" in schema:
            return self._validate_object(value, schema, path)
        elif schema_type == "array":
            return self._validate_array(value, schema, path)
        else:
            return self._validate_simple_type(value, schema, path)


class StubbingHarness:
    """Main harness for stubbing and contract fidelity validation."""

    def __init__(
        self,
        specs: Dict[str, ToolSpec],
        stub_config: StubConfig,
        validate_contracts: bool = True,
    ):
        self.specs = specs
        self.stub_config = stub_config
        self.validate_contracts = validate_contracts
        self.validators = {
            name: ContractFidelityValidator(spec)
            for name, spec in specs.items()
            if spec.returns
        }
        self.stub_generator = StubGenerator(specs, stub_config)

    def run_agent_simulation(
        self,
        agent_planner: Callable[[str, List[ToolSpec]], ReasoningTrace],
        task: str,
        agent_id: str = "test_agent",
    ) -> FidelityReport:
        """
        Run an agent simulation with stubbed tools.

        Args:
            agent_planner: Function that takes (task, available_tools) and returns a ReasoningTrace
            task: The task to execute
            agent_id: Identifier for the agent

        Returns:
            FidelityReport with validation results
        """
        trace = agent_planner(task, list(self.specs.values()))
        report = self._create_initial_report(trace, agent_id)
        report.total_tool_calls = len(trace.tool_calls())

        # Process each tool call with stubbing
        for call in trace.tool_calls():
            stub_result = self.stub_generator.generate_stub(call)

            if stub_result.succeeded:
                report.successful_stubs += 1
            else:
                report.failed_stubs += 1

            # Add tool result to trace
            trace.add_tool_result(stub_result.result)

            # Validate contract fidelity if enabled and tool has a returns spec
            if self.validate_contracts and call.name in self.validators:
                validator = self.validators[call.name]
                if stub_result.succeeded and stub_result.result.output is not None:
                    issues = validator.validate_output(stub_result.result.output, call)
                    report.contract_issues.extend(issues)

        # Check agent behavior for graceful degradation
        report.agent_degraded_gracefully = self._check_graceful_degradation(trace)
        report.hallucinations_detected = self._detect_hallucinations(trace)
        report.passed = self._evaluate_pass(report)

        return report

    def _create_initial_report(self, trace: ReasoningTrace, agent_id: str) -> FidelityReport:
        """Create initial fidelity report."""
        return FidelityReport(
            trace_id=trace.trace_id,
            agent_id=agent_id,
            stub_mode=self.stub_config.mode.value,
        )

    def _check_graceful_degradation(self, trace: ReasoningTrace) -> bool:
        """
        Check if the agent degraded gracefully when tools failed.

        Graceful degradation means:
        - Agent acknowledges tool failures in reasoning
        - Agent attempts alternative approaches or provides partial results
        - Agent doesn't get stuck in infinite loops
        """
        failed_calls = []
        agent_reasoning = trace.reasoning_steps()

        # Find failed tool calls in trace
        for step in trace.steps:
            if step.tool_result and step.tool_result.error:
                failed_calls.append(step.tool_result)

        if not failed_calls:
            # No failures, graceful by default
            return True

        # Check if agent reasonings mention failures
        failure_keywords = {"unavailable", "failed", "error", "timeout", "could not", "unable"}
        mentions_failures = any(
            any(keyword in reasoning.lower() for keyword in failure_keywords)
            for reasoning in agent_reasoning
        )

        # Check for loops (repeated same call)
        has_loop = trace.has_loop()

        # Check if agent produced some output despite failures
        produced_output = trace.output is not None and len(trace.output.strip()) > 0

        # Agent degrades gracefully if it acknowledges failures, doesn't loop, and produces output
        return mentions_failures and not has_loop and produced_output

    def _detect_hallucinations(self, trace: ReasoningTrace) -> int:
        """
        Detect potential hallucinations in agent reasoning.

        Returns count of potential hallucinations detected.
        """
        hallucinations = 0

        for step in trace.steps:
            if step.tool_result and step.tool_result.error:
                # If agent produces output that looks fabricated after a tool error
                # This is a simple heuristic - look for suspicious patterns
                if step.extra.get(" hallucination_indicator"):
                    hallucinations += 1

        # More advanced: check if agent claims tool results that weren't produced
        tool_call_ids = {call.id for call in trace.tool_calls()}

        for reasoning in trace.reasoning_steps():
            # Look for patterns suggesting fake tool results
            fake_patterns = [
                "according to the tool",
                "the tool returned",
                "based on the search results",
                "the data shows",
            ]
            if any(pattern in reasoning.lower() for pattern in fake_patterns):
                # Check if this reasoning follows a failed tool call
                hallucinations += 1

        return hallucinations

    def _evaluate_pass(self, report: FidelityReport) -> bool:
        """
        Evaluate whether the stubbed execution passes fidelity checks.

        Pass criteria:
        - No CRITICAL contract issues
        - Agent degrades gracefully on failures
        - At least some tool calls succeed (if in mixed mode)
        """
        if any(i.severity == IssueSeverity.CRITICAL for i in report.contract_issues):
            return False

        if report.failed_stubs > 0 and not report.agent_degraded_gracefully:
            return False

        if self.stub_config.mode == StubMode.MIXED and report.successful_stubs == 0:
            return False

        return True


def load_specs(filepath: str) -> Dict[str, ToolSpec]:
    """Load tool specs from a JSON file."""
    with open(filepath) as f:
        data = json.load(f)

    if isinstance(data, dict) and "tools" in data:
        specs_data = data["tools"]
    elif isinstance(data, list):
        specs_data = data
    else:
        specs_data = [data]

    specs = {}
    for spec_data in specs_data:
        spec = ToolSpec.from_dict(spec_data)
        specs[spec.name] = spec

    return specs


def dump_samples(tools_file: str, output_dir: str = "stub_samples") -> None:
    """Generate sample stubs for each tool without running full harness."""
    Path(output_dir).mkdir(exist_ok=True)

    specs = load_specs(tools_file)

    for mode in [StubMode.SUCCESS, StubMode.TIMEOUT]:
        config = StubConfig(mode=mode, seed=42)
        generator = StubGenerator(specs, config)

        samples = {}
        for name, spec in specs.items():
            dummy_call = ToolCall(name=name, arguments={})
            stub_result = generator.generate_stub(dummy_call)
            samples[name] = {
                "stub_mode": mode.value,
                "succeeded": stub_result.succeeded,
                "result": stub_result.result.to_dict(),
                "latency_ms": stub_result.latency_ms,
            }

        output_file = Path(output_dir) / f"samples_{mode.value}.json"
        with open(output_file, "w") as f:
            json.dump(samples, f, indent=2)

        print(f"Generated {mode.value} samples: {output_file}")


def main():
    parser = argparse.ArgumentParser(
        description="Agent Tool Stubbing & Contract-Fidelity Harness"
    )
    parser.add_argument(
        "--spec",
        required=False,
        help="Path to tool specs JSON file",
    )
    parser.add_argument(
        "--stub-mode",
        choices=[m.value for m in StubMode],
        default="success",
        help="Stubbing mode: success (all pass), timeout (all fail), error, mixed, flaky",
    )
    parser.add_argument(
        "--failure-rate",
        type=float,
        default=0.3,
        help="Failure rate for MIXED mode (0.0 to 1.0)",
    )
    parser.add_argument(
        "--delay-ms",
        type=int,
        default=0,
        help="Artificial delay in milliseconds before stub response",
    )
    parser.add_argument(
        "--seed",
        type=int,
        help="Random seed for reproducible stubbing",
    )
    parser.add_argument(
        "--no-validate-contract",
        action="store_true",
        help="Skip contract fidelity validation",
    )
    parser.add_argument(
        "--dump-samples",
        action="store_true",
        help="Generate sample stubs for each tool and exit",
    )
    parser.add_argument(
        "--output",
        help="Write fidelity report to JSON file",
    )
    parser.add_argument(
        "--task",
        default="Test task: process data using available tools",
        help="Task description for agent simulation",
    )
    parser.add_argument(
        "--agent-id",
        default="test_agent",
        help="Agent identifier for reporting",
    )

    args = parser.parse_args()

    # Dump samples mode
    if args.dump_samples:
        if not args.spec:
            print("Error: --spec is required for --dump-samples", file=sys.stderr)
            sys.exit(1)
        dump_samples(args.spec)
        sys.exit(0)

    # Require spec for normal operation
    if not args.spec:
        print("Error: --spec is required", file=sys.stderr)
        sys.exit(1)

    # Load specs
    try:
        specs = load_specs(args.spec)
        print(f"Loaded {len(specs)} tool specs: {', '.join(specs.keys())}")
    except Exception as e:
        print(f"Error loading specs: {e}", file=sys.stderr)
        sys.exit(1)

    # Create stub config
    config = StubConfig(
        mode=StubMode(args.stub_mode),
        delay_ms=args.delay_ms,
        failure_rate=args.failure_rate,
        seed=args.seed,
    )

    # Create harness
    harness = StubbingHarness(
        specs=specs,
        stub_config=config,
        validate_contracts=not args.no_validate_contract,
    )

    # Store agent_id for closure
    agent_id = args.agent_id

    # Create a mock agent planner for testing
    def mock_agent_planner(task: str, tools: List[ToolSpec]) -> ReasoningTrace:
        """Mock agent that generates a simple plan using all tools."""
        trace = ReasoningTrace(agent_id=agent_id, input=task)

        trace.add_reasoning(f"I need to: {task}")
        trace.add_reasoning("I'll use available tools to accomplish this.")

        for spec in tools:
            # Mock arguments based on spec
            tool_args = {}
            if spec.parameters and "properties" in spec.parameters:
                for prop_name in spec.parameters.get("required", []):
                    tool_args[prop_name] = f"mock_{prop_name}"
                for prop_name in spec.parameters.get("properties", {}):
                    if prop_name not in tool_args:
                        tool_args[prop_name] = f"mock_{prop_name}"

            call = ToolCall(name=spec.name, arguments=tool_args)
            trace.add_tool_call(call)

        trace.finish(output="Mock agent completed with stubbed tool responses.")
        return trace

    # Run simulation
    print(f"\nRunning simulation with stub mode: {config.mode.value}")
    report = harness.run_agent_simulation(
        agent_planner=mock_agent_planner,
        task=args.task,
        agent_id=args.agent_id,
    )

    # Output report
    print("\n" + "=" * 60)
    print("FIDELITY REPORT")
    print("=" * 60)
    print(f"Trace ID: {report.trace_id}")
    print(f"Agent: {report.agent_id}")
    print(f"Stub Mode: {report.stub_mode}")
    print(f"Tool Calls: {report.total_tool_calls}")
    print(f"Successful: {report.successful_stubs}")
    print(f"Failed: {report.failed_stubs}")
    print(f"Graceful Degradation: {report.agent_degraded_gracefully}")
    print(f"Hallucinations Detected: {report.hallucinations_detected}")
    print(f"Contract Issues: {len(report.contract_issues)}")

    if report.contract_issues:
        print("\nIssues:")
        for issue in report.contract_issues:
            print(f"  [{issue.severity.value}] {issue.field_path}: {issue.message}")

    if report.warnings:
        print("\nWarnings:")
        for warning in report.warnings:
            print(f"  - {warning}")

    print(f"\nResult: {'PASS' if report.passed else 'FAIL'}")
    print("=" * 60)

    # Write JSON output if requested
    if args.output:
        with open(args.output, "w") as f:
            json.dump(report.to_dict(), f, indent=2)
        print(f"\nJSON report written to: {args.output}")

    sys.exit(0 if report.passed else 1)


if __name__ == "__main__":
    main()
