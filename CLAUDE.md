# Правила работы в этом репозитории

## Что здесь
`fw` — фреймворк проверки торговых гипотез на VectorBT. Проверка гипотез
НА ОПРОВЕРЖЕНИЕ: не найти красивый бэктест, а не дать принять случайность,
переобучение или ошибку данных за закономерность.

## Неснимаемые инварианты (никакая настройка их не отключает)
1. OOS физически недоступен при отборе параметров; открывается одним финальным вызовом.
2. Поправка на размер перебора обязательна для любого вердикта.
3. Исполнение строго на следующем баре после сигнала.
4. Нулевой look-ahead (включая ресемпл и мульти-ТФ).
5. Фьючерсы: две серии цен; для данных без контрактов режим отключается явно.
6. Издержки: всегда два результата — при нулях и при заданных.
7. Данные не чинятся молча: проблемы логируются и идут в отчёт.
8. Без --dangerously-skip-permissions.

## Контрольные испытания
`fw controls --quick` — синтетические проверки самой рамки.optimize и
verdict не выдают вердикт без зелёного статуса; обход — только
--allow-unverified-controls, помечается в отчёте.

## Секреты
- Ключ только в .env: MOEX_ALGOPACK_KEY (см. .env.example). В коде —
  os.environ["MOEX_ALGOPACK_KEY"], никогда в литералах.
- Перед коммитом: python tools/run_checks.py --title "..." (ruff+mypy+pytest+controls+секреты).

## Git
- Код → main. Результаты исследований (notebooks/, reports/) → ветка research.
- Сырые данные (data/) не коммитятся (лицензия/размер) — только explicit решение пользователя.
- Сообщения коммитов на русском: «Исследование NN: <стратегия>, <инструмент>, <ТФ>, вердикт <...>».
- Пуш обычный, без force-push.

## Данные через AlgoPack
- Форматы и лимиты — из официальной документации (algopack-llms/llms-openapi.yaml,
  клон algopack-skills/), не из памяти.
- moexalgo==2.3.2 (2.4.1 требует Python 3.12+; тут 3.10).
- В venv для сетевых вызовов нужен truststore.inject_into_ssl() (уже в fw/sources/algopack.py).

## Прогон
  .venv/Scripts/python -m fw --version
  .venv/Scripts/python -m fw fetch --source algopack --tickers <...> --tf <...> --start <...>
  .venv/Scripts/python -m fw controls --quick
  .venv/Scripts/python -m fw backtest --config configs/<имя>.yaml
  .venv/Scripts/python -m fw optimize --config configs/<имя>.yaml --oos-from <...>
