"""Сканер секретов для pre-commit: git-файлы репозитория (включая ноутбуки)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fw.secrets import scan_git_files


def main() -> int:
    repo = Path(__file__).resolve().parents[1]
    findings = scan_git_files(repo)
    if not findings:
        print("Секретов не найдено.")
        return 0
    print(f"НАЙДЕНЫ СЕКРЕТЫ ({len(findings)}): коммит заблокирован")
    for f in findings[:50]:
        print(f"  {f.file}:{f.line} [{f.kind}] {f.excerpt}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
