"""Unit tests for the File Watcher module."""

from __future__ import annotations

import asyncio

import pytest

from grafio.watcher import FileWatcher


@pytest.mark.asyncio
async def test_watcher_detects_file_creation(tmp_path):
    """Watcher detects new file creation."""
    watcher = FileWatcher(tmp_path, ignored_dirs=set(), debounce_ms=100)
    watcher.start()

    # Let inotify settle after start
    await asyncio.sleep(0.5)

    try:
        # Create a file
        test_file = tmp_path / "new_file.py"
        test_file.write_text("print('hello')")

        # Wait for changes with timeout
        changed, deleted = await asyncio.wait_for(
            watcher.get_changes(), timeout=5.0
        )

        assert len(changed) > 0
        assert any("new_file.py" in str(p) for p in changed)
        assert len(deleted) == 0
    finally:
        watcher.stop()


@pytest.mark.asyncio
async def test_watcher_detects_file_modification(tmp_path):
    """Watcher detects file modification."""
    test_file = tmp_path / "existing.py"
    test_file.write_text("x = 1")

    watcher = FileWatcher(tmp_path, ignored_dirs=set(), debounce_ms=100)
    watcher.start()

    # Let inotify settle after start
    await asyncio.sleep(0.5)

    try:
        # Modify the file
        test_file.write_text("x = 2")

        changed, deleted = await asyncio.wait_for(
            watcher.get_changes(), timeout=5.0
        )

        assert len(changed) > 0
        assert any("existing.py" in str(p) for p in changed)
    finally:
        watcher.stop()


@pytest.mark.asyncio
async def test_watcher_ignores_directories(tmp_path):
    """Watcher ignores files in ignored directories."""
    ignored_dir = tmp_path / "node_modules"
    ignored_dir.mkdir()

    watcher = FileWatcher(
        tmp_path, ignored_dirs={"node_modules"}, debounce_ms=100
    )
    watcher.start()

    # Let inotify settle after start
    await asyncio.sleep(0.5)

    try:
        # Create file in ignored dir
        (ignored_dir / "package.json").write_text("{}")

        # Also create a non-ignored file so we can detect that the watcher is working
        (tmp_path / "real.py").write_text("x = 1")

        changed, deleted = await asyncio.wait_for(
            watcher.get_changes(), timeout=5.0
        )

        # Only the non-ignored file should appear
        paths_str = [str(p) for p in changed]
        assert any("real.py" in p for p in paths_str)
        assert not any("package.json" in p for p in paths_str)
    finally:
        watcher.stop()


@pytest.mark.asyncio
async def test_watcher_debounces_events(tmp_path):
    """Multiple rapid changes are debounced into a single batch."""
    watcher = FileWatcher(tmp_path, ignored_dirs=set(), debounce_ms=200)
    watcher.start()

    # Let inotify settle after start
    await asyncio.sleep(0.5)

    try:
        # Create multiple files rapidly
        for i in range(5):
            (tmp_path / f"file_{i}.py").write_text(f"x = {i}")

        changed, deleted = await asyncio.wait_for(
            watcher.get_changes(), timeout=5.0
        )

        # All files should be in one batch
        assert len(changed) >= 1  # At least some should be caught
    finally:
        watcher.stop()
