from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
import pytest_asyncio

from grafio.config import GrafioConfig, IndexingConfig, ServerConfig
from grafio.db.connection import Database

collect_ignore_glob = ["fixtures/**"]


@pytest.fixture(scope="session")
def event_loop():
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def tmp_path_factory_custom(tmp_path):
    return tmp_path


@pytest_asyncio.fixture
async def db(tmp_path):
    """Provide a fresh in-memory-like database for each test."""
    db_path = tmp_path / "test.db"
    database = Database(db_path)
    await database.connect()
    yield database
    await database.close()


@pytest.fixture
def config(tmp_path):
    """Provide a test configuration."""
    return GrafioConfig(
        server=ServerConfig(db_path=tmp_path / "test.db"),
        indexing=IndexingConfig(),
    )


@pytest.fixture
def fixtures_dir():
    """Path to test fixtures directory."""
    return Path(__file__).parent / "fixtures"


@pytest.fixture
def typescript_fixture(fixtures_dir):
    return fixtures_dir / "typescript-sample"


@pytest.fixture
def python_fixture(fixtures_dir):
    return fixtures_dir / "python-sample"


@pytest.fixture
def java_fixture(fixtures_dir):
    return fixtures_dir / "java-sample"
