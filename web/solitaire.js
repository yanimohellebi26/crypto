// Chiffre Solitaire (Pontifex) de Bruce Schneier. Même découpage que core/ en Python :
// un paquet est un tableau de 54 nombres, le dessus en premier.
// 1-13 trèfles, 14-26 carreaux, 27-39 cœurs, 40-52 piques, 53 joker A, 54 joker B.

export const JOKER_A = 53;
export const JOKER_B = 54;
const TAILLE = 54;

export const paquetNeuf = () => Array.from({ length: TAILLE }, (_, i) => i + 1);

const estJoker = (c) => c >= JOKER_A;
const valeurCoupe = (c) => Math.min(c, 53); // les deux jokers valent 53
const valeurLettre = (c) => (c > 26 ? c - 26 : c);

/** Garde les lettres A à Z, sans accent, en majuscules. */
export function normaliser(texte) {
  return texte
    .replace(/œ/g, 'oe').replace(/Œ/g, 'OE').replace(/æ/g, 'ae').replace(/Æ/g, 'AE')
    .normalize('NFD').replace(/\p{Mn}/gu, '')
    .toUpperCase()
    .replace(/[^A-Z]/g, '');
}

export const enNombre = (lettre) => lettre.charCodeAt(0) - 64;
export const enLettre = (n) => String.fromCharCode(n + 64);

/** Le paquet est une boucle : une carte qui dépasse le dessous repasse sous la première. */
function descendre(paquet, carte, pas) {
  const reste = paquet.filter((c) => c !== carte);
  let place = paquet.indexOf(carte) + pas;
  if (place > reste.length) place -= reste.length;
  reste.splice(place, 0, carte);
  return reste;
}

export const descendreJokerA = (p) => descendre(p, JOKER_A, 1);
export const descendreJokerB = (p) => descendre(p, JOKER_B, 2);

export function bornesTripleCoupe(p) {
  const a = p.indexOf(JOKER_A);
  const b = p.indexOf(JOKER_B);
  return [Math.min(a, b), Math.max(a, b)];
}

export function tripleCoupe(p) {
  const [i, j] = bornesTripleCoupe(p);
  return [...p.slice(j + 1), ...p.slice(i, j + 1), ...p.slice(0, i)];
}

const couper = (p, n) => [...p.slice(n, -1), ...p.slice(0, n), p.at(-1)];

export function coupeComptee(p) {
  const n = valeurCoupe(p.at(-1));
  return n >= TAILLE - 1 ? [...p] : couper(p, n);
}

/** Place et carte de sortie ; valeur nulle si la carte désignée est un joker. */
export function lireSortie(p) {
  const place = valeurCoupe(p[0]);
  const carte = p[place];
  return { place, carte, valeur: estJoker(carte) ? null : valeurLettre(carte) };
}

const melanger = (p) => coupeComptee(tripleCoupe(descendreJokerB(descendreJokerA(p))));

/** Range le paquet d'après une phrase clé (troisième méthode de Schneier). */
export function preparerPaquet(phrase) {
  let p = paquetNeuf();
  for (const lettre of normaliser(phrase)) p = couper(melanger(p), enNombre(lettre));
  return p;
}

/** Valeur suivante du flux : { paquet, valeur }. */
export function suivante(p) {
  for (;;) {
    p = melanger(p);
    const { valeur } = lireSortie(p);
    if (valeur !== null) return { paquet: p, valeur };
  }
}

const modulo26 = (n) => ((n - 1 + 260) % 26) + 1;
export const combiner = (lettre, flux, sens) => modulo26(lettre + sens * flux);

function transformer(texte, phrase, sens) {
  let p = preparerPaquet(phrase);
  let sortie = '';
  for (const lettre of normaliser(texte)) {
    const r = suivante(p);
    p = r.paquet;
    sortie += enLettre(combiner(enNombre(lettre), r.valeur, sens));
  }
  return sortie;
}

export const chiffrer = (texte, phrase = '') => transformer(texte, phrase, 1);
export const dechiffrer = (texte, phrase = '') => transformer(texte, phrase, -1);

/**
 * Toutes les étapes d'un message, pour l'affichage. Chaque étape contient le paquet obtenu,
 * les cartes soulevées (haut) et abaissées (bas), et les nombres utiles à la phrase affichée.
 */
export function derouler(texte, phrase, sens) {
  let paquet = preparerPaquet(phrase);
  const etapes = [{ op: 0, paquet, lettre: -1, haut: [], bas: [] }];
  const ajouter = (op, suivant, lettre, haut, bas, info) => {
    etapes.push({ op, paquet: suivant, lettre, haut, bas, ...info });
    paquet = suivant;
  };
  [...normaliser(texte)].forEach((clair, i) => {
    for (;;) {
      for (const [op, joker, f] of [[1, JOKER_A, descendreJokerA], [2, JOKER_B, descendreJokerB]]) {
        const apres = f(paquet);
        ajouter(op, apres, i, [joker], [], { de: paquet.indexOf(joker) + 1, a: apres.indexOf(joker) + 1 });
      }
      const [d, f] = bornesTripleCoupe(paquet);
      const dessus = paquet.slice(0, d);
      const dessous = paquet.slice(f + 1);
      ajouter(3, tripleCoupe(paquet), i, dessus, dessous, { nHaut: dessus.length, nBas: dessous.length });
      const ancre = paquet.at(-1);
      const n = valeurCoupe(ancre);
      const coupees = n >= TAILLE - 1 ? [] : paquet.slice(0, n);
      ajouter(4, coupeComptee(paquet), i, coupees, [ancre], { ancre, n, nHaut: coupees.length });
      const { place, carte, valeur } = lireSortie(paquet);
      const resultat = valeur === null ? null : combiner(enNombre(clair), valeur, sens);
      ajouter(5, paquet, i, [carte], [paquet[0]], { premiere: paquet[0], place, carte, valeur, clair, resultat });
      if (valeur !== null) break;
    }
  });
  return etapes;
}
