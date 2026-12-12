# fw — фреймворк проверки торговых гипотез на VectorBT

Проверка гипотез **НА ОПРОВЕРЖЕНИЕ**: задача — не найти красивый бэктест,
а не дать принять случайность, переобучение или ошибку данных за закономерность.

## Принципы

- **Гибкость**: никаких предустановленных инструментов, таймфреймов и периодов.
  Всё задаётся пользователем (YAML-конфиг / CLI / Python API).
- **Неснимаемые инварианты**: OOS вне отбора, поправка на размер перебора,
  исполнение на следующем баре, нулевой look-ahead, две серии цен для фьючерсов,
  издержки всегда в двух вариантах (ноль и заданные), журнал проблем данных.
- **Контрольные испытания**: рамка проверяет себя на синтетике
  (`fw controls`) — случайное блуждание не получает вердикт выше WEAK,
  встроенный эффект находится, подброшенный look-ahead ловится.
- Расширение без правки ядра: реестры источников, стратегий, фич, метрик, правил.

## Установка

```bash
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"   # Windows; на *nix: .venv/bin/pip ...
```

## Где взять ключ AlgoPack

Тарифы и доступ — https://algopack.moex.com (навигация для агентов: /llms.txt).
Схема обращения: https://apim.moex.com/iss + `Authorization: Bearer <ключ>`.
Положите ключ в `.env` (скопируйте из `.env.example`):

```
MOEX_ALGOPACK_KEY=<ключ>
```

Публичные ISS-данные без ключа отдаются с задержкой 15 минут; суперсвечи
(tradestats/orderstats/obstats), FUTOI, HI2, Alerts — по тарифу (Promo).

## Быстрый старт

```bash
# 1) данные в кэш (сеть + ключ; только здесь нужен ключ)
fw fetch --source algopack --tickers SBER --tf 1h --start 2024-01-01
fw fetch --source files --path data/raw/my.csv   # или локальный файл
fw fetch --source ahdata --path data/raw/ahdata --tickers SBER --tf 5min --start 2024-01-01
# ahdata (https://ahdata.ru, Algopack Historical): сначала скачайте годовые архивы
# клиента fw.sources.ahdata.AhDataClient(allow_send_key=True) — архивы .zip в path

# 2) контрольные испытания рамки (синтетика, ключ не нужен)
fw controls --quick

# 3) бэктест по конфигу
fw backtest --config configs/example_sma_cross.yaml

# 4) перебор + вердикт (OOS открывается одним финальным вызовом)
fw optimize --config configs/example_sma_cross.yaml --oos-from 2025-01-01

# 5) ноутбук исследования (8 разделов, исполняется с нуля)
fw notebook --config configs/example_sma_cross.yaml
jupyter nbconvert --to notebook --execute notebooks/<имя>.ipynb --inplace
```

Конфиг описывает источник, инструменты, таймфрейм, период, стратегию, сетку,
издержки и пороги вердикта. Один и тот же сценарий доступен через CLI,
YAML или Python API (`fw.optimize.run_optimize`).

## Расширение

```python
# Новый источник данных — один класс без правки ядра:
from fw.sources import SOURCES
class MySource:
    name = "my"
    def fetch(self, tickers, tf, start, end, datasets): ...
SOURCES.register("my")(MySource)

# Новая стратегия:
from fw.strategies import STRATEGIES
@STRATEGIES.register("my_strategy")
def my_strategy(data, params): return entries, exits  # исполнение сделает движок на t+1

# Новая метрика / правило вердикта: реестры METRICS и RULES.
```

Параметры инструментов (стоимость пункта, шаг цены, размер контракта)
задаются в конфиге `costs.futures.*` — фреймворк ничего не зашивает.

## Ограничения

- Исторический бэктест, не торговая рекомендация; прошлые результаты не гарантируют будущих.
- Вердикт NONE/WEAK/MODERATE/STRONG — уровень, а не сигнал к сделке; ALGOPACK — данные и аналитика, не исполнение заявок.
- Данные читаются только из кэша (`data/cache`) — сеть только на этапе `fw fetch`.

## Публикация результатов

- Ноутбуки в `notebooks/NN_краткое_название.ipynb`, сохраняются С выводами.
- Перед коммитом: `python tools/run_checks.py --title "..."` — ruff, mypy, pytest, controls, сканер секретов.
- Сырые данные `data/` не коммитятся (лицензия/размер).
