# Step 4: Create Contract Fidelity Validator

**File to create:** `contract_fidelity_validator.py`
**Estimated size:** ~70 lines

**Depends on:** STEP-1.md (those files should already exist)

## Instructions

Write a Python script that validates the contract fidelity of an agent's tool calls. The script should accept an agent tool spec, the integration data contract, and the agent's output. It should check that the agent's tool calls match the expected input/output contracts and that the agent's reasoning around stubbed tool results is contract-faithful.

## Verification

Run: `python3 contract_fidelity_validator.py --help`
