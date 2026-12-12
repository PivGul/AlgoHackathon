"""Сканер секретов: ключи/токены/пути пользователя не попадают в коммиты.

Проверяются tracked + staged файлы, включая содержимое ноутбуков и их выводов.
Находка — блокирует коммит (tools/run_checks.py возвращает неудачу).
Реальные ключи в тестах не используются — только синтетические строки.
"""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path

# Паттерны: (имя, regex). Ложные срабатывания лучше пропуска: правило не скрывает.
PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    # JWT (как формат AlgoPack-ключа)
    ("jwt", re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}")),
    # литералы вида APIKEY=... / MOEX_ALGOPACK_KEY=... (кроме заглушки и .env.example)
    (
        "apikey_literal",
        re.compile(r"\b(MOEX_ALGOPACK_KEY|API_KEY|APIKEY|TOKEN)\s*=\s*[\"']?[A-Za-z0-9_.\-+/]{20,}[\"']"),
    ),
    # authorization: bearer ... с реальным значением
    ("bearer", re.compile(r"(?i)authorization['\"]?\s*[:=]\s*['\"]?bearer\s+[A-Za-z0-9._\-+/]{15,}")),
    # локальные пути с именем пользователя Windows
    ("user_path", re.compile(r"[A-Z]:\\Users\\[^\\\s'\"]+")),
    # почта
    ("email", re.compile(r"\b[\w.]+@[\w-]+\.[\w.]{2,}\b")),
]

ALLOWLIST = [
    "MOEX_ALGOPACK_KEY=",      # .env.example — имя переменной без значения
    "<ключ>",
    "user@example.com",
    ".env",
    "noreply@",
]


@dataclass
class Finding:
    file: str
    line: int
    kind: str
    excerpt: str


def scan_text(text: str, name: str = "<text>") -> list[Finding]:
    """Найти SECRET-подозрительные строки. Секреты в excerpt маскируются."""
    findings: list[Finding] = []
    for i, line in enumerate(text.splitlines(), start=1):
        for kind, pat in PATTERNS:
            m = pat.search(line)
            if not m:
                continue
            if any(tok in line for tok in ALLOWLIST):
                continue
            findings.append(
                Finding(file=name, line=i, kind=kind, excerpt=_mask(m.group(0)))
            )
    return findings


def _mask(s: str) -> str:
    if len(s) <= 8:
        return "***"
    return f"{s[:4]}...{s[-2:]} (маскировано)"


def scan_path(p: Path) -> list[Finding]:
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return []
    return scan_text(text, name=str(p))


GIT = shutil.which("git") or "git"  # полный путь: S607 (частичный путь команд)


def scan_git_files(repo: Path) -> list[Finding]:
    """Tracked + staged + untracked-не-игнорируемые файлы репозитория.

    Vendored-справочники (algopack-llms/, algopack-skills/) не сканируются:
    там статические примеры формата от вендора (ложные срабатывания).
    """
    import subprocess

    exclude_prefixes = (
        "algopack-llms",
        "algopack-skills",
        ".venv",
    )
    out = subprocess.run(  # noqa: S603 — статический список, доверенный git
        [GIT, "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=repo, capture_output=True, text=True, check=True,
    )
    findings: list[Finding] = []
    for line in out.stdout.splitlines():
        if not line.strip():
            continue
        if line.startswith(exclude_prefixes):
            continue
        fpath = repo / line
        if fpath.is_file():
            findings.extend(scan_path(fpath))
    return findings
