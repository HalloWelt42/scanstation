"""Einstellungen in einer Datei im Datenordner (einstellungen.json), geschrieben in einem Zug. Passwörter stehen nie
hier, sondern im Tresor."""

from __future__ import annotations

from pathlib import Path

from .modelle import Einstellungen


class Einstellungsquelle:
    def __init__(self, datei: Path):
        self.datei = datei
        self._stand = Einstellungen.model_validate_json(datei.read_text()) if datei.exists() else Einstellungen()

    def aktuell(self) -> Einstellungen:
        return self._stand.model_copy(deep=True)

    def speichern(self, neu: Einstellungen) -> Einstellungen:
        tmp = self.datei.with_suffix(".tmp")
        tmp.write_text(neu.model_dump_json(indent=1))
        tmp.replace(self.datei)
        self._stand = neu.model_copy(deep=True)
        return self.aktuell()
