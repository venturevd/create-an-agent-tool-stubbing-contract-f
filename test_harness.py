#!/usr/bin/env python3
"""
Basic tests for the Stubbing Harness.

Run: python3 test_harness.py
"""

import sys
import json
from main import (
    load_specs, StubConfig, StubMode, StubGenerator,
    ContractFidelityValidator, StubbingHarness, ToolSpec,
    ToolCall, ToolResult, ReasoningTrace, TraceStep
)

def test_load_specs():
    """Test loading tool specs from JSON."""
    specs = load_specs("test_tools.json")
    assert "search_web" in specs
    assert "get_user_profile" in specs
    print("✓ load_specs works")

def test_stub_generation():
    """Test stub generation for various types."""
    specs = load_specs("test_tools.json")
    config = StubConfig(mode=StubMode.SUCCESS, seed=42)
    generator = StubGenerator(specs, config)

    call_search = ToolCall(name="search_web", arguments={"query": "test"})
    result = generator.generate_stub(call_search)

    assert result.succeeded
    assert result.result.output is not None
    assert "results" in result.result.output
    assert isinstance(result.result.output["results"], list)
    print("✓ Stub generator creates valid outputs")

def test_contract_validation():
    """Test contract fidelity validation."""
    spec = ToolSpec(
        name="search_web",
        description="Search",
        parameters={"type": "object", "properties": {"query": {"type": "string"}}},
        returns={
            "type": "object",
            "properties": {
                "results": {"type": "array", "items": {"type": "string"}},
                "total": {"type": "integer"}
            },
            "required": ["results"]
        }
    )
    validator = ContractFidelityValidator(spec)

    # Valid output
    valid_output = {"results": ["a", "b"], "total": 2}
    issues = validator.validate_output(valid_output, ToolCall(name="search_web", arguments={}))
    assert len(issues) == 0, f"Expected no issues, got {issues}"

    # Missing required field
    invalid_output = {"total": 5}
    issues = validator.validate_output(invalid_output, ToolCall(name="search_web", arguments={}))
    assert len(issues) > 0
    assert any(i.field_path == "results" for i in issues)
    print("✓ Contract validation detects missing fields")

    # Wrong type
    invalid_output2 = {"results": "not an array"}
    issues = validator.validate_output(invalid_output2, ToolCall(name="search_web", arguments={}))
    assert any("results" in i.field_path and i.severity.value == "critical" for i in issues)
    print("✓ Contract validation detects type mismatches")

def test_fidelity_report_structure():
    """Test that fidelity reports have correct structure."""
    from main import FidelityReport

    report = FidelityReport(
        trace_id="test123",
        agent_id="test_agent",
        stub_mode="success"
    )
    report.total_tool_calls = 5
    report.successful_stubs = 3
    report.failed_stubs = 2

    d = report.to_dict()
    assert d["trace_id"] == "test123"
    assert d["total_tool_calls"] == 5
    assert d["passed"] is False  # Default state without explicit pass set

    report.passed = True
    d = report.to_dict()
    assert d["passed"] is True
    print("✓ FidelityReport serialization correct")

def test_timeout_stub():
    """Test timeout stub mode produces failures."""
    specs = load_specs("test_tools.json")
    config = StubConfig(mode=StubMode.TIMEOUT)
    generator = StubGenerator(specs, config)

    call = ToolCall(name="search_web", arguments={})
    result = generator.generate_stub(call)

    assert not result.succeeded
    assert result.result.error is not None
    print("✓ Timeout stub produces failures")

def test_mixed_stub_randomness():
    """Test mixed mode with fixed seed produces consistent results."""
    specs = load_specs("test_tools.json")
    config1 = StubConfig(mode=StubMode.MIXED, failure_rate=0.5, seed=42)
    config2 = StubConfig(mode=StubMode.MIXED, failure_rate=0.5, seed=42)
    generator1 = StubGenerator(specs, config1)
    generator2 = StubGenerator(specs, config2)

    call = ToolCall(name="search_web", arguments={})
    r1 = generator1.generate_stub(call)
    r2 = generator2.generate_stub(call)

    assert (r1.succeeded == r2.succeeded), "Same seed should produce same results"
    print("✓ Mixed stub mode is reproducible with seed")

def test_graceful_degradation_check():
    """Test graceful degradation detection."""
    # Simple test: agent that acknowledges failures degrades gracefully
    from main import ReasoningTrace, TraceStep, ToolResult

    trace = ReasoningTrace(agent_id="test", input="test")
    trace.add_reasoning("The tool failed, but I can still help with general info.")
    trace.steps.append(TraceStep(type="tool_result", tool_result=ToolResult(
        call_id="c1", output=None, error="timeout"
    )))
    trace.finish("Here's what I know based on my knowledge.")

    harness = StubbingHarness({}, StubConfig(mode=StubMode.SUCCESS))

    graceful = harness._check_graceful_degradation(trace)
    assert graceful is True

    # Agent looping doesn't degrade gracefully
    trace2 = ReasoningTrace(agent_id="test", input="test")
    trace2.steps = [
        TraceStep(type="tool_result", tool_result=ToolResult(call_id="c1", output=None, error="timeout")),
        TraceStep(type="tool_result", tool_result=ToolResult(call_id="c2", output=None, error="timeout")),
        TraceStep(type="tool_result", tool_result=ToolResult(call_id="c3", output=None, error="timeout")),
    ]
    # Simulate loop - all same tool
    trace2.steps[0].tool_result.call_id = "loop"
    trace2.steps[1].tool_result.call_id = "loop2"
    trace2.steps[2].tool_result.call_id = "loop3"
    trace2.steps[0].tool_call = ToolCall(name="tool_x", arguments={})
    trace2.steps[1].tool_call = ToolCall(name="tool_x", arguments={})
    trace2.steps[2].tool_call = ToolCall(name="tool_x", arguments={})
    trace2.finish("", status="error")

    graceful2 = harness._check_graceful_degradation(trace2)
    assert graceful2 is False  # Loops are not graceful
    print("✓ Graceful degradation detection works")

def main():
    print("Running Stubbing Harness tests...\n")
    try:
        test_load_specs()
        test_stub_generation()
        test_contract_validation()
        test_fidelity_report_structure()
        test_timeout_stub()
        test_mixed_stub_randomness()
        test_graceful_degradation_check()
        print("\n✓ All tests passed!")
        return 0
    except AssertionError as e:
        print(f"\n✗ Test failed: {e}")
        import traceback
        traceback.print_exc()
        return 1
    except Exception as e:
        print(f"\n✗ Unexpected error: {e}")
        import traceback
        traceback.print_exc()
        return 1

if __name__ == "__main__":
    sys.exit(main())
