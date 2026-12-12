
## 2026-12-12T09:48:58+00:00 — Каркас фреймворка: ядро, источники, бэктестер, контролы, optimize, CLI
Итог: КРАСНО
- [ruff] OK
    All checks passed!
- [mypy] OK
    Success: no issues found in 31 source files
- [pytest] OK
    .......................................                                  [100%]
- [secrets] FAIL
      D:\Algopack\algopack-llms\llms-full.txt:545 [email] algo...om (маскировано)
      D:\Algopack\algopack-llms\llms-full.txt:1209 [email] algo...om (маскировано)
      D:\Algopack\algopack-llms\llms-full.txt:11721 [bearer] Auth...re (маскировано)
      D:\Algopack\algopack-llms\llms-full.txt:22380 [email] algo...om (маскировано)
      D:\Algopack\algopack-llms\llms-full.txt:22408 [email] algo...om (маскировано)
- [controls] OK
    true

## 2026-12-12T09:49:32+00:00 — Каркас фреймворка: ядро, источники, бэктестер, контролы, optimize, CLI
Итог: ЗЕЛЁНО
- [ruff] OK
    All checks passed!
- [mypy] OK
    Success: no issues found in 31 source files
- [pytest] OK
    .......................................                                  [100%]
- [secrets] OK
    Секретов не найдено.
- [controls] OK
    true

## 2026-12-12T09:52:02+00:00 — Каркас fw v0.1: ядро+реестры, 3 источника, бэктестер next-bar, контролы, optimize+вердикт, CLI, ноутбуки
Итог: КРАСНО
- [ruff] FAIL
    134 | вЂ¦
        |
    
    Found 2 errors.
    [*] 1 fixable with `--fix`.
- [mypy] OK
    Success: no issues found in 31 source files
- [pytest] OK
    .......................................                                  [100%]
- [secrets] OK
    Секретов не найдено.
- [controls] OK
    true

## 2026-12-12T09:52:52+00:00 — Каркас fw v0.1 готов
Итог: ЗЕЛЁНО
- [ruff] OK
    All checks passed!
- [mypy] OK
    Success: no issues found in 31 source files
- [pytest] OK
    .......................................                                  [100%]
- [secrets] OK
    Секретов не найдено.
- [controls] OK
    true

## 2026-12-12T10:30:58+00:00 — Приёмка research-версии: базовый прогон проверок
Итог: КРАСНО
- [ruff] FAIL
    9 |
      |
    
    Found 1 error.
    [*] 1 fixable with `--fix`.
- [mypy] OK
    Success: no issues found in 27 source files
- [pytest] FAIL
        from fw.data.quality import check_quality
    E   ModuleNotFoundError: No module named 'fw.data'
    =========================== short test summary info ===========================
    ERROR tests/test_sources_data.py
    !!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
- [secrets] FAIL
        self._execute_child(args, executable, preexec_fn, close_fds,
      File "<user-path>", line 1538, in _execute_child
        hp, ht, pid, tid = _winapi.CreateProcess(executable, args,
                           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
    FileNotFoundError: [WinError 2] Не удается найти указанный файл
- [controls] OK
    true

## 2026-12-12T10:33:45+00:00 — Слой fw/data восстановлен: качество, ресемпл, кэш; фикс run_checks/.gitignore/фьючерсы/ноутбук/plotly
Итог: КРАСНО
- [ruff] FAIL
    10 |
       |
    
    Found 8 errors.
    [*] 4 fixable with `--fix`.
- [mypy] FAIL
    src\fw\data\load.py:23: error: Module "fw.errors" has no attribute "SourceError"  [attr-defined]
    Found 1 error in 1 file (checked 31 source files)
- [pytest] OK
    tests/test_sources_data.py::test_resample_агрегация
      .\src\fw\data\resample.py:88: FutureWarning: 'H' is deprecated and will be removed in a future version, please use 'h' instead.
        agg = g.resample(
    
    -- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
- [secrets] FAIL
    НАЙДЕНЫ СЕКРЕТЫ (1): коммит заблокирован
      .\docs\CHECKS_LOG.md:80 [user_path] C:\U...ok (маскировано)
- [controls] OK
    true

## 2026-12-12T10:35:15+00:00 — Восстановление research: слой fw/data, фьючерсные поля, ноутбук-сборщик, санитизация лога проверок
Итог: КРАСНО
- [ruff] FAIL
    37 |     blob = json.dumps(files, sort_keys=True, ensure_ascii=False, default=str)
    38 |     return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:_KEY_LEN]  # не про криптографию: нужен лишь стабильный ключ
       |                                                                                                               ^^^^^^^^^^^
    
    Found 1 error.
- [mypy] OK
    Success: no issues found in 31 source files
- [pytest] OK
    tests/test_sources_data.py::test_resample_агрегация
      .\src\fw\data\resample.py:88: FutureWarning: 'H' is deprecated and will be removed in a future version, please use 'h' instead.
        agg = g.resample(
    
    -- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
- [secrets] FAIL
    НАЙДЕНЫ СЕКРЕТЫ (3): коммит заблокирован
      .\docs\CHECKS_LOG.md:80 [user_path] C:\U...ok (маскировано)
      .\docs\CHECKS_LOG.md:100 [user_path] C:\U...ok (маскировано)
      .\docs\CHECKS_LOG.md:106 [user_path] C:\U...ok (маскировано)
- [controls] OK
    true

## 2026-12-12T10:36:32+00:00 — Восстановление research: слой fw/data, фьючерсные поля, ноутбук-сборщик, санитизация лога проверок
Итог: ЗЕЛЁНО
- [ruff] OK
    All checks passed!
- [mypy] OK
    Success: no issues found in 31 source files
- [pytest] OK
    .......................................                                  [100%]
- [secrets] OK
    Секретов не найдено.
- [controls] OK
    true
