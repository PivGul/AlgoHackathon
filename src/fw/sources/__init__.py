"""Реестр источников данных. Новый источник — один класс с декоратором."""

from __future__ import annotations

from typing import Any

from fw.registry import Registry
from fw.sources.ahdata_ds import AhDataDS
from fw.sources.algopack import AlgoPackDS
from fw.sources.base import DataSource
from fw.sources.dataframe import DataFrameDS
from fw.sources.files import FilesDS

SOURCES: Registry[Any] = Registry("Источник данных")
SOURCES.register("algopack")(AlgoPackDS)
SOURCES.register("files")(FilesDS)
SOURCES.register("ahdata")(AhDataDS)

__all__ = ["SOURCES", "AhDataDS", "AlgoPackDS", "DataFrameDS", "DataSource", "FilesDS"]
