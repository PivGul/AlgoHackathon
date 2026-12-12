"""run_checks: ruff + mypy + pytest + controls + сканер секретов.

Запускается ПЕРЕД каждым коммитом с результатами. Красные проверки —
коммит с результатами не делается. Прогон:

    python tools/run_checks.py --title "<что сделано>"     # из venv проекта
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / "docs" / "CHECKS_LOG.md"


def run(cmd: list[str], **kw) -> tuple[int, str]:
    print(f"  $ {' '.join(cmd)}")
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, **kw)  # noqa: S603,E501 — команды внутри проекта
    tail = (r.stdout + r.stderr).strip().splitlines()
    print("    " + ("; ".join(tail[-3:]) if tail else "(без вывода)"))
    return r.returncode, (r.stdout + r.stderr)


STEPS = [
    ("ruff", [sys.executable, "-m", "ruff", "check", "src", "tests", "tools"]),
    ("mypy", [sys.executable, "-m", "mypy"]),
    ("pytest", [sys.executable, "-m", "pytest", "tests", "-q"]),
]

PY_SRC = str(ROOT / "src")
_CONTROLS_CODE = (
    "import sys, json;"
    f"sys.path.insert(0, r'{PY_SRC}');"
    "from fw.controls import run_all as _run;"
    "s = _run(quick=True);"
    "print(json.dumps(s['passed']));"
    "raise SystemExit(0 if s['passed'] else 1)"
)
CONTROLS = [sys.executable, "-c", _CONTROLS_CODE]
SECRETS = [sys.executable, str(ROOT / "tools" / "secrets_scan.py")]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--title", required=True)
    ap.add_argument("--skip-controls", action="store_true", help="только для кода без влияния на вердикты")
    args = ap.parse_args()

    results: list[tuple[str, int, str]] = []
    print("== ruff/mypy/pytest ==")
    for name, cmd in STEPS:
        rc, out = run(cmd)
        results.append((name, rc, out))
    print("== сканер секретов ==")
    rc, out = run(SECRETS)
    results.append(("secrets", rc, out))
    if not args.skip_controls:
        print("== контрольные испытания (quick) ==")
        rc, out = run(CONTROLS)
        results.append(("controls", rc, out))
    else:
        results.append(("controls(skipped)", 0, "пропущено по флагу; НЕ использовать для коммитов вердиктов"))

    ok = all(rc == 0 for _, rc, _ in results)
    _log(args.title, results, ok)
    print()
    for name, rc, _out in results:
        print(f"  [{'OK' if rc == 0 else 'FAIL'}] {name}")
    print("== результат: ЗЕЛЁНО ==" if ok else "== результат: КРАСНО — коммит блокирован ==")
    return 0 if ok else 1


_USER_PATH_RE = re.compile(r"[A-Z]:\\Users\\[^\\\s'\"]+")


def _sanitize(text: str, root: Path) -> str:
    """Локальные пути пользователя не идут в лог (он коммитится)."""
    text = text.replace(str(root), ".")
    return _USER_PATH_RE.sub("<user-path>", text)


def _log(title: str, results: list[tuple[str, int, str]], ok: bool) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(f"\n## {datetime.now(timezone.utc).isoformat(timespec='seconds')} — {title}\n")
        fh.write(f"Итог: {'ЗЕЛЁНО' if ok else 'КРАСНО'}\n")
        for name, rc, out in results:
            tail = (out or "").strip().splitlines()[-5:]
            fh.write(f"- [{name}] {'OK' if rc == 0 else 'FAIL'}\n")
            for ln in tail:
                fh.write(f"    {_sanitize(ln, ROOT)}\n")


if __name__ == "__main__":
    raise SystemExit(main())
