# Projet Solitaire Cipher

[![CI](https://github.com/yanimohellebi26/crypto/actions/workflows/ci.yml/badge.svg)](https://github.com/yanimohellebi26/crypto/actions/workflows/ci.yml)

Implémentation de l'algorithme de chiffrement Solitaire de Bruce Schneier,
avec interface Streamlit, assistant IA, et analyse cryptographique.

## Structure du projet

```
core/           → Algorithme Solitaire (deck, chiffrement, keystream)
visuals/        → Génération et rendu des cartes (API Gemini + Pillow)
ai/             → Assistant RAG + cryptanalyse ML
network/        → Chat chiffré WebSocket + échange de clés DH
security/       → Démonstrations de sécurité (réutilisation clé, fréquences)
tests/          → Tests unitaires et vecteurs officiels Schneier
docs/           → Rapport et captures d'écran
```

## Installation

```bash
pip install -r requirements.txt
```

## Configuration

```bash
cp .env.example .env   # puis renseigner GEMINI_API_KEY
```

La clé Gemini est facultative : sans elle, l'application fonctionne et l'assistant IA
passe en mode hors ligne (il affiche les passages pertinents de sa base de connaissances,
sans génération). Sur Streamlit Community Cloud, la clé se déclare dans les secrets de l'app.

## Lancer les tests

```bash
pytest                          # configuration dans pytest.ini (dossier tests/)
pytest --cov=core --cov=ai      # avec couverture
ruff check .                    # lint (règles dans ruff.toml)
```

La CI GitHub Actions (`.github/workflows/ci.yml`) lance le lint et les tests sous Python 3.11 et 3.13.

La suite vérifie notamment les vecteurs de test officiels de Schneier, les cas limites des
cinq opérations, l'aller-retour chiffrement/déchiffrement et le fonctionnement de
l'application sans clé API (via `streamlit.testing`). `tests/test_performance.py` régénère
`reports/performance_scaling.html`.

## Lancer l'application

```bash
streamlit run app.py
```
