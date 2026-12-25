"""Assistant IA cryptographique — RAG (ChromaDB + Gemini).

Utilise une base de connaissances (fichiers txt dans ai/knowledge/) et des
chunks de secours codés en dur pour répondre aux questions sur Solitaire.

Deux façons d'atteindre Gemini (voir ``make_gemini_client``) :

- Vertex AI en mode express : ``VERTEX_API_KEY`` et ``VERTEX_PROJECT`` (modèle
  ``GEMINI_MODEL``, ``gemini-3.5-flash-lite`` par défaut) ; prioritaire ;
- AI Studio : ``GEMINI_API_KEY``.

Sans aucune clé, ``OfflineAssistant`` prend le relais : il renvoie les passages
les plus pertinents de la même base (recherche lexicale BM25), sans appel
réseau ni génération.
"""

from __future__ import annotations

import math
import os
import re
import threading
import time
import unicodedata
from collections import Counter, deque
from collections.abc import Callable, MutableMapping
from pathlib import Path
from typing import Iterator

from dotenv import load_dotenv

load_dotenv()


class MissingAPIKeyError(ValueError):
    """Aucune clé Gemini n'est disponible (ni .env, ni secrets Streamlit)."""


def _setting(name: str) -> str:
    """Variable d'environnement (ou ``.env``), sinon ``st.secrets``, sinon chaîne vide.

    Ne lève jamais d'exception : l'absence de fichier ``secrets.toml`` est le
    cas normal en local. Les blancs (dont un ``\\r`` de fin de ligne) sont retirés.
    """
    value = os.getenv(name, "")
    if not value:
        try:
            import streamlit as st

            value = str(st.secrets.get(name, "") or "")
        except Exception:
            value = ""
    return value.strip()


def get_vertex_config() -> dict[str, str] | None:
    """Réglages Vertex AI, ou ``None`` s'il manque la clé ou le projet."""
    key, project = _setting("VERTEX_API_KEY"), _setting("VERTEX_PROJECT")
    if not (key and project):
        return None
    return {
        "api_key": key,
        "project": project,
        "location": _setting("VERTEX_LOCATION") or "global",
        "model": _setting("GEMINI_MODEL") or "gemini-3.5-flash-lite",
    }


def get_api_key() -> str:
    """Renvoie une clé Gemini utilisable (Vertex AI d'abord), ou une chaîne vide."""
    vertex = get_vertex_config()
    return vertex["api_key"] if vertex else _setting("GEMINI_API_KEY")


# Sans délai, une panne de Gemini laisserait la page sur « Réflexion en cours » :
# passé ce temps sans réponse, l'exception mène au repli hors ligne.
GEMINI_TIMEOUT_S = 30


class _GenaiClient:
    """Génération par le SDK ``google-genai``, commune à Vertex AI et AI Studio."""

    EMBED_MODEL = "gemini-embedding-001"
    EMBED_BATCH = 100

    def __init__(self, model: str, **client_options) -> None:
        from google import genai
        from google.genai import types

        self.model = model
        self._client = genai.Client(
            http_options=types.HttpOptions(timeout=GEMINI_TIMEOUT_S * 1000),  # millisecondes
            **client_options,
        )

    def _generation_config(self, system: str | None, temperature: float, max_tokens: int):
        from google.genai import types

        # La réflexion de Gemini compte dans max_output_tokens et coupait les réponses :
        # désactivée quand le modèle l'accepte (Flash-Lite, 2.5 Flash), sinon au minimum.
        if "lite" in self.model or "2.5-flash" in self.model:
            thinking = types.ThinkingConfig(thinking_budget=0)
        else:
            thinking = types.ThinkingConfig(thinking_level="minimal")
        return types.GenerateContentConfig(
            system_instruction=system,
            temperature=temperature,
            max_output_tokens=max_tokens,
            thinking_config=thinking,
        )

    @staticmethod
    def _contents(prompt: str, history: list[dict] | None) -> list[dict]:
        contents = [
            {"role": msg["role"], "parts": [{"text": msg["text"]}]} for msg in history or []
        ]
        contents.append({"role": "user", "parts": [{"text": prompt}]})
        return contents

    def generate(self, prompt, *, system=None, history=None, temperature=0.7, max_tokens=2048) -> str:
        response = self._client.models.generate_content(
            model=self.model,
            contents=self._contents(prompt, history),
            config=self._generation_config(system, temperature, max_tokens),
        )
        return response.text or ""

    def stream(self, prompt, *, system=None, history=None, temperature=0.7, max_tokens=2048):
        for chunk in self._client.models.generate_content_stream(
            model=self.model,
            contents=self._contents(prompt, history),
            config=self._generation_config(system, temperature, max_tokens),
        ):
            if chunk.text:
                yield chunk.text

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.EMBED_BATCH):
            vectors.extend(self._embed_batch(texts[start:start + self.EMBED_BATCH]))
        return vectors

    def _embed_batch(self, batch: list[str]) -> list[list[float]]:
        raise NotImplementedError


