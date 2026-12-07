import warnings

import pytest

from commodity_intelligence.workflow.orchestrator import Engine

warnings.simplefilter("ignore")


@pytest.fixture
async def engine():
    async with Engine(annotation_mode="decision") as e:
        yield e


@pytest.fixture
async def mcp_engine():
    async with Engine(annotation_mode="decision", use_mcp=True) as e:
        yield e


def failures(result) -> list[str]:
    return [name for name, ok in result.assertions if not ok]
