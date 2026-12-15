// Zugang zur Schnittstelle /api/v1 der eigenen Scanstation. Die Oberfläche ist eine App wie jede andere: sie nutzt nur,
// was docs/SCHNITTSTELLE.md beschreibt.
const BASIS = '/api/v1';
/** Name, unter dem sich diese Oberfläche meldet; in der Liste der angebundenen Apps steht sie nicht. */
export const EIGENE_APP = 'Scanstation';
const KOPF = { 'X-Scanstation-App': EIGENE_APP };

export class Fehler extends Error {
  constructor(status, detail, daten) {
    super(typeof detail === 'string' ? detail : 'Die Scanstation hat die Anfrage abgelehnt');
    this.status = status;
    this.daten = daten;
  }
}

async function rufe(methode, pfad, rumpf, abfrage) {
  const ziel = new URL(BASIS + pfad, location.origin);
  for (const [k, v] of Object.entries(abfrage || {})) if (v !== undefined && v !== null) ziel.searchParams.set(k, v);
  let antwort;
  try {
    antwort = await fetch(ziel, {
      method: methode,
      headers: rumpf === undefined ? KOPF : { ...KOPF, 'Content-Type': 'application/json' },
      body: rumpf === undefined ? undefined : JSON.stringify(rumpf),
    });
  } catch {
    throw new Fehler(0, 'Die Scanstation antwortet nicht. Läuft sie noch?');
  }
  const daten = (antwort.headers.get('content-type') || '').includes('json') ? await antwort.json() : null;
  if (!antwort.ok) throw new Fehler(antwort.status, daten?.detail, daten);
  return daten;
}

const k = encodeURIComponent;
export const api = {
  stand: () => rufe('GET', '/stand'),
  zustand: () => rufe('GET', '/zustand'),
  faehigkeiten: () => rufe('GET', '/faehigkeiten'),
  einstellungen: () => rufe('GET', '/einstellungen'),
  vorgabe: () => rufe('GET', '/einstellungen/vorgabe'),
  aendern: (teil) => rufe('PATCH', '/einstellungen', teil),
  scannen: (anfrage = {}) => rufe('POST', '/scans', anfrage),
  abbrechen: () => rufe('DELETE', '/scans/aktuell'),
  stapelListe: () => rufe('GET', '/stapel'),
  stapel: (id) => rufe('GET', `/stapel/${k(id)}`),
  neuerStapel: () => rufe('POST', '/stapel'),
  drehen: (id, n, grad = 90) => rufe('POST', `/stapel/${k(id)}/seiten/${n}/drehen`, { grad }),
  ordnen: (id, seiten) => rufe('PUT', `/stapel/${k(id)}/reihenfolge`, { seiten }),
  zielSetzen: (id, ziel) => rufe('PUT', `/stapel/${k(id)}/ziel`, { ziel }),
  abschliessen: (id) => rufe('POST', `/stapel/${k(id)}/abschliessen`),
  ablegen: (id, ort) => rufe('POST', `/stapel/${k(id)}/ablegen`, undefined, { ort }),
  stapelLoeschen: (id, bestaetigt) => rufe('DELETE', `/stapel/${k(id)}`, undefined, { bestaetigt: bestaetigt || undefined }),
  seitenLoeschen: (id, nummern, bestaetigt) =>
    rufe('DELETE', `/stapel/${k(id)}/seiten`, undefined, { nummern: nummern.join(','), bestaetigt: bestaetigt || undefined }),
  orte: () => rufe('GET', '/orte'),
  ortPruefen: (daten) => rufe('POST', '/orte/pruefen', daten),
  ortNeu: (daten) => rufe('POST', '/orte', daten),
  ortAendern: (id, daten) => rufe('PUT', `/orte/${k(id)}`, daten),
  ortVorschlaege: (art) => rufe('GET', '/orte/vorschlaege', undefined, { art }),
  ordner: (pfad) => rufe('GET', '/orte/ordner', undefined, { pfad: pfad || undefined }),
  ordnerNeu: (pfad, name) => rufe('POST', '/orte/ordner', { pfad, name }),
  ortEntfernen: (id, bestaetigt) => rufe('DELETE', `/orte/${k(id)}`, undefined, { bestaetigt: bestaetigt || undefined }),
  apps: () => rufe('GET', '/apps'),
};

export const adressen = {
  seite: (id, n) => `${BASIS}/stapel/${k(id)}/seiten/${n}`,
  vorschau: (id, n, stand = '') => `${BASIS}/stapel/${k(id)}/vorschau/${n}${stand ? `?v=${k(stand)}` : ''}`,
  pdf: (id) => `${BASIS}/stapel/${k(id)}/pdf`,
};

/** Ereignisse der Scanstation; der Browser verbindet sich nach einem Abbruch selbst neu. */
export function ereignisseHoeren(beiEreignis, beiVerbindung) {
  const quelle = new EventSource(`${BASIS}/ereignisse`);
  for (const art of ['zustand', 'seite', 'stapel', 'fehler', 'orte']) {
    quelle.addEventListener(art, (e) => beiEreignis(art, JSON.parse(e.data)));
  }
  quelle.onopen = () => beiVerbindung(true);
  quelle.onerror = () => beiVerbindung(false);
  return quelle;
}
