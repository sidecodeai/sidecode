"""The suggested replies' settings, read from the gateway's own environment (its single ``.env``).

A self-hosted gateway suggests replies on the operator's polish provider (``POLISH_BASE_URL`` and
``POLISH_API_KEY``) with a model of its own, ``SUGGEST_MODEL``; without all three the feature is
off. No client ever sees or chooses the model.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class SuggestionConfig:
    #: The model a self-hosted gateway's suggestions are made by; empty keeps the feature off.
    model: str = ""


def load_suggestion_config(environ: Mapping[str, str] | None = None) -> SuggestionConfig:
    source = os.environ if environ is None else environ
    return SuggestionConfig(model=(source.get("SUGGEST_MODEL") or "").strip())
