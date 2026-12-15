# Pontifex — Solitaire Cipher

[![CI](https://github.com/yanimohellebi26/crypto/actions/workflows/ci.yml/badge.svg)](https://github.com/yanimohellebi26/crypto/actions/workflows/ci.yml)

**▶ Démo en ligne : [crypto-master1.streamlit.app](https://crypto-master1.streamlit.app/)**
— hébergée sur Streamlit Community Cloud ; après une période d'inactivité, l'app se met en
veille : cliquer sur « Yes, get this app back up! » et patienter environ une minute.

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
ui/             → Onglets de l'interface et moteur de démonstration
security/       → Analyses statistiques (χ², entropie, IC, runs, Crowley), réutilisation de clé
ai/             → Assistant RAG (ChromaDB + Gemini) et repli hors ligne, base de connaissances
visuals/        → Génération (API Gemini + Pillow) et rendu des cartes
tests/          → Tests unitaires, vecteurs officiels de Schneier, tests de l'interface
docs/           → Rapport, sources LaTeX, captures d'écran
```

## Installation

```bash
pip install -r requirements.txt
```

## Configuration

```bash
cp .env.example .env   # puis renseigner VERTEX_API_KEY et VERTEX_PROJECT (ou GEMINI_API_KEY)
```

La clé Gemini est facultative : sans elle, l'application fonctionne et l'assistant IA
passe en mode hors ligne (il affiche les passages pertinents de sa base de connaissances,
sans génération). Sur Streamlit Community Cloud, la clé se déclare dans les secrets de l'app.

Pour une démo publique, les appels Gemini sont plafonnés (`GEMINI_SESSION_LIMIT`, 20 par
session ; `GEMINI_DAILY_LIMIT`, 300 par 24 h pour le serveur). Au-delà, ou si Gemini renvoie
une erreur, l'assistant répond en mode hors ligne au lieu d'échouer.

## Lancer l'application

```bash
streamlit run app.py
```

## Lancer les tests

```bash
pytest                          # configuration dans pytest.ini (dossier tests/)
pytest --cov=core --cov=ai      # avec couverture
ruff check .                    # lint (règles dans ruff.toml)
```

La CI GitHub Actions (`.github/workflows/ci.yml`) lance le lint et les tests sous Python 3.11, 3.13 et 3.14 (la version
de la démo sur Streamlit Community Cloud).

La suite vérifie notamment les vecteurs de test officiels de Schneier, les cas limites des
cinq opérations, l'aller-retour chiffrement/déchiffrement et le fonctionnement de
l'application sans clé API (via `streamlit.testing`). `tests/test_performance.py` régénère
`reports/performance_scaling.html`.

## Captures d'écran

```bash
pip install playwright && playwright install chromium
python take_screenshots.py      # lance un serveur temporaire, écrit dans docs/screenshots/
```

## Licence

Code sous licence [MIT](LICENSE). Les images du paquet « classique »
(`visuals/real_deck/`) sont téléchargées depuis [deckofcardsapi.com](https://deckofcardsapi.com)
par `visuals/download_real_deck.py` et restent soumises aux conditions de leur source.
