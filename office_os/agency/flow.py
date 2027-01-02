"""Flow is a workflow of steps, like n8n.

A step dict has:
    name: unique identifier
    kind: llm | tool | approval | branch | team
    inputs: dict, may contain '{prev}' placeholder
    next: name of next step or '' to end

Flow(steps, post, log) creates the flow.
start(first_inputs=None) posts the first step and returns its job id.
advance(job_id, result) posts the next step with result filled in,
    logs a handoff line, and returns the new job id or None.
retry(job_id) retries a failed step up to 2 times, then stops and logs why.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional


class FlowValidationError(ValueError):
    """Raised when a step definition is invalid."""
    pass


@dataclass
class Step:
    """A single step in a flow."""
    name: str
    kind: str
    inputs: Dict[str, Any]
    next: str

    def __post_init__(self) -> None:
        if not isinstance(self.inputs, dict):
            raise FlowValidationError("inputs must be a dict")
        if not isinstance(self.next, str):
            raise FlowValidationError("next must be a string")


class Flow:
    def __init__(self, steps: List[Dict[str, Any]], post: Any, log: Any) -> None:
        """
        steps: list of step dicts with keys 'name', 'kind', 'inputs', 'next'
        post: callable kind, title, inputs -> job_id
        log: callable line -> None
        """
        self._post = post
        self._log = log
        self._steps: List[Step] = []
        self._step_by_name: Dict[str, Step] = {}
        self._job_to_step: Dict[str, str] = {}
        self._retry_counts: Dict[str, int] = {}
        self._validate_and_build(steps)

    def _validate_and_build(self, steps: List[Dict[str, Any]]) -> None:
        """Validate step definitions and build internal structures."""
        if not steps:
            raise FlowValidationError("flow must have at least one step")

        # First pass: create Step objects and check basic fields
        for s in steps:
            name = s.get("name")
            kind = s.get("kind")
            inputs = s.get("inputs")
            nxt = s.get("next")

            if not name or not kind or inputs is None or nxt is None:
                raise FlowValidationError("each step must have 'name', 'kind', 'inputs' (dict), and 'next' (str)")

            if not isinstance(inputs, dict):
                raise FlowValidationError("inputs must be a dict")
            if not isinstance(nxt, str):
                raise FlowValidationError("next must be a string")

            # Unique names
            if name in self._step_by_name:
                raise FlowValidationError(f"duplicate step name {name!r}")

            step = Step(name=name, kind=kind, inputs=inputs, next=nxt)
            self._steps.append(step)
            self._step_by_name[name] = step

        # Second pass: validate next references
        for step in self._steps:
            if step.next and step.next not in self._step_by_name:
                raise FlowValidationError(f"next step {step.next!r} does not exist")

        # Check for loops (including self-loops and cycles)
        for step in self._steps:
            if step.next == step.name:
                raise FlowValidationError("step cannot next to itself")

            # Detect cycles by walking from each step
            seen = set()
            cur = step.next
            while cur:
                if cur in seen:
                    raise FlowValidationError("flow contains a loop")
                if cur == step.name:
                    raise FlowValidationError("flow contains a loop")
                seen.add(cur)
                cur = self._step_by_name[cur].next

    def start(self, first_inputs: Optional[Dict[str, Any]] = None) -> str:
        """Post the first step and return its job id."""
        if not self._steps:
            raise FlowValidationError("no steps defined")

        first_step = self._steps[0]
        inputs = dict(first_step.inputs)
        if first_inputs is not None:
            # Merge first_inputs into inputs, with first_inputs taking precedence
            # Also make 'prev' available if the step expects it
            inputs = {**inputs, **first_inputs}

        job_id = self._post(first_step.kind, first_step.name, inputs)
        self._job_to_step[job_id] = first_step.name
        self._retry_counts[job_id] = 0
        return job_id

    def advance(self, job_id: str, result: Any) -> Optional[str]:
        """Post the next step with result filled in, log handoff, return new job id or None."""
        if job_id not in self._job_to_step:
            return None

        step_name = self._job_to_step[job_id]
        step = self._step_by_name[step_name]
        next_name = step.next

        if not next_name:
            return None  # end of flow

        next_step = self._step_by_name[next_name]
        # Prepare inputs for next step, replacing '{prev}' with result
        inputs = dict(next_step.inputs)
        # Replace any '{prev}' placeholder in string values
        for key, value in inputs.items():
            if isinstance(value, str) and value == "{prev}":
                inputs[key] = result

        new_job_id = self._post(next_step.kind, next_step.name, inputs)
        self._job_to_step[new_job_id] = next_name
        self._retry_counts[new_job_id] = 0
        self._log(f"{step_name} finished; handed to {next_name}")
        return new_job_id

    def retry(self, job_id: str) -> Optional[str]:
        """Retry a failed step up to 2 times, then stop and log why."""
        if job_id not in self._job_to_step:
            return None

        step_name = self._job_to_step[job_id]
        step = self._step_by_name[step_name]

        # Get current retry count
        count = self._retry_counts.get(job_id, 0)

        if count >= 2:
            self._log(f"{step_name} failed after 2 retries; flow stopped")
            return None

        # Increment retry count for this job
        self._retry_counts[job_id] = count + 1

        # Re-post the same step with its original inputs
        inputs = dict(step.inputs)
        new_job_id = self._post(step.kind, step.name, inputs)
        self._job_to_step[new_job_id] = step_name
        self._retry_counts[new_job_id] = count + 1
        return new_job_id
