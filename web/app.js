import { derouler, enLettre, enNombre, normaliser, preparerPaquet, suivante, JOKER_A, JOKER_B } from './solitaire.js';
import { TEXTES } from './textes.js';

const $ = (id) => document.getElementById(id);
const SVG = 'http://www.w3.org/2000/svg';
const FORMES = [
  'M12 2a4.6 4.6 0 0 1 3.9 7.1A4.7 4.7 0 1 1 13 17c.2 2 1 3.6 2.2 5H8.8c1.2-1.4 2-3 2.2-5A4.7 4.7 0 1 1 8.1 9.1 4.6 4.6 0 0 1 12 2Z',
  'M12 1.5 20 12 12 22.5 4 12Z',
  'M12 21C5 15 2 11.5 2 7.8 2 4.6 4.4 2.5 7.1 2.5 9.2 2.5 11 3.7 12 5.6 13 3.7 14.8 2.5 16.9 2.5 19.6 2.5 22 4.6 22 7.8 22 11.5 19 15 12 21Z',
  'M12 2C6 7.5 3 10.6 3 14c0 2.7 2 4.6 4.4 4.6 1.6 0 2.9-.8 3.7-2-.1 2.3-.9 4-2.3 5.4h6.4c-1.4-1.4-2.2-3.1-2.3-5.4.8 1.2 2.1 2 3.7 2C19 18.6 21 16.7 21 14c0-3.4-3-6.5-9-12Z',
];
const calme = matchMedia('(prefers-reduced-motion: reduce)');

let langue = new URLSearchParams(location.search).get('lang') || (navigator.language.startsWith('fr') ? 'fr' : 'en');
if (!TEXTES[langue]) langue = 'fr';
let t = TEXTES[langue];
let sens = 1;
let etapes = [];
let k = 0; // étape affichée
let lecture = 0;
let geo;
const cartes = new Map(); // numéro → { g, x, y }

const nomCarte = (c) => (c === JOKER_A ? t.joker('A') : c === JOKER_B ? t.joker('B') : t.carte(t.rangsLongs[(c - 1) % 13], t.familles[Math.floor((c - 1) / 13)]));

function creer(nom, attributs, parent) {
  const e = document.createElementNS(SVG, nom);
  for (const [a, v] of Object.entries(attributs)) e.setAttribute(a, v);
  parent?.append(e);
  return e;
}

// ── Ruban ──────────────────────────────────────────────────────────────

function mesurer() {
  const l = $('ruban').clientWidth;
  const rangs = l >= 960 ? 1 : l >= 560 ? 2 : 3;
  const parRang = 54 / rangs;
  const large = rangs === 1 ? 58 : rangs === 2 ? 52 : 42;
  const pas = (l - large) / (parRang - 1);
  const haut = rangs === 1 ? 112 : Math.round(large * 1.5);
  const levee = rangs === 1 ? 30 : 12;
  const y0 = levee + 30;
  const entre = haut + levee * 2 + 4;
  geo = { l, rangs, parRang, large, pas, haut, levee, y0, entre, total: y0 + entre * (rangs - 1) + haut + levee + (rangs === 1 ? 24 : 4) };
}

function dessinerCartes() {
  const svg = $('ruban');
  mesurer();
  svg.setAttribute('viewBox', `0 0 ${geo.l} ${geo.total}`);
  svg.setAttribute('height', geo.total);
  svg.replaceChildren();
  cartes.clear();
  const { large, haut, pas } = geo;
  const corps = Math.max(11.5, Math.min(16, pas * 0.66));
  const signe = Math.min(16, pas * 0.68);
  const cx = Math.min(pas, 26) / 2 + 0.5;
  creer('g', { id: 'notes' }, svg);
  for (let c = 1; c <= 54; c++) {
    const joker = c >= JOKER_A;
    const famille = Math.floor((c - 1) / 13);
    const encre = c === JOKER_B || famille === 1 || famille === 2 ? 'r' : 'n';
    const g = creer('g', { class: joker ? 'joker' : 'carte' }, svg);
    creer('rect', { width: large, height: haut, rx: 4, class: joker ? `fond ${encre}` : 'fond' }, g);
    creer('text', { x: cx, y: corps + 5, 'font-size': corps, 'text-anchor': 'middle', class: encre }, g).textContent = joker ? (c === JOKER_A ? 'A' : 'B') : t.rangs[(c - 1) % 13];
    if (joker) {
      creer('text', { transform: `translate(${cx + corps * 0.32} ${haut - 6}) rotate(-90)`, 'font-size': Math.min(13, corps * 0.86) }, g).textContent = 'Joker';
    } else {
      const poser = (x, y, d) => creer('path', { d: FORMES[famille], class: encre, transform: `translate(${x - d / 2} ${y - d / 2}) scale(${d / 24})` }, g);
      poser(cx, corps + 13 + signe / 2, signe);
      poser(pas + (large - pas) / 2, haut - (large - pas) / 2 - 2, (large - pas) * 0.62); // visible sur la dernière carte
    }
    cartes.set(c, { g, x: 0, y: 0 });
  }
}

