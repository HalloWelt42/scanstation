"""Ereignisse für alle Zuhörer (Server-Sent Events): Zustand, Seite fertig, Stapel geändert, Fehler, Orte. Jeder
Zuhörer hat eine eigene begrenzte Schlange; wer nicht abholt, verliert die ältesten Ereignisse, nie der Scanner."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator

from .modelle import Ereignis

PLATZ = 200


class Ereignisse:
    def __init__(self) -> None:
        self._zuhoerer: set[asyncio.Queue[Ereignis]] = set()

    def melden(self, art: str, daten: dict) -> None:
        e = Ereignis(art=art, daten=daten)
        for q in list(self._zuhoerer):
            if q.full():
                with contextlib.suppress(asyncio.QueueEmpty):
                    q.get_nowait()
            q.put_nowait(e)

    @property
    def anzahl(self) -> int:
        return len(self._zuhoerer)

    async def hoeren(self) -> AsyncIterator[Ereignis]:
        q: asyncio.Queue[Ereignis] = asyncio.Queue(PLATZ)
        self._zuhoerer.add(q)
        try:
            while True:
                yield await q.get()
        finally:
            self._zuhoerer.discard(q)
