// node --test web/tests/*.test.mjs
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { chiffrer, dechiffrer, derouler, enLettre, normaliser, preparerPaquet, tripleCoupe, descendreJokerA, descendreJokerB, paquetNeuf } from '../solitaire.js';

const { officiels, aleatoires } = JSON.parse(readFileSync(new URL('./vecteurs.json', import.meta.url)));
const valide = (p) => p.length === 54 && new Set(p).size === 54;

test('vecteurs officiels de Schneier', () => {
  assert.equal(officiels.length, 12);
  for (const v of officiels) assert.equal(chiffrer(v.clair, v.cle), v.chiffre, v.cle);
});

test('200 couples message/clé identiques à Python, et aller-retour', () => {
  assert.equal(aleatoires.length, 200);
  for (const v of aleatoires) {
    assert.equal(chiffrer(v.clair, v.cle), v.chiffre);
    assert.equal(dechiffrer(v.chiffre, v.cle), normaliser(v.clair));
  }
});

test('les étapes affichées redonnent le message chiffré', () => {
  for (const v of [...officiels, ...aleatoires.slice(0, 40)]) {
    const etapes = derouler(v.clair, v.cle, 1);
    assert.ok(etapes.every((e) => valide(e.paquet)));
    assert.equal(etapes.filter((e) => e.resultat).map((e) => enLettre(e.resultat)).join(''), v.chiffre);
  }
});

test('jokers en bas du paquet, coupes vides', () => {
  const p = paquetNeuf();
  assert.equal(descendreJokerB(p).indexOf(54), 2);
  const aEnBas = [...p.filter((c) => c !== 53), 53];
  assert.equal(descendreJokerA(aEnBas).indexOf(53), 1);
  const bords = [53, ...p.slice(0, 52), 54];
  assert.deepEqual(tripleCoupe(bords), bords);
});

test('clé accentuée ou vide', () => {
  assert.deepEqual(preparerPaquet('Éléonore'), preparerPaquet('ELEONORE'));
  assert.deepEqual(preparerPaquet(' 12 '), paquetNeuf());
});
