"""Tests for the owner personal-context import tool (no database required)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[4] / "scripts" / "import_owner_context.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("import_owner_context", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_default_dataset_is_well_formed_and_secret_free() -> None:
    module = _load_module()
    dataset = module.DEFAULT_DATASET
    assert len(dataset) >= 15
    forbidden = ("password", "token", "secret", "api_key", "apikey")
    for record in dataset:
        assert record["category"] and record["content"]
        lowered = record["content"].lower()
        assert not any(word in lowered for word in forbidden)
    categories = {record["category"] for record in dataset}
    # Core personal-context domains are present.
    assert {"personal", "academic", "career", "projects", "preferences"} <= categories


def test_dataset_file_validation_accepts_json_array(tmp_path: Path) -> None:
    module = _load_module()
    path = tmp_path / "dataset.json"
    path.write_text(
        json.dumps([{"category": "personal", "content": "Owner likes tea."}]), encoding="utf-8"
    )
    records = module.load_dataset(str(path))
    assert records == [{"category": "personal", "content": "Owner likes tea."}]


def test_dataset_file_rejects_secret_fields(tmp_path: Path) -> None:
    module = _load_module()
    path = tmp_path / "bad.json"
    path.write_text(
        json.dumps([{"category": "personal", "content": "x", "password": "hunter2"}]),
        encoding="utf-8",
    )
    with pytest.raises(SystemExit):
        module.load_dataset(str(path))


def test_dataset_file_rejects_missing_fields(tmp_path: Path) -> None:
    module = _load_module()
    path = tmp_path / "bad.json"
    path.write_text(json.dumps([{"content": "no category"}]), encoding="utf-8")
    with pytest.raises(SystemExit):
        module.load_dataset(str(path))


def test_source_attribution_constant() -> None:
    module = _load_module()
    assert module.SOURCE_REF == "chatgpt_context_import"
