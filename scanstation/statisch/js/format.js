// Anzeige von Größen, Zeiten und Text. Größen mit drei Ziffern: 0,00 / 00,00 / 000,0, ab 1000 die nächste Einheit.
const EINHEITEN = ['Byte', 'KB', 'MB', 'GB', 'TB'];

export function groesse(bytes) {
  if (bytes == null) return '';
  let wert = bytes, i = 0;
  while (wert >= 1000 && i < EINHEITEN.length - 1) { wert /= 1000; i++; }
  if (i === 0) return `${bytes} Byte`;
  const stellen = wert >= 100 ? 1 : 2;
  return `${wert.toLocaleString('de-DE', { minimumFractionDigits: stellen, maximumFractionDigits: stellen })} ${EINHEITEN[i]}`;
}

const zwei = (n) => String(n).padStart(2, '0');

/** 15.12. 09:42 */
export function zeitpunkt(iso) {
  const d = new Date(iso);
  return `${zwei(d.getDate())}.${zwei(d.getMonth() + 1)}. ${zwei(d.getHours())}:${zwei(d.getMinutes())}`;
}

/** 09:43, gestern 18:05 oder 13.12. 08:12 */
export function wann(iso) {
  const d = new Date(iso), heute = new Date();
  const uhr = `${zwei(d.getHours())}:${zwei(d.getMinutes())}`;
  const tage = Math.round((new Date(heute.toDateString()) - new Date(d.toDateString())) / 864e5);
  if (tage === 0) return uhr;
  if (tage === 1) return `gestern ${uhr}`;
  return zeitpunkt(iso);
}

export const FARBE = { auto: 'Auto', farbe: 'Farbe', grau: 'Grau', sw: 'S/W' };

export function seitenZahl(n) { return n === 1 ? '1 Seite' : `${n} Seiten`; }

/** Text sicher in HTML einsetzen. */
export function h(text) {
  return String(text ?? '').replace(/[&<>"']/g, (z) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[z]);
}
