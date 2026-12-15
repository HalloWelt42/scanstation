// Holt den Stand von der Schnittstelle in die Lage. Ein Teil, der gerade nicht geht, behält seinen alten Wert;
// Störungen meldet der Ereignisstrom.
import { api, EIGENE_APP } from './schnittstelle.js';
import { lage, setzen } from './lage.js';

const ohneFehler = (versprechen, ersatz) => versprechen.catch(() => ersatz);

export async function appsLaden() {
  const apps = await ohneFehler(api.apps(), lage.apps);
  setzen({ apps: apps.map((a) => ({ ...a, eigene: a.name === EIGENE_APP })) });
}

export async function orteLaden() {
  setzen({ orte: await ohneFehler(api.orte(), lage.orte) });
}

export async function faehigkeitenLaden() {
  setzen({ faehigkeiten: await ohneFehler(api.faehigkeiten(), null) });
}

export async function stapelLaden(kennung) {
  return ohneFehler(api.stapel(kennung), null);
}

export async function allesLaden() {
  const [stand, zustand, einstellungen, vorgabe, stapelListe] = await Promise.all([
    api.stand(), api.zustand(), api.einstellungen(), api.vorgabe(), api.stapelListe()]);
  setzen({ stand, zustand, einstellungen, vorgabe, stapelListe });
  await Promise.all([faehigkeitenLaden(), orteLaden(), appsLaden()]);
}
