from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
INPUTS = REPO / "inputs"


class InputsCopy:
    """A writable copy of the repo's inputs for seeding mistakes into."""

    def __init__(self, root: Path):
        self.root = root

    def edit(self, relpath: str, change: Callable[[dict], None]) -> None:
        path = self.root / relpath
        data = yaml.safe_load(path.read_text())
        change(data)
        path.write_text(yaml.safe_dump(data, sort_keys=False))


@pytest.fixture
def inputs_copy(tmp_path: Path) -> InputsCopy:
    root = tmp_path / "inputs"
    shutil.copytree(INPUTS, root)
    return InputsCopy(root)
