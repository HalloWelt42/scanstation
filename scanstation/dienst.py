"""Start als eigenständiges Programm, etwa gebündelt in der Mac-App: `python -m scanstation.dienst --port 8583`.

Ohne Angaben gilt, was auch das Stellwerk nimmt: nur am Mac (127.0.0.1), Port 8583. Die Mac-App gibt Adresse und Port
aus ihrer Einstellung mit; ob andere Geräte die Schnittstelle nutzen dürfen, entscheidet der Schalter unter Anbinden.
"""

from __future__ import annotations

import argparse
import logging

import uvicorn

from .main import app_bauen

VORGABE_HOST = "127.0.0.1"
VORGABE_PORT = 8583
ENDE_FRIST_S = 2


def main(argumente: list[str] | None = None) -> None:
    teile = argparse.ArgumentParser(prog="scanstation-dienst", description="Dienst der Scanstation")
    teile.add_argument("--host", default=VORGABE_HOST, help="Adresse, an der der Dienst lauscht")
    teile.add_argument("--port", type=int, default=VORGABE_PORT, help="Port des Dienstes")
    a = teile.parse_args(argumente)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    # Offene Ereignisströme (jede Oberfläche hält einen) enden sonst nie; nach der Frist schließt uvicorn sie, und das
    # Herunterfahren (laufenden Scan beenden, Apps speichern) läuft sicher vor der harten Frist der Mac-App.
    uvicorn.run(app_bauen(), host=a.host, port=a.port, log_level="info", access_log=False,
                timeout_graceful_shutdown=ENDE_FRIST_S)


if __name__ == "__main__":
    main()
