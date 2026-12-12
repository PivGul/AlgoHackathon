"""Конфиг: обязательные параметры, ошибки, YAML."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from fw.config import Config, load_config
from fw.errors import ConfigError


def _valid() -> dict:
    return {
        "name": "t",
        "source": {"type": "algopack", "datasets": ["candles"]},
        "data": {"tickers": ["X"], "tf": "1h", "start": "2024-01-01"},
        "strategy": {"name": "sma_cross", "params": {}},
    }


def test_минимум_полей() -> None:
    cfg = Config.model_validate(_valid())
    assert cfg.data.tickers == ["X"]
    assert cfg.n_combinations == 1


def test_без_тикеров_ошибка() -> None:
    raw = _valid()
    raw["data"]["tickers"] = []
    with pytest.raises(ValidationError):
        Config.model_validate(raw)


def test_неизвестный_таймфрейм_ошибка() -> None:
    raw = _valid()
    raw["data"]["tf"] = "7h"
    with pytest.raises(ValidationError, match="таймфрейм"):
        Config.model_validate(raw)


def test_grid_пустой_ошибка() -> None:
    raw = _valid()
    raw["grid"] = {"params": {"fast": []}}
    with pytest.raises(ValidationError):
        Config.model_validate(raw)


def test_load_config_нет_файла(tmp_path) -> None:
    with pytest.raises(ConfigError, match="не найден"):
        load_config(tmp_path / "missing.yaml")


def test_load_config_yaml(tmp_path) -> None:
    import yaml

    p = tmp_path / "cfg.yaml"
    p.write_text(yaml.safe_dump(_valid()), encoding="utf-8")
    cfg = load_config(p)
    assert cfg.strategy.name == "sma_cross"


def test_combinations_произведение() -> None:
    raw = _valid()
    raw["grid"] = {"params": {"a": [1, 2, 3], "b": [10, 20]}}
    cfg = Config.model_validate(raw)
    assert cfg.n_combinations == 6
