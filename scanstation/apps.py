"""Welche Apps die Scanstation nutzen: jede Anfrage mit dem Kopf `X-Scanstation-App: <Name>` zählt. Nur zur Übersicht
in "Anbinden", kein Zugangsschutz (die Scanstation ist offen im Heimnetz)."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from .modelle import App

KOPF = "x-scanstation-app"
EIGENE = "Scanstation"
_NAME = re.compile(r"^[\w .:-]{1,60}$")


class Apps:
    def __init__(self, datei: Path):
        self.datei = datei
        self._apps: dict[str, App] = {}
        if datei.exists():
            for roh in json.loads(datei.read_text()):
                a = App.model_validate(roh)
                self._apps[a.name] = a
        self._ungespeichert = 0

    def gesehen(self, name: str, aktion: str) -> None:
        name = name.strip()
        if name == EIGENE or not _NAME.match(name):
            return
        alt = self._apps.get(name)
        self._apps[name] = App(name=name, zuletzt=datetime.now().astimezone(), anfragen=(alt.anfragen if alt else 0) + 1,
                               letzte_aktion=aktion[:80])
        self._ungespeichert += 1
        if alt is None or self._ungespeichert >= 20 or not aktion.startswith("GET"):
            self.speichern()

    def speichern(self) -> None:
        if not self._ungespeichert:
            return
        tmp = self.datei.with_suffix(".tmp")
        tmp.write_text(json.dumps([a.model_dump(mode="json") for a in self._apps.values()], indent=1))
        tmp.replace(self.datei)
        self._ungespeichert = 0

    def alle(self) -> list[App]:
        return sorted(self._apps.values(), key=lambda a: a.zuletzt, reverse=True)
