"""Конфигурация сценария: YAML / Python API / CLI приводятся к одной модели.

Принцип гибкости: фреймворк НЕ задаёт по умолчанию ни инструменты, ни
таймфрейм, ни период, ни источник. Всё перечисленное — обязательные поля
конфига; их отсутствие — понятная ошибка, а не подстановка значения.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from fw.errors import ConfigError

SourceKind = Literal["algopack", "files", "dataframe"]
SeedLike = int

_VERDICT_LEVELS = ("NONE", "WEAK", "MODERATE", "STRONG")

_ALGOPACK_TFS = {"1min", "10min", "1h", "1D", "1W", "1M", "4Q"}
_RESAMPLE_TFS = {"5min", "15min", "20min", "30min", "2h", "3h", "6h", "12h", "5D", "10D", "2W", "4W"}


class SourceCfg(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: SourceKind
    # для files — путь к CSV/parquet; для dataframe — имя переменной не используется
    path: str | None = None
    # для algopack: какие наборы выгружать; candles и tradestats/orderstats/obstats
    datasets: list[str] = Field(default_factory=lambda: ["candles"])

    @field_validator("type")
    @classmethod
    def _files_requires_path(cls, v: str, info: Any) -> str:
        path = info.data.get("path")
        if v == "files" and not path:
            msg = "source.type=files требует source.path (файл CSV/parquet)"
            raise ValueError(msg)
        return v  # type: ignore[return-value]


def _coerce_date(v: Any) -> str:
    import datetime as dt

    if isinstance(v, dt.date) and not isinstance(v, dt.datetime):
        return v.isoformat()
    return v


class DataCfg(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tickers: list[str] = Field(min_length=1)
    tf: str
    start: str  # YYYY-MM-DD
    end: str | None = None

    @field_validator("start", "end", mode="before")
    @classmethod
    def _dates(cls, v: Any) -> str:
        return _coerce_date(v)

    @field_validator("tf")
    @classmethod
    def _known_tf(cls, v: str) -> str:
        if v not in _ALGOPACK_TFS and v not in _RESAMPLE_TFS:
            msg = (
                f"Неизвестный таймфрейм '{v}'. Нативные у AlgoPack: "
                f"{sorted(_ALGOPACK_TFS)}; ресемпл: {sorted(_RESAMPLE_TFS)}"
            )
            raise ValueError(msg)
        return v


class StrategyCfg(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str
    params: dict[str, Any] = Field(default_factory=dict)


class GridCfg(BaseModel):
    """Дискретная сетка параметров для optimize; каждый ключ — список значений."""

    params: dict[str, list[Any]]

    @field_validator("params")
    @classmethod
    def _non_empty(cls, v: dict[str, list[Any]]) -> dict[str, list[Any]]:
        if not v:
            msg = "grid.params пуст: сетка перебора не задана"
            raise ValueError(msg)
        for k, vals in v.items():
            if not vals:
                msg = f"grid.params.{k}: пустой список значений"
                raise ValueError(msg)
        return v


class CostsCfg(BaseModel):
    """Издержки. Всё — явные параметры пользователя.

    fees / slippage — доли от оборота (как в vectorbt), fixed_fees — абсолют.
    Блок futures задаёт пользователь для конкретного инструмента (стоимость
    пункта, шаг цены, размер контракта); фреймворк ничего не зашивает.
    """

    model_config = ConfigDict(extra="forbid")

    fees: float = 0.0
    slippage: float = 0.0
    fixed_fees: float = 0.0
    futures: FuturesCosts | None = None


class FuturesCosts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    point_value: float
    price_step: float
    contract_size: float = 1.0
    commission_per_contract: float = 0.0  # комиссия за контракт — задаёт пользователь
    slippage_points: float = 0.0          # проскальзывание в пунктах — задаёт пользователь
    use_contract_series: bool = True      # False — данные без secid: двухсерийный режим явно отключается


class VerdictLevels(BaseModel):
    """Пороги уровней вердикта. Для optimize — обязательны (не подставляем свои)."""

    model_config = ConfigDict(extra="forbid")

    # минимальный процентиль стратегии среди случайных путей IS
    WEAK: float
    MODERATE: float
    STRONG: float
    # минимальный deflated Sharpe Ratio с учётом числа комбинаций
    min_deflated_sharpe: float
    # максимальная доля деградации sharpe OOS относительно IS (0..1); None — не проверять
    max_oos_decay: float | None = None


class VerdictCfg(BaseModel):
    model_config = ConfigDict(extra="forbid")

    n_paths: int = 2000
    levels: VerdictLevels
    extra_rules: list[str] = Field(default_factory=list)  # имена правил из реестра verdict


class OptimizeCfg(BaseModel):
    model_config = ConfigDict(extra="forbid")

    metric: str = "sharpe"  # метрика отбора параметров (имя из реестра метрик)
    oos_from: str  # дата OOS-границы; обязательна для optimize
    verdict: VerdictCfg

    @field_validator("oos_from", mode="before")
    @classmethod
    def _oos_date(cls, v: Any) -> str:
        return _coerce_date(v)

    @field_validator("oos_from")
    @classmethod
    def _oos_inside(cls, v: str) -> str:
        # полная валидация против data.start/end происходит в optimize-модуле
        if not v:
            msg = "optimize.oos_from обязателен: период вне выборки задаётся явно"
            raise ValueError(msg)
        return v


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    seed: SeedLike = 42
    source: SourceCfg
    data: DataCfg
    strategy: StrategyCfg
    grid: GridCfg | None = None
    costs: CostsCfg = Field(default_factory=CostsCfg)
    optimize: OptimizeCfg | None = None

    @property
    def n_combinations(self) -> int:
        if self.grid is None:
            return 1
        n = 1
        for vals in self.grid.params.values():
            n *= len(vals)
        return n


def verdict_levels_preset(
    strategy: tuple[str, Any], n_paths: int = 200, min_dsr: float = 0.0
) -> Config:
    """Конфиг для контрольных испытаний на синтетике: пороги WEAK/MODERATE/STRONG,
    стратегия и сетка передаются явно (без «предустановленных инструментов»)."""
    strategy_name, grid = strategy
    return Config(
        name="fw-controls-synthetic",
        seed=42,
        source=SourceCfg(type="dataframe"),
        data=DataCfg(tickers=["SYN"], tf="1h", start="2024-01-01"),
        strategy=StrategyCfg(name=strategy_name, params={}),
        grid=GridCfg(params=grid),
        optimize=OptimizeCfg(
            metric="sharpe",
            oos_from="2024-01-10",  # перезаписывается данными синтетики
            verdict=VerdictCfg(
                n_paths=n_paths,
                levels=VerdictLevels(
                    WEAK=90.0, MODERATE=95.0, STRONG=99.0, min_deflated_sharpe=min_dsr
                ),
            ),
        ),
    )


def load_config(path: str | Path) -> Config:
    """Загрузить YAML-конфиг с понятной ошибкой при отсутствии файла."""
    import yaml

    p = Path(path)
    if not p.exists():
        msg = f"Файл конфига не найден: {p.resolve()}"
        raise ConfigError(msg)
    text = p.read_text(encoding="utf-8")
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as e:
        msg = f"YAML в {p} не разбирается: {e}"
        raise ConfigError(msg) from e
    if not isinstance(raw, dict):
        msg = f"Конфиг {p}: ожидался YAML-объект, получено {type(raw).__name__}"
        raise ConfigError(msg)
    try:
        return Config.model_validate(raw)
    except Exception as e:
        msg = f"Конфиг {p}: {e}"
        raise ConfigError(msg) from e