function cible(ordre, haut, bas) {
  const h = new Set(haut);
  const b = new Set(bas);
  return new Map(ordre.map((c, i) => {
    const rang = Math.floor(i / geo.parRang);
    return [c, [(i % geo.parRang) * geo.pas, geo.y0 + rang * geo.entre + (h.has(c) ? -geo.levee : b.has(c) ? geo.levee : 0)]];
  }));
}

const placer = (o, x, y) => { o.x = x; o.y = y; o.g.setAttribute('transform', `translate(${x.toFixed(2)} ${y.toFixed(2)})`); };

/** Ordre d'empilement : le dessous du paquet au-dessus, les cartes en mouvement par-dessus tout. */
function empiler(ordre, devant = []) {
  const d = new Set(devant);
  $('ruban').append(...[...ordre.filter((c) => !d.has(c)), ...ordre.filter((c) => d.has(c))].map((c) => cartes.get(c).g));
}

let marche = 0;
function glisser(but, duree) {
  const jeton = marche;
  if (!duree || calme.matches || document.hidden) {
    for (const [c, [x, y]] of but) placer(cartes.get(c), x, y);
    return Promise.resolve(true);
  }
  const depart = new Map([...but.keys()].map((c) => [c, [cartes.get(c).x, cartes.get(c).y]]));
  return new Promise((fini) => {
    const t0 = performance.now();
    const pas = (maintenant) => {
      if (jeton !== marche) return fini(false);
      const u = Math.min(1, Math.max(0, (maintenant - t0) / duree));
      const e = u < 0.5 ? 4 * u ** 3 : 1 - (-2 * u + 2) ** 3 / 2;
      for (const [c, [x, y]] of but) {
        const [a, b] = depart.get(c);
        if (a !== x || b !== y) placer(cartes.get(c), a + (x - a) * e, b + (y - b) * e);
      }
      if (u < 1) requestAnimationFrame(pas); else fini(true);
    };
    requestAnimationFrame(pas);
  });
}

function annoter(e) {
  const g = document.getElementById('notes');
  g.replaceChildren();
  const texte = (x, y, ancre, classe, contenu) => { creer('text', { x, y, 'text-anchor': ancre, class: classe }, g).textContent = contenu; };
  const accolade = (cartesVisees, dessous) => {
    if (geo.rangs > 1 || cartesVisees.length < 2) return;
    const places = cartesVisees.map((c) => e.paquet.indexOf(c));
    const x1 = Math.min(...places) * geo.pas + 1;
    const x2 = Math.max(...places) * geo.pas + geo.large - 1;
    const y = dessous ? geo.y0 + geo.haut + geo.levee + 5 : geo.y0 - geo.levee - 5;
    const d = dessous ? 5 : -5;
    creer('path', { class: 'accolade', d: `M${x1} ${y}v${d}H${x2}v${-d}` }, g);
    texte((x1 + x2) / 2, dessous ? y + 19 : y - 9, 'middle', 'compte', t.cartes(cartesVisees.length));
  };
  if (e.op === 0) {
    texte(0, geo.y0 - 12, 'start', 'repere', t.dessus);
    texte(geo.l, geo.y0 - 12, 'end', 'repere', t.dessous);
  }
  if (e.op === 3) { accolade(e.haut, false); accolade(e.bas, true); }
  if (e.op === 4) accolade(e.haut, false);
  if (e.op === 5 && geo.rangs === 1) {
    if (e.place > 5) {
      const x2 = (e.place - 1) * geo.pas + geo.pas - 2;
      creer('path', { class: 'accolade', d: `M1 ${geo.y0 - 6}v-5H${x2}v5` }, g);
      texte(x2 / 2, geo.y0 - 17, 'middle', 'compte', t.cartes(e.place));
    }
    const x = e.place * geo.pas + geo.large / 2;
    texte(Math.max(8, Math.min(x, geo.l - 8)), geo.y0 - geo.levee - 9, 'middle', 'compte', e.valeur ?? 'Joker');
  }
}

