// Ansicht Gerät: was der Scanner ist und was er kann, so wie er es selbst über eSCL meldet.
import { lage } from '../lage.js';
import { FARBE, h, seitenZahl } from '../format.js';

const $ = (s) => document.querySelector(s);
const WEG = { usb: 'USB an diesem Mac', wlan: 'WLAN im Heimnetz', hand: 'fest eingetragene Adresse' };

function zustandZeichnen() {
  const z = lage.zustand, feld = $('#geraet-zustand');
  const [art, text] = !z?.geraet ? ['aus', 'nicht da']
    : z.lage === 'scannt' ? ['info', 'scannt']
      : z.lage === 'stoerung' ? ['warn', 'Störung']
        : z.lage === 'beschaeftigt' ? ['info', 'beschäftigt'] : ['gut', 'bereit'];
  feld.className = `zustand ${art}`;
  feld.textContent = text;
}

function angabenZeichnen() {
  const f = lage.faehigkeiten, g = lage.zustand?.geraet;
  $('#geraet-titel').textContent = f?.modell || g?.name || 'Scanner';
  const seiten = lage.stapelListe.reduce((n, s) => n + s.anzahl, 0);
  const zeilen = [
    ['Hersteller', f?.hersteller],
    ['Firmware', f?.firmware, true],
    ['Protokoll', f?.escl ? `eSCL ${f.escl}, ohne Treiber` : null],
    ['Verbunden über', g?.zugaenge.filter((z) => z.erreichbar).map((z) => WEG[z.weg] ?? z.weg).join(', ') || null],
    ['Name im Netz', g?.netzname],
    ['Scans bisher', lage.stapelListe.length ? `${seitenZahl(seiten)} in ${lage.stapelListe.length === 1 ? 'einem Stapel' : `${lage.stapelListe.length} Stapeln`}` : null, true],
  ].filter(([, wert]) => wert);
  $('#angaben').innerHTML = zeilen.length
    ? zeilen.map(([name, wert, zahl]) => `<dt>${name}</dt><dd${zahl ? ' class="zahl"' : ''}>${h(wert)}</dd>`).join('')
    : '<dt>Scanner</dt><dd>nicht gefunden</dd>';
  const verwaltung = $('#verwaltung');
  verwaltung.hidden = !g?.verwaltung;
  if (g?.verwaltung) verwaltung.href = g.verwaltung;
}

function zahlDe(mm) {
  return mm.toLocaleString('de-DE', { maximumFractionDigits: 2 });
}

function faehigZeichnen() {
  const f = lage.faehigkeiten;
  if (!f) {
    $('#faehig').innerHTML = '<div class="sc-leer"><i class="fa-solid fa-plug-circle-xmark"></i><b>Kein Scanner da</b><span>Sobald er erreichbar ist, steht hier, was er kann.</span></div>';
    return;
  }
  const dpi = [...f.dpi].sort((a, b) => a - b);
  const farben = ['farbe', 'grau', 'sw'].filter((x) => f.farben.includes(x)).map((x) => FARBE[x]).join(', ');
  const formate = [['image/jpeg', 'JPEG'], ['application/pdf', 'PDF']].filter(([art]) => f.formate.includes(art)).map(([, name]) => name).join(' & ');
  const eintraege = [
    f.beidseitig && ['fa-copy', 'Beidseitig', 'beide Seiten in einem Durchgang'],
    dpi.length && ['fa-expand', dpi.length > 1 ? `${dpi[0]} bis ${dpi.at(-1)} dpi` : `${dpi[0]} dpi`, `${dpi.length} Stufen`],
    farben && ['fa-palette', farben, 'oder selbst erkennen'],
    formate && ['fa-file-pdf', formate, 'je Seite oder als Ganzes'],
    f.leere_seiten && ['fa-eraser', 'Leere Seiten', 'lässt der Scanner weg'],
    f.zuschnitt && ['fa-crop-simple', 'Zuschnitt', 'Rand weg, gerade gerückt'],
    f.doppeleinzug && ['fa-clone', 'Doppeleinzug', 'meldet zwei Blätter auf einmal'],
    ['fa-ruler-horizontal', `${zahlDe(f.breite_mm / 10)} cm breit`, 'größte Blattbreite'],
    f.laenge_max_mm > 400 && ['fa-ruler-vertical', 'Lange Blätter', `einseitig bis ${zahlDe(f.laenge_max_mm / 1000)} m`],
  ].filter(Boolean);
  $('#faehig').innerHTML = eintraege.map(([sym, titel, satz]) =>
    `<div><i class="fa-solid ${sym}"></i><div><b>${h(titel)}</b><span>${h(satz)}</span></div></div>`).join('');
}

export function zeichnen() {
  zustandZeichnen();
  angabenZeichnen();
  faehigZeichnen();
}

export function einrichten() {}
