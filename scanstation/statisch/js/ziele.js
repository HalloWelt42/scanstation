// Wohin ein Stapel geht: "ablage" (bleibt nur hier), "app:<Name>" (eine App holt ihn ab) oder die Kennung eines
// Speicherorts. Name und Symbol für jede Art an einem Ort.
import { lage } from './lage.js';

export const NUR_HIER = 'ablage';

const ART = { ordner: 'Ordner', laufwerk: 'Laufwerk', smb: 'SMB-Freigabe', webdav: 'WebDAV' };

/** Ein Ordner unter /Volumes ist ein Laufwerk; so heißt und zeigt er sich auch. */
export function ortArt(ort) {
  return ort.art === 'ordner' && ort.adresse.startsWith('/Volumes/') ? 'laufwerk' : ort.art;
}

export function ortSymbol(ort) {
  return { ordner: 'fa-solid fa-laptop', laufwerk: 'fa-brands fa-usb', smb: 'fa-solid fa-server', webdav: 'fa-solid fa-cloud' }[ortArt(ort)];
}

export function ortArtName(ort) {
  return ART[ortArt(ort)];
}

export function istApp(ziel) {
  return ziel?.startsWith('app:');
}

export function ortZu(ziel) {
  return lage.orte.find((o) => o.kennung === ziel) ?? null;
}

/** { symbol, name } für Knopf, Menü und Liste. */
export function zielSicht(ziel) {
  if (!ziel || ziel === NUR_HIER) return { symbol: 'fa-solid fa-box-archive', name: 'Nur hier' };
  if (istApp(ziel)) return { symbol: 'fa-solid fa-cube', name: ziel.slice(4) };
  const ort = ortZu(ziel);
  return ort ? { symbol: ortSymbol(ort), name: ort.name } : { symbol: 'fa-solid fa-circle-question', name: 'Ort entfernt' };
}
