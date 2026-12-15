// Ein Ort für alles, was die Oberfläche von der Scanstation weiß. Geändert wird nur über setzen(); wer zeichnet,
// meldet sich mit beobachten() und bekommt danach jede Änderung.
const beobachter = new Set();

export const lage = {
  verbunden: false,     // Ereignisstrom steht
  stand: null,          // Name, Fassung, Adresse im Heimnetz
  zustand: null,        // Scanner, Einzug, Lage, Fortschritt
  faehigkeiten: null,   // was der Scanner kann; null ohne Scanner
  einstellungen: null,
  vorgabe: null,        // Scan-Einstellungen ab Werk
  stapelListe: [],      // alle Stapel, neueste zuerst
  gezeigt: null,        // Kennung des Stapels in der Ansicht Scannen; null heißt: der aktuelle
  orte: [],
  apps: [],
  ansicht: 'scannen',
};

export function setzen(teil) {
  Object.assign(lage, teil);
  for (const b of beobachter) b(lage, teil);
}

export function beobachten(b) {
  beobachter.add(b);
}

/** Stapel, den die Ansicht Scannen zeigt: ein geöffneter aus der Ablage oder der, in den gerade gescannt wird. */
export function gezeigterStapel() {
  const kennung = lage.gezeigt ?? lage.zustand?.aktueller_stapel;
  return lage.stapelListe.find((s) => s.kennung === kennung) ?? null;
}

/** Einen Stapel in der Liste ersetzen, neu aufnehmen (vorne) oder entfernen. */
export function stapelEinsetzen(stapel, { geloescht = false } = {}) {
  const rest = lage.stapelListe.filter((s) => s.kennung !== stapel.kennung);
  const liste = geloescht ? rest : [stapel, ...rest].sort((a, b) => (a.beginn < b.beginn ? 1 : -1));
  setzen({ stapelListe: liste, gezeigt: geloescht && lage.gezeigt === stapel.kennung ? null : lage.gezeigt });
}

export function scanLaeuft() {
  return lage.zustand?.lage === 'scannt';
}
