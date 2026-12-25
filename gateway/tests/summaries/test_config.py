"""A74: what the operator sets, and the model client that comes of it."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any, cast

from rc_gateway.app import build_state
from rc_gateway.board.llm import ChatModel
from rc_gateway.board.policy import OperatorPolicy
from rc_gateway.summaries import mount_summaries
from rc_gateway.summaries.config import SummaryConfig, load_summary_config

from ..conftest import make_config
from .fakes import FakeModel, FakePolicy

NAMED = SummaryConfig(model="a-model")


def test_the_model_is_read_from_the_environment() -> None:
    assert load_summary_config({}) == SummaryConfig(model="")
    assert load_summary_config({"SUMMARY_MODEL": "  a-model "}) == NAMED


async def test_the_client_is_the_polish_providers_with_the_summaries_model(tmp_path: Path) -> None:
    state = build_state(make_config(tmp_path))
    service = mount_summaries(state, config=NAMED)
    assert service is not None and state.summaries is service
    policy = service._policy
    assert isinstance(policy, OperatorPolicy)
    model = policy.model
    assert isinstance(model, ChatModel)
    polish = state.config.polish
    assert (model.base_url, model.api_key) == (polish.base_url, polish.api_key)
    assert (model.model, model.feature) == ("a-model", "summary")
    # Nothing but its time bounds an answer: a model may think at length before it gives one.
    assert model.timeout == 90
    assert "max_tokens" not in model.body([])
    await service.stop()


def test_it_takes_a_model_and_the_polish_provider(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    for polish, summary in (
        (config.polish, SummaryConfig()),
        (replace(config.polish, base_url=""), NAMED),
        (replace(config.polish, api_key=""), NAMED),
    ):
        state = build_state(replace(config, polish=polish))
        assert mount_summaries(state, config=summary) is None
        assert state.summaries is None
    assert mount_summaries(build_state(config), config=NAMED) is not None


def test_a_gateway_without_the_connector_makes_none(tmp_path: Path) -> None:
    """Nobody could ask for one, whoever would pay for it."""
    state = build_state(make_config(tmp_path, mcp_enabled=False))
    assert mount_summaries(state, config=NAMED) is None
    assert mount_summaries(state, policy=FakePolicy(FakeModel())) is None
    assert state.summaries is None


async def test_a_gateway_that_bills_its_calls_makes_them_under_its_own_policy(
    tmp_path: Path,
) -> None:
    config = make_config(tmp_path)
    state = build_state(replace(config, polish=replace(config.polish, api_key="")))
    cast(Any, state).paid = object()
    assert mount_summaries(state, config=NAMED) is None
    policy = FakePolicy(FakeModel())
    service = mount_summaries(state, policy=policy)
    assert service is not None and state.summaries is service
    assert service._policy is policy
    await service.stop()
