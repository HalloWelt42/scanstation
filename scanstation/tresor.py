"""Passwörter der Speicherorte. Am Mac im Schlüsselbund (keyring, ohne Befehlszeile, also nie in der Prozessliste),
ohne Schlüsselbund (Pi ohne Sitzung) in einer Datei mit Rechten 600 im Datenordner. Nie in einer Ausgabe."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Protocol

DIENSTNAME = "Scanstation"


class Tresor(Protocol):
    def lesen(self, kennung: str) -> str | None: ...
    def schreiben(self, kennung: str, passwort: str) -> None: ...
    def entfernen(self, kennung: str) -> None: ...


class Schluesselbund:
    def __init__(self) -> None:
        import keyring
        self._k = keyring

    def lesen(self, kennung: str) -> str | None:
        return self._k.get_password(DIENSTNAME, kennung)

    def schreiben(self, kennung: str, passwort: str) -> None:
        self._k.set_password(DIENSTNAME, kennung, passwort)

    def entfernen(self, kennung: str) -> None:
        try:
            self._k.delete_password(DIENSTNAME, kennung)
        except Exception:   # noqa: BLE001 - nicht vorhanden ist kein Fehler
            pass


class Dateitresor:
    def __init__(self, datei: Path) -> None:
        self._datei = datei

    def _alle(self) -> dict[str, str]:
        return json.loads(self._datei.read_text()) if self._datei.exists() else {}

    def _speichern(self, alle: dict[str, str]) -> None:
        tmp = self._datei.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(alle, f)
        tmp.replace(self._datei)

    def lesen(self, kennung: str) -> str | None:
        return self._alle().get(kennung)

    def schreiben(self, kennung: str, passwort: str) -> None:
        self._speichern(self._alle() | {kennung: passwort})

    def entfernen(self, kennung: str) -> None:
        alle = self._alle()
        if alle.pop(kennung, None) is not None:
            self._speichern(alle)


def tresor_waehlen(daten: Path) -> Tresor:
    """Schlüsselbund, wenn einer da ist; sonst die Datei. SCANSTATION_TRESOR=datei erzwingt die Datei (Tests, Pi)."""
    if os.environ.get("SCANSTATION_TRESOR") != "datei":
        try:
            import keyring
            from keyring.backends.fail import Keyring as Kein
            if not isinstance(keyring.get_keyring(), Kein):
                return Schluesselbund()
        except Exception:   # noqa: BLE001
            pass
    return Dateitresor(daten / "passwoerter.json")
