"""Unit tests for the LSP Bridge module."""

from __future__ import annotations

import pytest

from grafio.indexer.lsp_bridge import LspBridge, LspClient, LspLocation
from grafio.models import Language


def test_lsp_location_dataclass():
    """LspLocation holds file path and position."""
    loc = LspLocation(file_path="/src/main.py", line=10, character=5)
    assert loc.file_path == "/src/main.py"
    assert loc.line == 10
    assert loc.character == 5


def test_lsp_client_parse_locations_none():
    """parse_locations handles None result."""
    # Use a dummy instance without a real process
    result = LspClient._parse_locations(None, None)  # type: ignore[arg-type]
    assert result == []


def test_lsp_client_parse_locations_single_dict():
    """parse_locations handles a single location dict."""
    result = LspClient._parse_locations(
        None,  # type: ignore[arg-type]
        {
            "uri": "file:///home/user/src/main.py",
            "range": {"start": {"line": 5, "character": 10}},
        },
    )
    assert len(result) == 1
    assert result[0].file_path == "/home/user/src/main.py"
    assert result[0].line == 5
    assert result[0].character == 10


def test_lsp_client_parse_locations_list():
    """parse_locations handles a list of locations."""
    result = LspClient._parse_locations(
        None,  # type: ignore[arg-type]
        [
            {
                "uri": "file:///a.py",
                "range": {"start": {"line": 1, "character": 0}},
            },
            {
                "targetUri": "file:///b.py",
                "targetRange": {"start": {"line": 2, "character": 3}},
            },
        ],
    )
    assert len(result) == 2
    assert result[0].file_path == "/a.py"
    assert result[1].file_path == "/b.py"
    assert result[1].line == 2


def test_lsp_bridge_init():
    """LspBridge initializes with empty clients."""
    bridge = LspBridge()
    assert bridge.available_languages == []


@pytest.mark.asyncio
async def test_lsp_bridge_start_no_server_available():
    """LspBridge gracefully handles missing LSP servers."""
    from pathlib import Path

    bridge = LspBridge()
    # Start with a language whose server is unlikely to be installed
    await bridge.start(
        Path("/nonexistent"),
        [Language.RUST],
        timeout=2.0,
    )
    # Should not crash, just log warnings
    assert Language.RUST not in bridge._clients
    await bridge.shutdown()
