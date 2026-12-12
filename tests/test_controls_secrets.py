"""Контрольные испытания: статус, блокировки, ловушка look-ahead, сканер секретов."""

from __future__ import annotations

import pytest


def test_блокировка_без_кронтралс(tmp_path, monkeypatch) -> None:
    from fw import controls
    from fw.errors import ControlsNotVerifiedError

    monkeypatch.setattr(controls, "STATUS_PATH", tmp_path / "controls_status.json")
    with pytest.raises(ControlsNotVerifiedError):
        controls.requires_green_or_flag(False)
    # обход с явным флагом — разрешён, вызывающий обязан пометить отчёт
    controls.requires_green_or_flag(True)


def test_статус_зелёный_разблокирует(tmp_path, monkeypatch) -> None:
    import json

    from fw import __version__, controls
    from fw.errors import ControlsNotVerifiedError

    p = tmp_path / "controls_status.json"
    p.write_text(json.dumps({"passed": True, "fw_version": __version__, "checks": []}))
    monkeypatch.setattr(controls, "STATUS_PATH", p)
    controls.requires_green_or_flag(False)  # не должно бросить
    with pytest.raises(ControlsNotVerifiedError):
        # статус старой версии fw — блокирует (после изменений кода контролы пересдаются)
        p.write_text(json.dumps({"passed": True, "fw_version": "0.0.0", "checks": []}))
        controls.requires_green_or_flag(False)


def test_controls_run_all_green(tmp_path, monkeypatch) -> None:
    """Синтетика: все три испытания зелёные без реальных данных и ключей."""
    from fw import controls

    monkeypatch.setattr(controls, "STATUS_PATH", tmp_path / "controls_status.json")
    status = controls.run_all(quick=True)
    assert status["passed"], [c["detail"] for c in status["checks"]]


def test_lookahead_ловушка() -> None:
    from fw.controls import check_lookahead

    res = check_lookahead(quick=True)
    assert res.passed, res.detail


# --- сканер секретов ---------------------------------------------------------

def test_scanner_jwt() -> None:
    from fw.secrets import scan_text

    text = (
        'token = "eyJhbGciOiJSUzI1NiJ9.'
        'eyJzdWIiOiIxMjM0NTY3ODkwIn0.c2FkZmFzZGZhc2RmYXNkZg"'
    )
    found = scan_text(text)
    assert any(f.kind in ("jwt", "apikey_literal") for f in found)


def test_scanner_user_path() -> None:
    from fw.secrets import scan_text

    found = scan_text("path = r'C:\\Users\\Maxim\\secret\\data'")
    assert any(f.kind == "user_path" for f in found)


def test_scanner_allowlist_env_example() -> None:
    from fw.secrets import scan_text

    assert scan_text("MOEX_ALGOPACK_KEY=") == []
    assert scan_text("# положите ключ как:  MOEX_ALGOPACK_KEY=<ключ>") == []


def test_scanner_clean_code() -> None:
    from fw.secrets import scan_text

    clean = "load_dotenv()\nkey = os.environ['MOEX_ALGOPACK_KEY']"
    assert scan_text(clean) == []
