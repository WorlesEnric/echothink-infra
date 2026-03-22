import logging
from pathlib import Path
import sys

import pytest


ROOT_DIR = Path(__file__).resolve().parents[1]
TASKCENTER_DIR = ROOT_DIR / "services" / "taskcenter"

if str(TASKCENTER_DIR) not in sys.path:
    sys.path.insert(0, str(TASKCENTER_DIR))

from tests.fixtures.taskcenter import *  # noqa: F401,F403
from tests.fixtures.blackbox import *  # noqa: F401,F403


logger = logging.getLogger("tests.runtime")


@pytest.fixture(autouse=True)
def log_test_boundary(request):
    logger.info("START %s", request.node.nodeid)
    yield
    logger.info("END   %s", request.node.nodeid)
