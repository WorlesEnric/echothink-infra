from __future__ import annotations

import logging
import os
import time

from hatchet_sdk import Context, Hatchet
from pydantic import BaseModel


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("tests.hatchet_status_worker")
hatchet = Hatchet()


class StatusInput(BaseModel):
    marker: str


@hatchet.task(name=os.environ["HATCHET_RUNNING_WORKFLOW_NAME"], input_validator=StatusInput)
def running_probe(input: StatusInput, ctx: Context) -> dict[str, str]:
    sleep_seconds = float(os.environ.get("HATCHET_RUNNING_SLEEP_SECONDS", "20"))
    logger.info(
        "Running long-lived Hatchet probe marker=%s worker=%s sleep_seconds=%s",
        input.marker,
        os.environ.get("HATCHET_WORKER_NAME"),
        sleep_seconds,
    )
    time.sleep(sleep_seconds)
    return {
        "status": "completed",
        "marker": input.marker,
        "worker_name": os.environ.get("HATCHET_WORKER_NAME", ""),
    }


@hatchet.task(name=os.environ["HATCHET_FAILING_WORKFLOW_NAME"], input_validator=StatusInput)
def failing_probe(input: StatusInput, ctx: Context) -> dict[str, str]:
    logger.info(
        "Running failing Hatchet probe marker=%s worker=%s",
        input.marker,
        os.environ.get("HATCHET_WORKER_NAME"),
    )
    raise RuntimeError(f"Intentional Hatchet blackbox failure marker={input.marker}")


def main() -> None:
    worker_name = os.environ["HATCHET_WORKER_NAME"]
    running_workflow = os.environ["HATCHET_RUNNING_WORKFLOW_NAME"]
    failing_workflow = os.environ["HATCHET_FAILING_WORKFLOW_NAME"]
    logger.info(
        "Starting Hatchet status worker worker=%s running_workflow=%s failing_workflow=%s",
        worker_name,
        running_workflow,
        failing_workflow,
    )
    worker = hatchet.worker(worker_name, workflows=[running_probe, failing_probe], slots=2)
    worker.start()


if __name__ == "__main__":
    main()