/** Affiche l'étape n. duree = 0 : sans mouvement ; direct = sans soulever d'abord les cartes. */
async function aller(n, duree, direct = false) {
  marche++;
  const avant = etapes[k].paquet;
  k = Math.max(0, Math.min(n, etapes.length - 1));
  const e = etapes[k];
  ecrire();
  document.getElementById('notes').replaceChildren();
  if (duree && !direct && e.op) {
    empiler(avant, avant !== e.paquet ? [...e.bas, ...e.haut] : []);
    if (!(await glisser(cible(avant, e.haut, e.bas), duree * 0.4))) return;
    if (e.op === 5) empiler(e.paquet);
    if (!(await glisser(cible(e.paquet, e.haut, e.bas), e.op === 5 ? 0 : duree * 0.6))) return;
  } else if (!(await glisser(cible(e.paquet, e.haut, e.bas), duree))) return;
  empiler(e.paquet);
  annoter(e);
}

// ── Textes et feuille ──────────────────────────────────────────────────

function calcul(e) {
  const a = enNombre(e.clair);
  const brut = a + sens * e.valeur;
  const suite = brut > 26 ? ` ; ${brut} − 26 = ${brut - 26}` : brut < 1 ? ` ; ${brut < 0 ? `−${-brut}` : 0} + 26 = ${brut + 26}` : '';
  const total = brut < 0 ? `−${-brut}` : brut;
  const signe = langue === 'en' ? suite.replace(' ;', ';') : suite;
  return `${e.clair} (${a}) ${sens > 0 ? '+' : '−'} ${e.valeur} = ${total}${signe}, ${t.donc} ${enLettre(e.resultat)}.`;
}

function ecrire() {
  const e = etapes[k];
  const texte = normaliser($('message').value);
  const faites = etapes.slice(0, k + 1).filter((x) => x.resultat);
  const phrase = $('phrase');
  phrase.setAttribute('aria-live', lecture ? 'off' : 'polite');
  phrase.textContent = !texte ? t.vide : e.op ? t.phrases[e.op](e, nomCarte, e.valeur ? calcul(e) : '') : t.depart($('cle').value.trim());
  $('operations').querySelectorAll('li').forEach((li, i) => (i + 1 === e.op ? li.setAttribute('aria-current', 'step') : li.removeAttribute('aria-current')));
  $('ruban').setAttribute('aria-label', t.ruban(nomCarte(e.paquet[0]), nomCarte(e.paquet.at(-1))));

  const cases = $('grille');
  cases.querySelectorAll('b').forEach((b) => {
    const i = Number(b.dataset.i);
    b.classList.toggle('ici', i === e.lettre && k < etapes.length - 1);
    if (b.dataset.l === '1') b.textContent = faites[i]?.valeur ?? '';
    if (b.dataset.l === '2') b.textContent = faites[i] ? enLettre(faites[i].resultat) : '';
  });
  const resultat = faites.map((x) => enLettre(x.resultat)).join('');
  $('sortie').textContent = sens > 0 ? resultat.replace(/(.{5})(?=.)/g, '$1 ') : resultat;
  const fin = k === etapes.length - 1;
  const actif = document.activeElement;
  $('tout').disabled = $('apres').disabled = !texte || fin;
  $('lecture').disabled = !texte || fin;
  $('avant').disabled = $('debut').disabled = k === 0;
  $('copier').disabled = $('inverser').disabled = !texte || !fin;
  $('copier').textContent = sens > 0 ? t.copier : t.copierClair;
  // Un bouton qui se désactive perdrait le focus : le clavier repartirait du haut de la page.
  if (actif?.disabled) $(k ? 'avant' : 'apres').focus({ preventScroll: true });
}

function tracerFeuille() {
  const texte = normaliser($('message').value);
  const grille = $('grille');
  const cote = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--case'));
  const place = grille.parentElement.clientWidth - 2 * (innerWidth < 620 ? 16 : cote);
  const noms = innerWidth < 620 ? 2 : 3;
  const parLigne = Math.max(5, Math.floor((Math.floor(place / cote) - noms) / 5) * 5);
  const lignes = sens > 0 ? [t.clair, t.flux, t.chiffre] : [t.chiffre, t.flux, t.clair];
  grille.replaceChildren();
  grille.style.width = `${Math.floor(place / cote) * cote}px`;
  for (let d = 0; d < Math.max(1, texte.length); d += parLigne) {
    if (d) grille.append(Object.assign(document.createElement('div'), { className: 'blanc' }));
    lignes.forEach((nom, l) => {
      const ligne = document.createElement('div');
      ligne.className = `ligne${l === 1 ? ' flux' : ''}${nom === t.chiffre ? ' chiffre' : ''}${l === 2 ? ' derniere' : ''}`;
      const etiquette = Object.assign(document.createElement('span'), { className: 'nom', textContent: nom });
      etiquette.style.width = `${noms * cote}px`;
      ligne.append(etiquette);
      [...texte.slice(d, d + parLigne)].forEach((c, i) => {
        const b = document.createElement('b');
        b.dataset.i = d + i;
        b.dataset.l = l;
        if (!l) b.textContent = c;
        ligne.append(b);
      });
      grille.append(ligne);
    });
  }
}

