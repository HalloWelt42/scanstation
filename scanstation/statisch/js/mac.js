// Was nur in der Mac-App geht: Ordner im Finder zeigen. Im Browser fehlt die Brücke, dann zeigt die Oberfläche
// die Tasten gar nicht erst.
import { melden } from './meldungen.js';

const bruecke = window.__TAURI_INTERNALS__;
export const amMac = Boolean(bruecke);

async function rufen(befehl, werte) {
  try { await bruecke.invoke(befehl, werte); }
  catch (f) { melden(String(f), { fehler: true }); }
}

/** Zeigt einen Ordner oder eine Datei im Finder; auch ~/… und smb://… */
export const imFinder = (pfad) => rufen('finder_zeigen', { pfad });

/** Zeigt einen Stapel im Finder: dort, wo er zuletzt abgelegt wurde, sonst in der Ablage der Scanstation. */
export function stapelImFinder(stapel) {
  const abgelegt = [...stapel.abgelegt].reverse().find((a) => a.pfad.startsWith('/') || a.pfad.startsWith('smb://'));
  return abgelegt ? imFinder(abgelegt.pfad) : rufen('stapel_zeigen', { kennung: stapel.kennung });
}

/** Ein Speicherort lässt sich im Finder zeigen, wenn er ein Ordner oder eine SMB-Freigabe ist. */
export const ortImFinderMoeglich = (ort) => amMac && (ort.art === 'ordner' || ort.art === 'smb');