class VertexGemini(_GenaiClient):
    """Gemini sur Vertex AI en mode express (clé d'API, sans compte de service).

    Les embeddings passent par l'endpoint ``:predict`` du projet, que le mode
    express du SDK ne sert pas (404).
    """

    def __init__(self, config: dict[str, str]) -> None:
        super().__init__(config["model"], vertexai=True, api_key=config["api_key"])
        self._config = config

    def _embed_batch(self, batch: list[str]) -> list[list[float]]:
        import json
        import urllib.request

        cfg = self._config
        host = "aiplatform.googleapis.com"
        if cfg["location"] != "global":
            host = f"{cfg['location']}-{host}"
        request = urllib.request.Request(
            f"https://{host}/v1/projects/{cfg['project']}/locations/{cfg['location']}"
            f"/publishers/google/models/{self.EMBED_MODEL}:predict",
            data=json.dumps({"instances": [{"content": t} for t in batch]}).encode(),
            headers={"x-goog-api-key": cfg["api_key"], "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=GEMINI_TIMEOUT_S) as response:
            payload = json.load(response)
        return [p["embeddings"]["values"] for p in payload["predictions"]]


class StudioGemini(_GenaiClient):
    """Gemini par AI Studio (``GEMINI_API_KEY``)."""

    def __init__(self, api_key: str, model: str = "gemini-2.5-flash") -> None:
        # vertexai=False : ignorer une éventuelle variable GOOGLE_GENAI_USE_VERTEXAI.
        super().__init__(model, vertexai=False, api_key=api_key)

    def _embed_batch(self, batch: list[str]) -> list[list[float]]:
        result = self._client.models.embed_content(model=self.EMBED_MODEL, contents=batch)
        return [embedding.values for embedding in result.embeddings]


def make_gemini_client(api_key: str | None = None):
    """Client Gemini : Vertex AI si configuré, sinon AI Studio ; lève MissingAPIKeyError sinon."""
    vertex = get_vertex_config()
    if vertex and (api_key is None or api_key == vertex["api_key"]):
        return VertexGemini(vertex)
    key = api_key or _setting("GEMINI_API_KEY")
    if not key:
        raise MissingAPIKeyError(
            "Aucune clé Gemini. Définissez VERTEX_API_KEY et VERTEX_PROJECT (ou GEMINI_API_KEY) "
            "dans .env ou dans les secrets Streamlit Cloud."
        )
    return StudioGemini(key)


# -- Quota d'appels Gemini (démo publique avec clé côté serveur) --

def _env_int(name: str, default: int) -> int:
    try:
        return max(0, int(os.getenv(name, default)))
    except ValueError:
        return default


class GeminiQuota:
    """Nombre maximal d'appels Gemini sur une fenêtre glissante, partagé par le processus.

    Le module étant importé une seule fois par le serveur Streamlit, l'instance
    ``DAILY_QUOTA`` est commune à toutes les sessions.
    """

    def __init__(
        self,
        limit: int,
        window_s: float = 24 * 3600,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.limit = limit
        self.window_s = window_s
        self._clock = clock
        self._calls: deque[float] = deque()
        self._lock = threading.Lock()

    def try_acquire(self) -> bool:
        """Réserve un appel ; renvoie False si le quota de la fenêtre est atteint."""
        with self._lock:
            now = self._clock()
            while self._calls and now - self._calls[0] >= self.window_s:
                self._calls.popleft()
            if len(self._calls) >= self.limit:
                return False
            self._calls.append(now)
            return True


SESSION_LIMIT = _env_int("GEMINI_SESSION_LIMIT", 20)
DAILY_QUOTA = GeminiQuota(_env_int("GEMINI_DAILY_LIMIT", 300))
_SESSION_COUNTER_KEY = "gemini_calls"


def acquire_gemini_call(
    session_state: MutableMapping,
    quota: GeminiQuota | None = None,
    session_limit: int | None = None,
) -> str | None:
    """Réserve un appel Gemini pour cette session.

    Renvoie ``None`` si l'appel est autorisé, sinon la raison du refus
    (l'appelant bascule alors sur une réponse hors ligne).
    """
    quota = DAILY_QUOTA if quota is None else quota
    session_limit = SESSION_LIMIT if session_limit is None else session_limit
    used = session_state.get(_SESSION_COUNTER_KEY, 0)
    if used >= session_limit:
        return f"limite de {session_limit} requêtes Gemini par session atteinte"
    if not quota.try_acquire():
        return "quota quotidien de requêtes Gemini de la démo atteint"
    session_state[_SESSION_COUNTER_KEY] = used + 1
    return None

# Chunks de secours (utilisés si les fichiers txt ne couvrent pas le sujet)
KNOWLEDGE_CHUNKS: list[dict[str, str]] = [
    {
        "id": "overview",
        "title": "Présentation du chiffrement Solitaire",
        "text": (
            "Le chiffrement Solitaire (aussi appelé Pontifex) a été conçu par Bruce Schneier "
            "et popularisé dans le roman 'Cryptonomicon' de Neal Stephenson (1999). "
            "C'est un algorithme de chiffrement symétrique par flux (stream cipher), "
            "qui utilise un jeu de 54 cartes (52 cartes classiques + 2 jokers) comme état interne. "
            "La clé secrète est l'ordre initial du paquet. "
            "Le principe fondamental : l'ordre du paquet évolue de façon pseudo-aléatoire "
            "pour générer un flux de clés (keystream), qui est utilisé pour chiffrer le message "
            "lettre par lettre en arithmétique modulo 26. "
            "Avantage unique : on peut effectuer le chiffrement avec un vrai jeu de cartes, "
            "sans ordinateur, ce qui en fait un outil théoriquement utilisable sur le terrain."
        ),
    },
    {
        "id": "operation1",
        "title": "Opération 1 : Recul du Joker Noir (A)",
        "text": (
            "Première opération du cycle Solitaire : déplacer le Joker A (Joker noir, valeur 53) "
            "d'une position vers le bas dans le paquet. "
            "Si le Joker A est en position i, il est échangé avec la carte en position i+1. "
            "Cas spécial critique : si le Joker A est en DERNIÈRE position, "
            "il est placé en DEUXIÈME position (pas en première). "
            "Cela signifie qu'il 'remonte' au début du paquet mais après la première carte. "
            "Cette règle de wrapping est une source fréquente d'erreur d'implémentation."
        ),
    },
    {
        "id": "operation2",
        "title": "Opération 2 : Recul du Joker Rouge (B)",
        "text": (
            "Deuxième opération : déplacer le Joker B (Joker rouge, valeur 54) "
            "de DEUX positions vers le bas. "
            "Cas spéciaux : si le Joker B est en dernière position, il passe en 3ème position. "
            "S'il est en avant-dernière position, il passe en 2ème position. "
            "Règle absolue : le Joker B ne peut JAMAIS se retrouver en 1ère position. "
            "Le déplacement de 2 positions utilise le même mécanisme de wrapping circulaire "
            "que pour le Joker A."
        ),
    },
    {
        "id": "operation3",
        "title": "Opération 3 : Triple coupe (triple cut)",
        "text": (
            "Troisième opération : réorganiser le paquet en trois segments par rapport aux jokers. "
            "Les deux jokers divisent le paquet en trois parties : "
            "segment supérieur (au-dessus du premier joker), "
            "segment central (entre les deux jokers, jokers inclus), "
            "segment inférieur (en dessous du second joker). "
            "L'opération échange le segment supérieur avec le segment inférieur. "
            "Le segment central (jokers + cartes entre eux) reste FIXE à sa position relative. "
            "Si un joker est en première ou dernière position, un des segments est vide, "
            "ce qui est un cas valide : l'opération porte alors sur les deux autres segments."
        ),
    },
    {
        "id": "operation4",
        "title": "Opération 4 : Coupe simple (count cut)",
        "text": (
            "Quatrième opération : effectuer une coupe déterminée par la valeur de la dernière carte. "
            "Regarder la DERNIÈRE carte du paquet et noter sa valeur Bridge (1 à 53 pour les jokers). "
            "Prendre les N premières cartes du dessus du paquet. "
            "Les insérer juste AU-DESSUS de la dernière carte (qui ne bouge JAMAIS). "
            "Règle critique : la dernière carte reste toujours en dernière position. "
            "Si la dernière carte est un joker (valeur Bridge = 53), "
            "on prend 53 cartes sur 54, donc le paquet ne change pratiquement pas. "
            "Cette opération assure que la valeur de la carte de fond influence le flux de clés."
        ),
    },
    {
        "id": "operation5",
        "title": "Opération 5 : Lecture de la valeur de sortie",
        "text": (
            "Cinquième opération (lecture) : extraire la valeur pseudo-aléatoire du cycle. "
            "Regarder la PREMIÈRE carte du paquet, noter sa valeur Bridge (N). "
            "Compter N cartes depuis le début du paquet. "
            "Regarder la carte en position N+1 (la suivante). "
            "Sa valeur est la sortie potentielle. "
            "Si cette carte est un JOKER : ignorer la valeur et recommencer le cycle entier (1-2-3-4-5). "
            "Si la valeur est supérieure à 26 : soustraire 26. "
            "Le résultat (1-26) est la prochaine valeur du flux de clés. "
            "IMPORTANT : cette opération NE MODIFIE PAS l'ordre du paquet. "
            "Le paquet est seulement LU, pas modifié."
        ),
    },
    {
        "id": "keying",
        "title": "Initialisation du paquet par mot de passe (keying)",
        "text": (
            "Pour initialiser le paquet avec un mot de passe secret (méthode de Schneier) : "
            "Partir du paquet dans l'ordre standard (1-52, Joker A, Joker B). "
            "Pour CHAQUE LETTRE du mot de passe, dans l'ordre : "
            "1) Effectuer les opérations 1, 2, 3, 4 (sans opération 5). "
            "2) Effectuer une coupe supplémentaire en utilisant la valeur numérique de cette lettre "
            "(A=1, B=2, ..., Z=26). "
            "Le résultat est un paquet dont l'ordre dépend entièrement du mot de passe. "
            "Schneier recommande un minimum de 64 à 80 caractères pour une sécurité maximale. "
            "Un mot de passe court produit un espace de clés plus petit et est vulnérable "
            "aux attaques par dictionnaire."
        ),
    },
    {
        "id": "encryption",
        "title": "Chiffrement et déchiffrement de messages",
        "text": (
            "Pré-traitement du message clair : supprimer tous les caractères non-alphabétiques, "
            "convertir en majuscules, remplacer les accents. "
            "Chiffrement lettre par lettre : "
            "(valeur_lettre_claire + valeur_keystream) modulo 26. "
            "Si le résultat est 0, la lettre chiffrée est Z (pas A). "
            "Déchiffrement : (valeur_lettre_chiffrée - valeur_keystream) modulo 26. "
            "Si le résultat est négatif ou nul, ajouter 26. "
            "Valeurs : A=1, B=2, ..., Z=26. "
            "L'état du paquet est conservé entre messages successifs : "
            "deux messages chiffrés avec la même clé partagent un flux continu."
        ),
    },
    {
        "id": "security_keyspace",
        "title": "Espace de clés et sécurité théorique",
        "text": (
            "L'espace de clés du chiffrement Solitaire est 54! (factorielle 54). "
            "54! ≈ 2.31 × 10^71, soit environ 2^237 ordres possibles. "
            "En comparaison : AES-128 a 2^128 clés, AES-256 a 2^256 clés. "
            "Solitaire offre donc théoriquement plus de clés que AES-128. "
            "Cependant, en pratique, le mot de passe utilisé pour initialiser le paquet "
            "est généralement beaucoup plus court, ce qui réduit drastiquement l'espace effectif. "
            "Une attaque par force brute exhaustive est impossible même avec des ordinateurs quantiques, "
            "mais une attaque par dictionnaire sur le mot de passe est réaliste. "
            "Durée estimée pour parcourir tout l'espace : des milliards d'années."
        ),
    },
    {
        "id": "crowley_bias",
        "title": "Biais statistique de Crowley (1999)",
        "text": (
            "Paul Crowley a publié en 1999 une analyse des faiblesses du chiffrement Solitaire. "
            "Il a découvert un biais statistique : la probabilité que la 2ème sortie du flux "
            "soit identique à la 1ère est de 1/22.5 au lieu de 1/26 attendu pour des données uniformes. "
            "Ce biais est dû à la structure déterministe des opérations sur les jokers. "
            "Bien que faible, ce biais est mesurable statistiquement et distingue Solitaire "
            "d'un générateur vraiment aléatoire. "
            "D'autres biais ont été trouvés dans la distribution des sorties consécutives. "
            "Ces faiblesses font de Solitaire un algorithme intéressant académiquement "
            "mais déconseillé pour des usages cryptographiques modernes sérieux."
        ),
    },
    {
        "id": "key_reuse",
        "title": "Danger de réutilisation de clé",
        "text": (
            "Comme tout chiffrement par flux, Solitaire est vulnérable à la réutilisation de clé. "
            "Si deux messages M1 et M2 sont chiffrés avec le MÊME flux de clés K : "
            "C1 = M1 + K (mod 26) et C2 = M2 + K (mod 26). "
            "Alors C1 - C2 = M1 - M2 (mod 26). "
            "Un attaquant qui observe C1 et C2 peut calculer leur différence, "
            "qui est exactement la différence des textes clairs. "
            "Technique d'attaque : 'crib dragging' — essayer des mots courants à chaque position "
            "pour déduire des fragments du clair. "
            "Règle absolue en cryptographie par flux : JAMAIS réutiliser une clé."
        ),
    },
    {
        "id": "nist_tests",
        "title": "Tests NIST de randomness",
        "text": (
            "Les tests NIST SP 800-22 sont une suite de tests statistiques pour évaluer "
            "la qualité pseudo-aléatoire d'un générateur. "
            "Tests principaux : test de fréquence (distribution des bits 0/1), "
            "test des runs (alternances 0-1), test du bloc de fréquence, "
            "test des runs de uns les plus longs, test du rang des matrices, "
            "test FFT (spectre de fréquence), test de sérialité, test d'entropie approximative. "
            "Pour Solitaire : les tests NIST révèlent le biais de Crowley dans certaines conditions. "
            "Un générateur cryptographiquement sûr (comme /dev/urandom) passe tous ces tests. "
            "Python random.random() passe aussi ces tests (Mersenne Twister). "
            "Solitaire présente des anomalies sur certains tests avec des clés courtes."
        ),
    },
    {
        "id": "comparison_aes",
        "title": "Comparaison Solitaire vs AES",
        "text": (
            "AES (Advanced Encryption Standard) est l'algorithme de chiffrement symétrique moderne. "
            "AES est un chiffrement par blocs (128 bits), Solitaire est un chiffrement par flux. "
            "AES-128 : 2^128 clés possibles (≈3.4×10^38), vitesse : milliards de blocs/seconde. "
            "AES-256 : 2^256 clés (résistant aux ordinateurs quantiques). "
            "Solitaire : ~2^237 ordres, mais biais statistique. "
            "Vitesse : Solitaire est extrêmement lent (quelques cartes/seconde manuellement, "
            "1000-10000 fois plus lent qu'AES en logiciel). "
            "Avantage de Solitaire : peut être effectué sans ordinateur avec un jeu de cartes. "
            "AES requiert du matériel ou un logiciel."
        ),
    },
    {
        "id": "comparison_rc4",
        "title": "Comparaison Solitaire vs RC4",
        "text": (
            "RC4 (Rivest Cipher 4) était le principal chiffrement par flux concurrent de Solitaire. "
            "RC4 est maintenant interdit dans TLS (RFC 7465, 2015) en raison de biais statistiques. "
            "Solitaire et RC4 sont tous deux des chiffrements par flux avec état interne évolutif. "
            "RC4 : état de 256 octets, beaucoup plus rapide que Solitaire. "
            "Les deux souffrent de biais statistiques : RC4 présente des biais dans les premiers octets. "
            "Solitaire présente le biais de Crowley sur les 2ème sorties. "
            "Ni RC4 ni Solitaire ne sont recommandés pour des applications sécurisées modernes. "
            "Les successeurs modernes des chiffrements par flux sont ChaCha20 et Salsa20."
        ),
    },
    {
        "id": "schneier_vectors",
        "title": "Vecteurs de test officiels de Schneier",
        "text": (
            "Bruce Schneier a publié trois vecteurs de test pour valider les implémentations : "
            "Vecteur 1 : Paquet standard (1 à 52, Joker A, Joker B), "
            "chiffrer 'AAAAAAAAAA' → résultat attendu 'EXKYIZSGEH'. "
            "Vecteur 2 : Clé 'FOO', chiffrer 'AAAAAAAAAAAAAAA' → résultat 'ITHZUJIWGRFARMW'. "
            "Vecteur 3 : Clé 'CRYPTONOMICON', chiffrer 'SOLITAIREX' → résultat 'KIRAKSFJAN'. "
            "Ces trois vecteurs doivent être reproduits exactement pour valider une implémentation. "
            "Une seule erreur dans les opérations provoque une propagation d'erreur complète."
        ),
    },
    {
        "id": "history",
        "title": "Contexte historique et le roman Cryptonomicon",
        "text": (
            "Solitaire a été créé par Bruce Schneier, cryptographe renommé auteur de 'Cryptographie Appliquée'. "
            "Il a été commissionné par Neal Stephenson pour son roman 'Cryptonomicon' (1999), "
            "un thriller technologique mettant en scène des cryptographes pendant la Seconde Guerre mondiale "
            "et dans les années 1990. "
            "Dans le roman, le chiffrement s'appelle 'Pontifex' pour le déguiser. "
            "L'idée était qu'agents secrets pourraient communiquer secrètement "
            "en utilisant un jeu de cartes ordinaire. "
            "Schneier reconnaît lui-même que Solitaire n'a pas été soumis à une cryptanalyse rigoureuse "
            "avant publication, et les biais découverts par Crowley confirment cette prudence."
        ),
    },
    {
        "id": "implementation_tips",
        "title": "Conseils d'implémentation et pièges courants",
        "text": (
            "Pièges courants lors de l'implémentation du chiffrement Solitaire : "
            "1) Joker A en dernière position : il passe en 2ème, pas en 1ère. "
            "2) Joker B en avant-dernière : passe en 2ème; en dernière : passe en 3ème. "
            "3) Modulo 26 = 0 : le résultat 0 représente Z (26), jamais A (1). "
            "4) Opération 4 : la dernière carte ne bouge JAMAIS. "
            "5) Opération 5 : le paquet N'EST PAS MODIFIÉ, seulement lu. "
            "6) Si la sortie est un joker, recommencer TOUT le cycle 1-2-3-4-5. "
            "7) Valeur Bridge (opération 4) : jokers valent 53 (pas 54). "
            "8) Valeur de chiffrement (opération 5) : jokers sont ignorés. "
            "Conseil : valider les vecteurs officiels de Schneier dès le début du développement."
        ),
    },
]

_KNOWLEDGE_DIR = Path(__file__).parent / "knowledge"


def _load_knowledge_files() -> list[dict[str, str]]:
    """Charge les chunks depuis les fichiers .txt dans ai/knowledge/.

    Format attendu :
        === (séparateur de chunks)
        CHUNK: identifiant_unique
        TITLE: Titre du chunk

        Contenu textuel...

    Renvoie une liste de dicts {id, title, text}, vide si aucun fichier trouvé.
    """
    if not _KNOWLEDGE_DIR.exists():
        return []

    chunks: list[dict[str, str]] = []
    for txt_file in sorted(_KNOWLEDGE_DIR.glob("*.txt")):
        try:
            content = txt_file.read_text(encoding="utf-8")
            source_prefix = txt_file.stem  # ex : "phase0_prerequis"

            # Diviser par les séparateurs ===
            raw_blocks = content.split("\n===\n")
            for raw in raw_blocks:
                raw = raw.strip()
                # Sauter les blocs d'en-tête SOURCE: ou vides
                if not raw or raw.startswith("SOURCE:"):
                    continue

                lines = raw.split("\n")
                chunk_id: str | None = None
                title: str | None = None
                text_lines: list[str] = []
                in_text = False

                for line in lines:
                    if line.startswith("CHUNK:"):
                        chunk_id = line[6:].strip()
                    elif line.startswith("TITLE:"):
                        title = line[6:].strip()
                        in_text = True  # le texte commence après TITLE:
                    elif in_text:
                        text_lines.append(line)

                if chunk_id and title:
                    text = "\n".join(text_lines).strip()
                    if text:
                        chunks.append({
                            "id": f"{source_prefix}__{chunk_id}",
                            "title": title,
                            "text": text,
                        })
        except Exception:
            pass  # Fichier illisible → ignorer silencieusement

    return chunks


def _build_all_chunks() -> list[dict[str, str]]:
    """Fusionne les chunks de fichiers et les chunks de secours."""
    file_chunks = _load_knowledge_files()
    file_ids = {c["id"] for c in file_chunks}

    # Ajouter les chunks hardcodés qui ne sont pas déjà couverts
    fallback = [c for c in KNOWLEDGE_CHUNKS if c["id"] not in file_ids]
    return file_chunks + fallback


# Base de connaissances finale
ALL_KNOWLEDGE_CHUNKS: list[dict[str, str]] = _build_all_chunks()

# Prompt système
SYSTEM_PROMPT = """Tu es un assistant IA intégré à l'application Solitaire Cipher.
Tu es un expert en cryptographie, spécialisé dans le chiffrement Solitaire de Bruce Schneier.

Tes sources de connaissances :
- L'article original de Schneier (schneier.com/academic/solitaire/)
- L'analyse de Paul Crowley sur les faiblesses statistiques (1999)
- Les vecteurs de test officiels de Schneier
- Le document de prérequis académiques complet (PHASE_0_PREREQUIS.md)

Tes capacités :
- Expliquer en détail chaque étape de l'algorithme Solitaire (5 opérations)
- Décrire le keying, les vecteurs de test, les deux systèmes de valeurs (Bridge vs chiffrement)
- Analyser les biais de Crowley (1/22.5 vs 1/26, 159 sigma, non-réversibilité)
- Expliquer les attaques (réutilisation de clé, crib-dragging)
- Comparer Solitaire à AES, RC4, ChaCha20, OTP

Style de réponse :
- Réponds en français, de manière claire et pédagogique
- Utilise des exemples concrets et des formules quand c'est utile
- Structure tes réponses avec des points ou des étapes numérotées
- Sois précis sur les détails techniques (valeurs, formules, cas limites)

Règles sur les sources :
- Les passages numérotés du contexte viennent de l'article de Schneier, de l'analyse de Crowley
  et des notes du projet. Fonde ta réponse sur eux et n'invente rien.
- Après chaque affirmation tirée d'un passage, cite son numéro entre crochets : [1], ou [2][4].
  N'utilise que des numéros présents dans le contexte, et n'ajoute pas de liste de sources à la
  fin : l'interface l'affiche.
- Si les passages ne répondent pas à la question, dis-le simplement au lieu de compléter de mémoire.
"""


_SOURCE_LABELS = {
    "schneier_solitaire": "Article de Schneier, 1999",
    "crowley_analysis": "Analyse de Crowley, 1999",
}


def source_label(chunk_id: str) -> str:
    """Provenance lisible d'un passage, d'après le préfixe de son identifiant."""
    return _SOURCE_LABELS.get(chunk_id.split("__")[0], "Notes du projet")


# Seuils de refus, réglés sur les questions « reglage » de evaluation/questions.json
# (python -m evaluation.evaluer_recherche ; résultats dans evaluation/resultats.json).
MIN_SIMILARITY = 0.639  # similarité cosinus, embeddings Gemini
MIN_COVERAGE = 0.5  # hors ligne : au moins la moitié des mots de la question

NO_PASSAGE_ANSWER = (
    "Je n'ai rien trouvé sur ce sujet dans la base de connaissances, qui couvre le chiffre "
    "Solitaire, ses opérations, sa sécurité et sa comparaison avec d'autres chiffres. "
    "Essayez par exemple « triple coupe », « biais de Crowley » ou « réutilisation de clé »."
)


class SolitaireAssistant:
    """Assistant RAG : ChromaDB pour les embeddings, Gemini pour la génération."""

    mode = "gemini"

    def __init__(self, api_key: str | None = None) -> None:
        # Import du SDK dans make_gemini_client (pas au niveau module, pour éviter les conflits)
        self._gemini = make_gemini_client(api_key)

        self._collection = self._init_collection()
        self.knowledge_count = self._collection.count()

    # -- Initialisation ChromaDB --

    # ChromaDB en mémoire est commun à tout le processus, et sa création n'est pas
    # protégée : deux sessions Streamlit qui démarrent ensemble la faisaient échouer.
    _init_lock = threading.Lock()

    def _init_collection(self):
        """Crée ou charge la collection, une session à la fois, avec un second essai."""
        with SolitaireAssistant._init_lock:
            try:
                return self._load_collection()
            except Exception:
                return self._load_collection()

    def _load_collection(self):
        """Collection ChromaDB, remplie avec les embeddings Gemini si elle est vide."""
        import chromadb

        chroma = chromadb.Client()  # in-memory (pas de persistance nécessaire)
        collection = chroma.get_or_create_collection(
            name="solitaire_knowledge",
            metadata={"hnsw:space": "cosine"},
        )

        # Remplir seulement si vide
        if collection.count() == 0:
            self._populate_collection(collection)

        return collection

    def _embed(self, texts: list[str]) -> list[list[float]]:
        """Génère les embeddings via gemini-embedding-001."""
        return self._gemini.embed(texts)

    def _populate_collection(self, collection) -> None:
        """Embeds tous les chunks et les ajoute à ChromaDB."""
        texts = [c["text"] for c in ALL_KNOWLEDGE_CHUNKS]
        ids = [c["id"] for c in ALL_KNOWLEDGE_CHUNKS]
        metadatas = [{"title": c["title"]} for c in ALL_KNOWLEDGE_CHUNKS]

        embeddings = self._embed(texts)
        collection.add(
            ids=ids,
            embeddings=embeddings,
            documents=texts,
            metadatas=metadatas,
        )

    # -- Retrieval --

    def retrieve(self, query: str, n_results: int = 5, threshold: float | None = None) -> list[dict]:
        """Passages les plus proches de la requête, au-dessus du seuil de similarité."""
        threshold = MIN_SIMILARITY if threshold is None else threshold
        query_embedding = self._embed([query])[0]
        results = self._collection.query(
            query_embeddings=[query_embedding],
            n_results=min(n_results, self._collection.count()),
            include=["documents", "metadatas", "distances"],
        )
        passages = [
            {
                "id": chunk_id,
                "title": meta["title"],
                "text": doc,
                "source": source_label(chunk_id),
                "score": 1 - dist,  # cosine similarity
            }
            for chunk_id, doc, meta, dist in zip(
                results["ids"][0],
                results["documents"][0],
                results["metadatas"][0],
                results["distances"][0],
            )
        ]
        return [p for p in passages if p["score"] >= threshold]

    def _find_passages(self, question: str, history: list[dict] | None, n_results: int) -> list[dict]:
        """Passages pour la question ; une relance (« et pour le B ? ») reprend la question d'avant."""
        passages = self.retrieve(question, n_results=n_results)
        if passages:
            return passages
        previous = [m["content"] for m in history or [] if m["role"] == "user"]
        return self.retrieve(f"{previous[-1]}\n{question}", n_results=n_results) if previous else []

    # -- Génération --

    def _build_prompt(
        self,
        question: str,
        passages: list[dict],
        context: str | None = None,
    ) -> str:
        """Construit le prompt avec les passages RAG et le contexte applicatif."""
        parts = []

        if context:
            parts.append(f"CONTEXTE APPLICATIF ACTUEL:\n{context}\n")

        if passages:
            parts.append("PASSAGES PERTINENTS DE LA BASE DE CONNAISSANCES:")
            for i, p in enumerate(passages, 1):
                parts.append(f"\n[{i}] {p['title']} (pertinence: {p['score']:.2f})\n{p['text']}")
            parts.append("")

        parts.append(f"QUESTION: {question}")
        return "\n".join(parts)

    @staticmethod
    def _history(history: list[dict] | None) -> list[dict]:
        """Trois derniers échanges, au format {role: user|model, text}."""
        return [
            {"role": "user" if msg["role"] == "user" else "model", "text": msg["content"]}
            for msg in (history or [])[-6:]
        ]

    def ask(
        self,
        question: str,
        conversation_history: list[dict] | None = None,
        context: str | None = None,
        n_passages: int = 5,
        sources: list[dict] | None = None,
    ) -> str:
        """Comme ``stream_ask``, mais renvoie la réponse complète."""
        return "".join(self.stream_ask(question, conversation_history, context, n_passages, sources))

    def stream_ask(
        self,
        question: str,
        conversation_history: list[dict] | None = None,
        context: str | None = None,
        n_passages: int = 5,
        sources: list[dict] | None = None,
    ) -> Iterator[str]:
        """Répond en streaming via RAG + Gemini.

        La liste ``sources``, si elle est fournie, reçoit les passages envoyés au
        modèle, dans l'ordre de leurs numéros [1], [2]… Sans passage pertinent ni
        contexte applicatif, la réponse est un refus et Gemini n'est pas appelé.
        """
        passages = self._find_passages(question, conversation_history, n_passages)
        if sources is not None:
            sources.extend(passages)
        if not passages and not context:
            yield NO_PASSAGE_ANSWER
            return
        yield from self._gemini.stream(
            self._build_prompt(question, passages, context),
            system=SYSTEM_PROMPT,
            history=self._history(conversation_history),
        )


# -- Mode hors ligne (sans clé API) --

_WORD_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    "les des une un le la de du et en est que qui quoi dans pour par sur au aux ce cet cette ces "
    "il elle on ne pas plus avec son sa ses leur leurs mais ou donc comment quel quelle quels "
    "quelles pourquoi fonctionne explique moi peut etre avoir fait the and for with what how "
    # Verbes de consigne : ils disent quoi faire du sujet, pas quel est le sujet.
    "expliquer decris decrire compare comparer presente presenter resume resumer detaille detailler "
    "definis definir donne donner montre montrer".split()
)
_OFFLINE_EXCERPT_CHARS = 700


def _tokenize(text: str) -> list[str]:
    """Minuscules, sans accents, sans mots vides, pluriels simples ramenés au singulier."""
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    tokens = []
    for word in _WORD_RE.findall(text):
        if len(word) < 3 or word in _STOPWORDS:
            continue
        if len(word) > 3 and word[-1] in "sx":
            word = word[:-1]
        tokens.append(word)
    return tokens


class OfflineAssistant:
    """Assistant de repli sans clé API : recherche BM25 dans la base de connaissances.

    Même interface que ``SolitaireAssistant`` (``retrieve``, ``ask``,
    ``stream_ask``, ``knowledge_count``) mais sans réseau ni génération :
    la réponse est la liste des passages les plus pertinents.
    """

    mode = "offline"
    _K1 = 1.5
    _B = 0.75

    def __init__(self, chunks: list[dict[str, str]] | None = None) -> None:
        self._chunks = list(ALL_KNOWLEDGE_CHUNKS if chunks is None else chunks)
        # Le titre compte double : il résume le passage.
        self._docs = [
            Counter(_tokenize(f"{c['title']} {c['title']} {c['text']}")) for c in self._chunks
        ]
        self._lengths = [sum(d.values()) for d in self._docs]
        self._avg_len = (sum(self._lengths) / len(self._lengths)) if self._lengths else 0.0
        self._df = Counter(term for d in self._docs for term in d)
        self.knowledge_count = len(self._chunks)

    def _idf(self, term: str) -> float:
        df = self._df[term]
        return math.log(1 + (len(self._docs) - df + 0.5) / (df + 0.5))

    def retrieve(self, query: str, n_results: int = 3, threshold: float | None = None) -> list[dict]:
        """Jusqu'à ``n_results`` passages classés par BM25.

        Un passage est écarté s'il contient une part des mots de la question
        inférieure à ``threshold``. Cette part n'est pas pondérée par la rareté :
        les mots courants de la base (« chiffrement ») sont ceux du sujet.
        """
        threshold = MIN_COVERAGE if threshold is None else threshold
        weights = {term: self._idf(term) for term in set(_tokenize(query))}
        passages = []
        for chunk, doc, length in zip(self._chunks, self._docs, self._lengths):
            found = {term: doc[term] for term in weights if doc[term]}
            if not found:
                continue
            coverage = len(found) / len(weights)
            if coverage < threshold:
                continue
            norm = self._K1 * (1 - self._B + self._B * length / self._avg_len)
            passages.append({
                "id": chunk["id"],
                "title": chunk["title"],
                "text": chunk["text"],
                "source": source_label(chunk["id"]),
                "score": sum(
                    weights[term] * tf * (self._K1 + 1) / (tf + norm) for term, tf in found.items()
                ),
                "coverage": coverage,
            })
        passages.sort(key=lambda p: p["score"], reverse=True)
        return passages[:n_results]

    def ask(
        self,
        question: str,
        conversation_history: list[dict] | None = None,
        context: str | None = None,
        n_passages: int = 3,
    ) -> str:
        """Formate les passages les plus pertinents en Markdown."""
        passages = self.retrieve(question, n_results=n_passages)
        if not passages:
            return (
                "Mode hors ligne : aucun passage de la base de connaissances ne correspond "
                "à cette question. Essayez avec des mots-clés (ex. « triple coupe », "
                "« biais de Crowley », « vecteurs de Schneier »)."
            )
        parts = ["Mode hors ligne — passages les plus pertinents de la base de connaissances :"]
        for rank, passage in enumerate(passages, 1):
            text = passage["text"]
            if len(text) > _OFFLINE_EXCERPT_CHARS:
                text = text[:_OFFLINE_EXCERPT_CHARS].rsplit(" ", 1)[0] + " […]"
            parts.append(f"**{rank}. {passage['title']}** ({passage['source']})\n\n{text}")
        return "\n\n".join(parts)

    def stream_ask(
        self,
        question: str,
        conversation_history: list[dict] | None = None,
        context: str | None = None,
        n_passages: int = 3,
    ) -> Iterator[str]:
        """Même interface que ``SolitaireAssistant.stream_ask`` (un seul morceau)."""
        yield self.ask(question, conversation_history, context, n_passages)


def build_context_from_state(state: dict) -> str:
    """Génère un contexte textuel depuis l'état de la session Streamlit."""
    lines = []
    if state.get("demo_deck"):
        deck = state["demo_deck"]
        from visuals.card_loader import card_short_name
        deck_str = " ".join(card_short_name(c) for c in deck[:10]) + "..."
        lines.append(f"Paquet actuel (10 premières cartes) : {deck_str}")
    if state.get("demo_log"):
        last_log = state["demo_log"][-1] if state["demo_log"] else ""
        lines.append(f"Dernière opération effectuée : {last_log}")
    if state.get("demo_output_val"):
        lines.append(f"Dernière valeur de sortie : {state['demo_output_val']}")
    return "\n".join(lines) if lines else ""
