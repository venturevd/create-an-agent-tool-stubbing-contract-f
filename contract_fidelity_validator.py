#!/usr/bin/env python3
"""
Contract Fidelity Validator

Validates that agent tool outputs match expected data contracts.
Extracts and validates the fidelity of tool call results against their specs.

This is a library module. Import it in your code:

    from contract_fidelity_validator import ContractFidelityValidator

Then use:

    validator = ContractFidelityValidator(tool_spec)
    issues = validator.validate_output(tool_output, tool_call)

See README.md for full usage documentation.
"""

from dataclasses import dataclass
from typing import Any, Dict, List, Optional
from enum import Enum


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

    def to_dict(self) -> Dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "field_path": self.field_path,
            "severity": self.severity.value,
            "issue_type": self.issue_type,
            "actual_value": self.actual_value,
            "expected_value": self.expected_value,
            "message": self.message,
            "suggestion": self.suggestion,
        }


class ContractFidelityValidator:
    """
    Validates that tool outputs match expected return data contracts.

    Supports:
    - Type checking (string, integer, number, boolean, array, object)
    - Required field verification
    - Format validation (email, UUID, date, date-time, URI)
    - Nested object validation with deep path tracking
    """

    def __init__(self, spec: "ToolSpec"):
        """
        Initialize validator with a tool spec.

        Args:
            spec: ToolSpec containing the expected return schema
        """
        self.spec = spec
        self.return_schema = spec.returns or {}

    def validate_output(self, output: Any, call: "ToolCall") -> List[ContractIssue]:
        """
        Validate that output matches the expected return schema.

        Args:
            output: The actual tool output to validate
            call: The ToolCall that produced this output

        Returns:
            List of ContractIssue objects describing any problems found
        """
        issues = []

        if not self.return_schema:
            # No return schema defined, nothing to validate
            return issues

        schema_type = self.return_schema.get("type", "object")

        if schema_type == "object" or "properties" in self.return_schema:
            issues.extend(self._validate_object(output, self.return_schema, ""))
        elif schema_type == "array":
            issues.extend(self._validate_array(output, self.return_schema, ""))
        else:
            # Simple type check for primitives
            issues.extend(self._validate_simple_type(output, self.return_schema, ""))

        return issues

    def _validate_object(self, value: Any, schema: Dict[str, Any], path: str) -> List[ContractIssue]:
        """
        Validate an object against an object schema.

        Args:
            value: The actual value to validate
            schema: The expected object schema
            path: Dot-notation path for nested fields (empty for root)

        Returns:
            List of ContractIssue objects
        """
        issues = []

        # Check if value is actually a dict/object
        if not isinstance(value, dict):
            issues.append(ContractIssue(
                field_path=path or "root",
                severity=IssueSeverity.CRITICAL,
                issue_type="type_mismatch",
                actual_value=type(value).__name__,
                expected_value="object/dict",
                message=(
                    f"Tool return schema expects an object/dict but got '{type(value).__name__}'. "
                    f"The tool must return a structured object matching its declared return schema."
                ),
                suggestion=(
                    "Ensure the tool returns a dict with the expected structure. "
                    f"Expected fields: {list(schema.get('properties', {}).keys())}"
                ),
            ))
            return issues

        properties = schema.get("properties", {})
        required = set(schema.get("required", []))

        # Check all required fields are present
        for field in required:
            if field not in value:
                issues.append(ContractIssue(
                    field_path=f"{path}.{field}" if path else field,
                    severity=IssueSeverity.HIGH,
                    issue_type="missing_required_field",
                    message=(
                        f"Tool returned incomplete data: missing required field '{field}'. "
                        f"This field is essential for downstream data processing."
                    ),
                    suggestion=(
                        f"The tool implementation must include '{field}' in its return value. "
                        "Check that the tool properly populates all required fields."
                    ),
                ))

        # Validate each provided field's type and constraints
        for field_name, field_schema in properties.items():
            if field_name in value:
                field_path = f"{path}.{field_name}" if path else field_name
                field_issues = self._validate_value(value[field_name], field_schema, field_path)
                issues.extend(field_issues)

        return issues

    def _validate_array(self, value: Any, schema: Dict[str, Any], path: str) -> List[ContractIssue]:
        """
        Validate an array against an array schema.

        Args:
            value: The actual value to validate
            schema: The expected array schema
            path: Dot-notation path for nested fields

        Returns:
            List of ContractIssue objects
        """
        issues = []

        if not isinstance(value, list):
            issues.append(ContractIssue(
                field_path=path or "root",
                severity=IssueSeverity.CRITICAL,
                issue_type="type_mismatch",
                actual_value=type(value).__name__,
                expected_value="array/list",
                message=(
                    "Schema declares return type as array but tool returned "
                    f"'{type(value).__name__}'. Array fields must be returned as lists."
                ),
                suggestion="The tool should return an array/list. Check the tool's return statement.",
            ))
            return issues

        items_schema = schema.get("items", {"type": "any"})

        # Validate each array item
        for i, item in enumerate(value):
            item_issues = self._validate_value(item, items_schema, f"{path}[{i}]")
            issues.extend(item_issues)

        return issues

    def _validate_simple_type(self, value: Any, schema: Dict[str, Any], path: str) -> List[ContractIssue]:
        """
        Validate a simple value (string, number, boolean, null).

        Args:
            value: The actual value to validate
            schema: The expected simple type schema
            path: Dot-notation path for nested fields

        Returns:
            List of ContractIssue objects
        """
        issues = []
        expected_type = schema.get("type", "any")

        # Type mapping from JSON Schema types to Python types
        type_map = {
            "string": str,
            "integer": int,
            "number": (int, float),
            "boolean": bool,
            "null": type(None),
            "any": object,
        }

        # Handle format validation for strings
        if expected_type == "string" and isinstance(value, str):
            format_type = schema.get("format", "")
            if format_type:
                format_issues = self._validate_string_format(value, format_type, path)
                issues.extend(format_issues)
                # Note: format issues don't preclude type checking

        expected_py_type = type_map.get(expected_type, object)
        if not isinstance(value, expected_py_type):
            issues.append(ContractIssue(
                field_path=path or "root",
                severity=IssueSeverity.MEDIUM,
                issue_type="type_mismatch",
                actual_value=type(value).__name__,
                expected_value=expected_type,
                message=(
                    f"Type mismatch at field '{path}': tool returned '{type(value).__name__}' "
                    f"but schema expects '{expected_type}'."
                ),
                suggestion=(
                    f"Ensure the tool returns data of the correct type. "
                    f"Expected: {expected_type}, Actual: {type(value).__name__}"
                ),
            ))

        return issues

    def _validate_string_format(self, value: str, format_type: str, path: str) -> List[ContractIssue]:
        """
        Validate string value against expected format.

        Supported formats:
        - email: RFC 5322 compliant email address
        - uri/url: HTTP or HTTPS URL
        - uuid: RFC 4122 UUID format
        - date: YYYY-MM-DD
        - date-time: ISO 8601 datetime

        Args:
            value: The string value to validate
            format_type: The expected format (from schema)
            path: Dot-notation path for nested fields

        Returns:
            List of ContractIssue objects
        """
        issues = []
        import re

        format_patterns = {
            "email": r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$',
            "uri": r'^https?://[^\s]+$',
            "url": r'^https?://[^\s]+$',
            "uuid": r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$',
            "date": r'^\d{4}-\d{2}-\d{2}$',
            "date-time": r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?([+-]\d{2}:\d{2}|Z)?$',
        }

        if format_type in format_patterns:
            pattern = format_patterns[format_type]
            if not re.match(pattern, value):
                issues.append(ContractIssue(
                    field_path=path or "root",
                    severity=IssueSeverity.LOW,
                    issue_type="format_mismatch",
                    actual_value=value,
                    expected_value=f"format: {format_type}",
                    message=(
                        f"String value does not match expected '{format_type}' format: '{value}'"
                    ),
                    suggestion=f"The field expects a valid {format_type} string",
                ))

        return issues

    def _validate_value(self, value: Any, schema: Dict[str, Any], path: str) -> List[ContractIssue]:
        """
        Dispatch validation based on schema type.

        Args:
            value: The actual value to validate
            schema: The schema for this value
            path: Dot-notation path for nested fields

        Returns:
            List of ContractIssue objects
        """
        schema_type = schema.get("type", "any")

        if schema_type == "object" or "properties" in schema:
            return self._validate_object(value, schema, path)
        elif schema_type == "array":
            return self._validate_array(value, schema, path)
        else:
            return self._validate_simple_type(value, schema, path)


# Export for use in main.py and other modules
__all__ = [
    "ContractFidelityValidator",
    "ContractIssue",
    "IssueSeverity",
]
