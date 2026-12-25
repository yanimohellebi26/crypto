# Pontifex — Solitaire Cipher

[![CI](https://github.com/yanimohellebi26/crypto/actions/workflows/ci.yml/badge.svg)](https://github.com/yanimohellebi26/crypto/actions/workflows/ci.yml)

> **In English.** Solitaire is a cipher by Bruce Schneier that works with a deck of cards. This project implements it, animates its five operations card by card, and analyses its weaknesses: the official test vectors pass, and Crowley's bias can be reproduced. An assistant answers questions from the original paper. The cipher is an object of study: its keystream repeats about once in 22.5 letters instead of once in 26, so do not use it for real secrets. [Encrypt a message](https://solitaire-pontifex.vercel.app).

**Démo en ligne : [solitaire-pontifex.vercel.app](https://solitaire-pontifex.vercel.app/)**
(français et anglais). Elle chiffre et déchiffre dans le navigateur, sans serveur ni clé, et
montre les cinq opérations carte par carte.

[![La démo web : les 54 cartes pendant une triple coupe, et la feuille du chiffreur](docs/screenshots/demo_web.png)](https://solitaire-pontifex.vercel.app/)

L'application Streamlit complète (analyse du flux, assistant IA, rapport) est sur
[crypto-master1.streamlit.app](https://crypto-master1.streamlit.app/). Après une période
d'inactivité, elle se met en veille : cliquer sur « Yes, get this app back up! » et patienter
environ une minute.

> Ce chiffre est un objet d'étude. Paul Crowley a montré en 1999 que son flux se répète trop
> souvent (environ 1 fois sur 22,5 au lieu de 1 sur 26) : ne l'utilisez pas pour de vrais secrets.

Implémentation de l'algorithme de chiffrement **Solitaire** de Bruce Schneier (1999, le
« Pontifex » du roman *Cryptonomicon*), avec une interface Streamlit, une démonstration
pas à pas sur un tapis de cartes, des outils d'analyse cryptographique et un assistant IA
(RAG ChromaDB + Gemini). Projet du module Codage et Cryptographie (Master 1 Informatique).

📄 **Rapport complet : [rapport.pdf](rapport.pdf)** (16 pages) — source Markdown dans
[docs/RAPPORT.md](docs/RAPPORT.md).

![Chiffrement d'un message](docs/screenshots/chiffrement.png)

## Fonctionnalités

- **Chiffrement / déchiffrement** avec le paquet standard, une phrase de passe (keying de
  Schneier) ou un paquet mélangé ; algorithme complet ou version simplifiée.
- **Démonstration pas à pas** : les cinq opérations (recul des jokers, triple coupe,
  coupe comptée, lecture de la sortie) animées sur un tapis de cartes.
- **Analyse** : vecteurs de test officiels de Schneier, distribution et autocorrélation du
  flux de clés, χ², entropie de Shannon, indice de coïncidence, test des runs (NIST SP 800-22),
  effet avalanche, biais de Crowley et démonstration de la réutilisation de clé.
- **Assistant IA** : questions-réponses sur Solitaire, appuyées sur l'article de Schneier,
  l'analyse de Crowley et les notes du projet (RAG ChromaDB + Gemini). Sans clé API,
  l'assistant passe en mode hors ligne et renvoie les passages pertinents de sa base.
- **Rapport** consultable dans l'application et téléchargeable (Markdown, PDF).

| Démonstration pas à pas | Analyse du flux de clés |
|---|---|
| ![Démonstration](docs/screenshots/demonstration.png) | ![Analyse](docs/screenshots/analyse.png) |

| Assistant IA (Gemini) | Assistant IA (mode hors ligne, sans clé) |
|---|---|
| ![Assistant RAG](docs/rapport_assets/app_rag.png) | ![Assistant hors ligne](docs/screenshots/assistant_hors_ligne.png) |

## Structure du projet

```
app.py          → Point d'entrée Streamlit (6 onglets)
core/           → Algorithme Solitaire (paquet, 5 opérations, keystream, chiffrement)
web/            → Démo statique (HTML, CSS, JavaScript sans dépendance), publiée sur Vercel
ui/             → Onglets de l'interface et moteur de démonstration
security/       → Analyses statistiques (χ², entropie, IC, runs, Crowley), réutilisation de clé
ai/             → Assistant RAG (ChromaDB + Gemini) et repli hors ligne, base de connaissances
evaluation/     → Mesure de la recherche de l'assistant (questions, script, résultats)
visuals/        → Génération (API Gemini + Pillow) et rendu des cartes
tests/          → Tests unitaires, vecteurs officiels de Schneier, tests de l'interface
docs/           → Rapport, sources LaTeX, captures d'écran
```

## Installation

```bash
pip install -r requirements.txt        # application
pip install -r requirements-dev.txt    # application, tests et lint
```

Les versions sont figées pour Python 3.11 à 3.14. Pour les mettre à jour, modifier
`requirements.in` ou `requirements-dev.in`, puis lancer la commande `uv` écrite en tête du fichier.

## Configuration

```bash
cp .env.example .env   # puis renseigner VERTEX_API_KEY et VERTEX_PROJECT (ou GEMINI_API_KEY)
```

La clé Gemini est facultative : sans elle, l'application fonctionne et l'assistant IA
passe en mode hors ligne (il affiche les passages pertinents de sa base de connaissances,
sans génération). Sur Streamlit Community Cloud, la clé se déclare dans les secrets de l'app.

Pour une démo publique, les appels Gemini sont plafonnés (`GEMINI_SESSION_LIMIT`, 20 par
session ; `GEMINI_DAILY_LIMIT`, 300 par 24 h pour le serveur). Au-delà, si Gemini renvoie
une erreur ou s'il ne répond pas en 30 secondes, l'assistant répond en mode hors ligne.

## Mesure de l'assistant

L'assistant affiche sous sa réponse les passages donnés à Gemini, numérotés comme les renvois
[1], [2] du texte. Quand aucun passage n'est assez proche de la question, il le dit et n'appelle
pas le modèle.

La recherche est mesurée sur 28 questions de test, dont 8 hors sujet. Les seuils de refus ont été
choisis sur 16 autres questions.

| Questions de test | Embeddings Gemini | Hors ligne (BM25) |
|---|---|---|
| Un passage attendu dans les 5 premiers | 20/20 | 18/20 |
| Un passage attendu en premier | 19/20 | 16/20 |
| Hors-sujet refusés | 6/8 | 6/8 |

L'échantillon est petit, et les questions ont été écrites en connaissant la base. Le critère de
refus hors ligne a été changé après une première mesure, parce qu'il refusait des questions
légitimes : ses chiffres sont donc moins indépendants que ceux de Gemini. La mesure porte sur la
recherche, pas sur l'exactitude des réponses rédigées par Gemini.

```bash
python -m evaluation.evaluer_recherche               # réécrit evaluation/resultats.json (clé Gemini)
python -m evaluation.evaluer_recherche --hors-ligne  # sans clé ni réseau
```

## Lancer l'application

```bash
streamlit run app.py
```

Démo web, sans étape de build :

```bash
python -m http.server 8000 -d web    # puis ouvrir http://localhost:8000
```

## Lancer les tests

```bash
pytest                          # configuration dans pytest.ini (dossier tests/)
pytest --cov=core --cov=ai      # avec couverture
ruff check .                    # lint (règles dans ruff.toml)
node --test web/tests/solitaire.test.mjs   # version JavaScript de la démo web
```

La CI GitHub Actions (`.github/workflows/ci.yml`) lance le lint et les tests sous Python 3.11, 3.13 et 3.14 (la version
de la démo sur Streamlit Community Cloud).

La suite vérifie notamment les vecteurs de test officiels de Schneier, les cas limites des
cinq opérations, l'aller-retour chiffrement/déchiffrement et le fonctionnement de
l'application sans clé API (via `streamlit.testing`). `tests/test_performance.py` écrit
`reports/performance_scaling.html`, non suivi par git.

La version JavaScript est contrôlée sur les mêmes vecteurs officiels et sur 200 couples
message/clé tirés au hasard et chiffrés par la version Python (`web/tests/vecteurs.json`,
réécrit par `python -m tests.test_web_vectors`).

## Captures d'écran

```bash
pip install playwright && playwright install chromium
python take_screenshots.py      # lance un serveur temporaire, écrit dans docs/screenshots/
```

## Licence

Code sous licence [MIT](LICENSE). Les images du paquet « classique »
(`visuals/real_deck/`) sont téléchargées depuis [deckofcardsapi.com](https://deckofcardsapi.com)
par `visuals/download_real_deck.py` et restent soumises aux conditions de leur source.
