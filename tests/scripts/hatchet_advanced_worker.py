from __future__ import annotations

import logging
import os
import threading
import time
from datetime import timedelta

from hatchet_sdk import Context, Hatchet
from pydantic import BaseModel


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("tests.hatchet_advanced_worker")
hatchet = Hatchet()


class AdvancedInput(BaseModel):
    marker: str
    value: str | None = None


_attempt_counts: dict[str, int] = {}
_attempt_lock = threading.Lock()


def _next_attempt(marker: str) -> int:
    with _attempt_lock:
        attempt = _attempt_counts.get(marker, 0) + 1
        _attempt_counts[marker] = attempt
        return attempt


multi_step_workflow = hatchet.workflow(
    name=os.environ["HATCHET_MULTI_STEP_WORKFLOW_NAME"],
    input_validator=AdvancedInput,
)


@multi_step_workflow.task(name="step_one")
def step_one(input: AdvancedInput, ctx: Context) -> dict[str, str]:
    logger.info(
        "Executing Hatchet multi-step step_one marker=%s worker=%s",
        input.marker,
        os.environ.get("HATCHET_WORKER_NAME"),
    )
    return {
        "step": "step_one",
        "marker": input.marker,
        "worker_name": os.environ.get("HATCHET_WORKER_NAME", ""),
    }


@multi_step_workflow.task(name="step_two", parents=[step_one])
def step_two(input: AdvancedInput, ctx: Context) -> dict[str, str]:
    logger.info(
        "Executing Hatchet multi-step step_two marker=%s worker=%s",
        input.marker,
        os.environ.get("HATCHET_WORKER_NAME"),
    )
    return {
        "step": "step_two",
        "marker": input.marker,
        "worker_name": os.environ.get("HATCHET_WORKER_NAME", ""),
    }


@hatchet.task(
    name=os.environ["HATCHET_RETRY_WORKFLOW_NAME"],
    input_validator=AdvancedInput,
    retries=1,
    backoff_factor=1,
    backoff_max_seconds=1,
)
def retry_probe(input: AdvancedInput, ctx: Context) -> dict[str, str | int]:
    attempt = _next_attempt(input.marker)
    logger.info(
        "Executing Hatchet retry probe marker=%s attempt=%s worker=%s",
        input.marker,
        attempt,
        os.environ.get("HATCHET_WORKER_NAME"),
    )
    if attempt == 1:
        raise RuntimeError(f"Intentional retry probe failure marker={input.marker} attempt={attempt}")
    return {
        "marker": input.marker,
        "attempt": attempt,
        "worker_name": os.environ.get("HATCHET_WORKER_NAME", ""),
    }


@hatchet.task(
    name=os.environ["HATCHET_TIMEOUT_WORKFLOW_NAME"],
    input_validator=AdvancedInput,
    execution_timeout=timedelta(seconds=int(os.environ.get("HATCHET_TIMEOUT_EXECUTION_SECONDS", "2"))),
)
def timeout_probe(input: AdvancedInput, ctx: Context) -> dict[str, str]:
    sleep_seconds = float(os.environ.get("HATCHET_TIMEOUT_SLEEP_SECONDS", "8"))
    logger.info(
        "Executing Hatchet timeout probe marker=%s sleep_seconds=%s worker=%s",
        input.marker,
        sleep_seconds,
        os.environ.get("HATCHET_WORKER_NAME"),
    )
    time.sleep(sleep_seconds)
    return {
        "marker": input.marker,
        "status": "unexpected-timeout-success",
    }


@hatchet.task(name=os.environ["HATCHET_CANCEL_WORKFLOW_NAME"], input_validator=AdvancedInput)
def cancel_probe(input: AdvancedInput, ctx: Context) -> dict[str, str]:
    sleep_seconds = float(os.environ.get("HATCHET_CANCEL_SLEEP_SECONDS", "20"))
    logger.info(
        "Executing Hatchet cancel probe marker=%s sleep_seconds=%s worker=%s",
        input.marker,
        sleep_seconds,
        os.environ.get("HATCHET_WORKER_NAME"),
    )
    time.sleep(sleep_seconds)
    return {
        "marker": input.marker,
        "status": "unexpected-cancel-success",
    }


def main() -> None:
    worker_name = os.environ["HATCHET_WORKER_NAME"]
    logger.info(
        "Starting Hatchet advanced worker worker=%s multi_step=%s retry=%s timeout=%s cancel=%s",
        worker_name,
        os.environ["HATCHET_MULTI_STEP_WORKFLOW_NAME"],
        os.environ["HATCHET_RETRY_WORKFLOW_NAME"],
        os.environ["HATCHET_TIMEOUT_WORKFLOW_NAME"],
        os.environ["HATCHET_CANCEL_WORKFLOW_NAME"],
    )
    worker = hatchet.worker(
        worker_name,
        workflows=[
            multi_step_workflow,
            retry_probe,
            timeout_probe,
            cancel_probe,
        ],
        slots=4,
    )
    worker.start()


if __name__ == "__main__":
    main()
