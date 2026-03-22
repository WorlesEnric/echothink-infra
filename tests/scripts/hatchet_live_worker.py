from __future__ import annotations

import logging
import os

from hatchet_sdk import Context, Hatchet
from pydantic import BaseModel


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("tests.hatchet_live_worker")
hatchet = Hatchet()


class ProbeInput(BaseModel):
    value: str
    marker: str


@hatchet.task(name=os.environ["HATCHET_WORKFLOW_NAME"], input_validator=ProbeInput)
def live_probe(input: ProbeInput, ctx: Context) -> dict[str, str]:
    logger.info(
        "Executing live Hatchet probe marker=%s value=%s worker=%s",
        input.marker,
        input.value,
        os.environ.get("HATCHET_WORKER_NAME"),
    )
    return {
        "echo": input.value,
        "marker": input.marker,
        "worker_name": os.environ.get("HATCHET_WORKER_NAME", ""),
    }


def main() -> None:
    worker_name = os.environ["HATCHET_WORKER_NAME"]
    workflow_name = os.environ["HATCHET_WORKFLOW_NAME"]
    logger.info("Starting Hatchet live worker worker=%s workflow=%s", worker_name, workflow_name)
    worker = hatchet.worker(worker_name, workflows=[live_probe], slots=1)
    worker.start()


if __name__ == "__main__":
    main()