function calculer(duree = 0) {
  arreter();
  etapes = derouler($('message').value, $('cle').value, sens);
  k = 0;
  tracerFeuille();
  $('bilan').textContent = '';
  return aller(0, duree, true);
}

function traduire() {
  t = TEXTES[langue];
  document.documentElement.lang = langue;
  document.title = t.page;
  document.querySelectorAll('[data-t]').forEach((e) => { e.textContent = t[e.dataset.t]; });
  document.querySelector('[data-h=pied]').innerHTML = t.pied;
  $('langue').textContent = t.autreLangue;
  $('langue').lang = langue === 'fr' ? 'en' : 'fr';
  $('operations').replaceChildren(...t.ops.map((nom, i) => {
    const li = document.createElement('li');
    li.append(`${i + 1} `, Object.assign(document.createElement('span'), { textContent: nom }));
    return li;
  }));
  libellesSens();
}

function libellesSens() {
  $('nom-message').textContent = sens > 0 ? t.message : t.messageChiffre;
  $('tout').textContent = sens > 0 ? t.tout : t.toutInverse;
  $('lecture').textContent = lecture ? t.pause : t.lire;
  $('inverser').textContent = sens > 0 ? t.inverser : t.inverserClair;
}

function redessiner() {
  marche++;
  dessinerCartes();
  tracerFeuille();
  aller(k, 0);
}

// ── Commandes ──────────────────────────────────────────────────────────

function arreter() {
  lecture = 0;
  $('lecture').textContent = t.lire;
}

async function lireTout() {
  const jeton = (lecture = performance.now());
  $('lecture').textContent = t.pause;
  while (lecture === jeton && k < etapes.length - 1) {
    const n = k + 1;
    await aller(n, 380);
    if (k !== n) break;
    await new Promise((f) => setTimeout(f, calme.matches ? 700 : etapes[n].op === 5 ? 420 : 60));
  }
  if (lecture === jeton) { arreter(); ecrire(); }
}

const manuel = (n, duree, direct) => { arreter(); return aller(n, duree, direct); };
$('apres').onclick = () => manuel(k + 1, 750);
$('avant').onclick = () => manuel(k - 1, 400, true);
$('debut').onclick = () => manuel(0, 600, true);
$('lecture').onclick = () => (lecture ? (arreter(), ecrire()) : lireTout());
$('message').oninput = () => calculer();
$('cle').oninput = () => calculer(450);
$('saisie').onsubmit = (ev) => { ev.preventDefault(); manuel(etapes.length - 1, 600, true); };
document.querySelectorAll('[name=sens]').forEach((r) => { r.onchange = () => { sens = Number(r.value); libellesSens(); calculer(300); }; });
$('copier').onclick = async () => {
  await navigator.clipboard.writeText($('sortie').textContent);
  $('copier').textContent = t.copie;
  setTimeout(ecrire, 1600);
};
$('inverser').onclick = () => {
  $('message').value = $('sortie').textContent;
  sens = -sens;
  document.querySelector(`[name=sens][value="${sens}"]`).checked = true;
  libellesSens();
  calculer(600);
};
$('langue').onclick = () => {
  langue = langue === 'fr' ? 'en' : 'fr';
  history.replaceState(null, '', `?lang=${langue}`);
  arreter();
  traduire();
  redessiner();
};
$('mesurer').onclick = async () => {
  const N = 200000;
  $('mesurer').disabled = true;
  $('bilan').textContent = t.encours;
  let paquet = preparerPaquet($('cle').value);
  let precedente = 0;
  let egales = 0;
  for (let i = 0; i < N; i++) {
    const r = suivante(paquet);
    paquet = r.paquet;
    if (r.valeur === precedente) egales++;
    precedente = r.valeur;
    if (i % 8000 === 7999) await new Promise((f) => setTimeout(f));
  }
  const pays = langue === 'fr' ? 'fr-FR' : 'en-GB';
  $('bilan').textContent = t.bilan(egales.toLocaleString(pays), (N / egales).toLocaleString(pays, { maximumFractionDigits: 1 }));
  $('mesurer').disabled = false;
};
addEventListener('keydown', (ev) => {
  if (ev.target.matches('input') || ev.ctrlKey || ev.metaKey || ev.altKey) return;
  if (ev.key === 'ArrowRight' && !$('apres').disabled) $('apres').click();
  if (ev.key === 'ArrowLeft' && !$('avant').disabled) $('avant').click();
});
let largeur = innerWidth;
addEventListener('resize', () => { if (innerWidth !== largeur) { largeur = innerWidth; arreter(); redessiner(); } });

traduire();
dessinerCartes();
calculer();
document.fonts.ready.then(tracerFeuille).then(ecrire);
