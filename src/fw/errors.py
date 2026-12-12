"""Ошибки фреймворка: всегда понятные сообщения, а не сырые трейсбеки."""

from __future__ import annotations


class FwError(Exception):
    """Базовая ошибка фреймворка с понятным сообщением для пользователя."""


class MissingKeyError(FwError):
    """API-ключ недоступен."""

    ALGOPACK = (
        "Нет API-ключа AlgoPack.\n"
        "Как исправить:\n"
        "  1) Положите ключ в файл .env в корне проекта строкой:\n"
        "       MOEX_ALGOPACK_KEY=<ключ>\n"
        "  2) или задайте переменную окружения MOEX_ALGOPACK_KEY.\n"
        "Ключ не должен попадать в код, логи, ноутбуки и git."
    )

    @classmethod
    def algopack(cls) -> MissingKeyError:
        return cls(cls.ALGOPACK)


class ConfigError(FwError):
    """Конфиг не задан or содержит обязательные пробелы."""


class MissingParamError(FwError):
    """Обязательный параметр данных не указан (tickers / tf / start / источник)."""


class SourceError(FwError):
    """Ошибка источника данных: сеть, ключ, недоступный блок/тариф, пустой период."""


class ControlsNotVerifiedError(FwError):
    """Контрольные испытания не пройдены: optimize/verdict заблокированы."""

    MESSAGE = (
        "Контрольные испытания (fw controls) не пройдены или устарели.\n"
        "optimize и verdict заблокированы до зелёного прогона:\n"
        "  fw controls --quick\n"
        "Обход возможен только явным флагом --allow-unverified-controls, "
        "который попадёт в отчёт исследования."
    )
