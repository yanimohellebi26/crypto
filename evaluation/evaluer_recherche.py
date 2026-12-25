"""Mesure la recherche de l'assistant : trouve-t-elle le bon passage, refuse-t-elle le hors-sujet ?

    python -m evaluation.evaluer_recherche            # les deux modes (clé Gemini : une centaine
                                                      # de textes vectorisés, aucune génération)
    python -m evaluation.evaluer_recherche --hors-ligne   # recherche lexicale seule, sans réseau

Le seuil de similarité Gemini est calculé sur les questions « reglage » de questions.json.
Hors ligne, il est fixé à la moitié des mots de la question : tout seuil de 0,41 à 0,66 donne
le même résultat sur ces questions. Les chiffres publiés viennent des questions « test ».
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from ai.assistant import ALL_KNOWLEDGE_CHUNKS, MIN_COVERAGE, OfflineAssistant

HERE = Path(__file__).parent
K = 5


def offline_search():
    """Recherche lexicale : le seuil porte sur la part de la question couverte."""
    assistant = OfflineAssistant()
    return lambda question: [
        (p["id"], p["coverage"]) for p in assistant.retrieve(question, n_results=100, threshold=0.0)
    ]


def gemini_search(questions: list[str]):
    """Recherche vectorielle ; toutes les questions sont vectorisées en un seul appel."""
    from ai.assistant import SolitaireAssistant

    assistant = SolitaireAssistant()
    vectors = dict(zip(questions, assistant._embed(questions)))
    assistant._embed = lambda texts: [vectors[t] for t in texts]
    return lambda question: [
        (p["id"], p["score"]) for p in assistant.retrieve(question, n_results=K, threshold=-1.0)
    ]


def measure(search, block: dict, threshold: float) -> dict:
    """Rappel, rang et refus au seuil donné ; un passage sous le seuil n'est pas montré."""
    ranks, missed = [], []
    for item in block["dans_la_base"]:
        kept = [i for i, score in search(item["question"]) if score >= threshold][:K]
        rank = next((r for r, i in enumerate(kept, 1) if i in item["attendus"]), None)
        ranks.append(rank)
        if rank is None:
            missed.append(item["question"])
    accepted = [
        q for q in block["hors_sujet"] if any(score >= threshold for _, score in search(q))
    ]
    n_in, n_out = len(ranks), len(block["hors_sujet"])
    return {
        "bon_passage_dans_les_5": f"{n_in - len(missed)}/{n_in}",
        "bon_passage_en_premier": f"{sum(r == 1 for r in ranks)}/{n_in}",
        "rang_reciproque_moyen": round(sum(1 / r for r in ranks if r) / n_in, 3),
        "hors_sujet_refuses": f"{n_out - len(accepted)}/{n_out}",
        "questions_manquees": missed,
        "hors_sujet_acceptes": accepted,
    }


def choose_threshold(search, block: dict) -> float:
    """Seuil au milieu du meilleur intervalle : autant que possible, garder les bonnes questions
    et refuser le hors-sujet, à poids égal pour les deux groupes."""
    good = []
    for item in block["dans_la_base"]:
        hits = [score for i, score in search(item["question"])[:K] if i in item["attendus"]]
        good.append(max(hits, default=float("-inf")))
    bad = [max((score for _, score in search(q)), default=float("-inf")) for q in block["hors_sujet"]]

    def quality(t: float) -> float:
        return sum(g >= t for g in good) / len(good) + sum(b < t for b in bad) / len(bad)

    values = sorted({v for v in good + bad if v != float("-inf")})
    middles = [(a + b) / 2 for a, b in zip(values, values[1:])]
    best = max(quality(t) for t in middles)
    best_middles = [t for t in middles if quality(t) == best]
    return round(best_middles[len(best_middles) // 2], 3)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--hors-ligne", action="store_true", help="sans appel à Gemini ni écriture")
    args = parser.parse_args()

    data = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))
    every_question = [
        q for block in data.values()
        for q in [i["question"] for i in block["dans_la_base"]] + block["hors_sujet"]
    ]
    modes = {"hors_ligne": offline_search()}
    if not args.hors_ligne:
        modes["gemini"] = gemini_search(every_question)

    report: dict = {"date": date.today().isoformat(), "passages": len(ALL_KNOWLEDGE_CHUNKS)}
    for name, search in modes.items():
        threshold = MIN_COVERAGE if name == "hors_ligne" else choose_threshold(search, data["reglage"])
        report[name] = {
            "seuil": threshold,
            "reglage": measure(search, data["reglage"], threshold),
            "test": measure(search, data["test"], threshold),
            "test_sans_seuil": measure(search, data["test"], -1.0),
        }
    text = json.dumps(report, ensure_ascii=False, indent=2)
    print(text)
    if not args.hors_ligne:
        (HERE / "resultats.json").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
