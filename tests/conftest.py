"""Test fixtures — isolated data dir on piOther."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture()
def data_dir(tmp_path, monkeypatch):
    d = tmp_path / "data"
    d.mkdir()
    monkeypatch.setenv("STORY_DATA_DIR", str(d))
    # Reload config paths
    from app import config

    monkeypatch.setattr(config, "STORY_DATA_DIR", d.resolve())
    monkeypatch.setattr(config, "REGISTRY_PATH", d.resolve() / "app.sqlite")
    monkeypatch.setattr(config, "STORIES_DIR", d.resolve() / "stories")
    # Faster KDF for tests
    monkeypatch.setattr(config, "ARGON2_TIME_COST", 1)
    monkeypatch.setattr(config, "ARGON2_MEMORY_COST_KIB", 8 * 1024)
    monkeypatch.setattr(config, "ARGON2_PARALLELISM", 1)
    # Short idle for idle tests if needed
    config.ensure_data_dirs()
    return d


@pytest.fixture()
def app_client(data_dir, monkeypatch):
    from app.ops_log import clear_sink, configure
    from app.services import sessions as sess_mod
    from app.services.stories import StoryService
    from app.services import stories as stories_mod

    configure(sink_only=True)
    clear_sink()

    # Fresh session store + story service bound to test registry
    new_store = sess_mod.SessionStore()
    monkeypatch.setattr(sess_mod, "store", new_store)
    monkeypatch.setattr(stories_mod, "store", new_store)

    from app.db.registry import Registry

    service = StoryService(registry=Registry())
    monkeypatch.setattr(stories_mod, "story_service", service)

    from app.api import routes
    from app import main as main_mod

    monkeypatch.setattr(routes, "story_service", service)
    monkeypatch.setattr(routes, "store", new_store)
    monkeypatch.setattr(main_mod, "store", new_store)

    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as client:
        yield client

    clear_sink()
