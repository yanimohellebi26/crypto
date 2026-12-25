"""Onglet Assistant IA : chat RAG (ChromaDB + Gemini) sur le Solitaire.

Sans clé Gemini (ou si Gemini est injoignable), l'onglet bascule en
mode hors ligne : recherche lexicale dans la même base de connaissances.
"""

from __future__ import annotations

import html
import re
from typing import Iterator

import streamlit as st


def render() -> None:
    """Point d'entrée du tab Assistant IA."""
    st.subheader("Assistant IA")
    _init_assistant()
    _render_intro()

    if st.session_state.ai_assistant.mode == "offline":
        _render_offline_notice()
    _render_chat_interface()


def _render_intro() -> None:
    assistant = st.session_state.ai_assistant
    kc = assistant.knowledge_count
    if assistant.mode == "offline":
        kb_info = (
            f' Base de connaissances : <b style="color:var(--c-accent)">{kc} passages</b> '
            f"(recherche lexicale hors ligne)."
        )
    else:
        kb_info = (
            f' Base vectorielle : <b style="color:var(--c-plain)">{kc} passages</b> '
            f"(article Schneier · analyse Crowley · prérequis M1 · fallback)."
        )
    st.markdown(
        '<p style="opacity:0.85;font-size:0.9em;">'
        "Cet assistant s'appuie sur une architecture RAG (ChromaDB + Gemini) "
        "alimentée par les sources du projet : l'article original de Schneier, "
        "l'analyse de Crowley (1999) et le document de prérequis M1."
        + kb_info
        + "</p>",
        unsafe_allow_html=True,
    )


def _init_assistant() -> None:
    """Initialise l'assistant IA dans le session state si nécessaire.

    Sans clé API, ou si l'initialisation Gemini/ChromaDB échoue, on bascule
    sur ``OfflineAssistant`` au lieu d'afficher une erreur.
    """
    st.session_state.setdefault("ai_messages", [])
    st.session_state.setdefault("ai_assistant", None)
    st.session_state.setdefault("ai_error", "")

    if st.session_state.ai_assistant is not None:
        return

    from ai.assistant import OfflineAssistant, SolitaireAssistant, get_api_key

    if not get_api_key():
        st.session_state.ai_error = ""
        st.session_state.ai_assistant = OfflineAssistant()
        return

    with st.spinner("Chargement de l'assistant IA..."):
        try:
            st.session_state.ai_assistant = SolitaireAssistant()
            st.session_state.ai_error = ""
        except Exception as exc:
            st.session_state.ai_error = type(exc).__name__
            st.session_state.ai_assistant = OfflineAssistant()


def _render_offline_notice() -> None:
    if st.session_state.ai_error:
        st.warning(
            f"Gemini est indisponible ({st.session_state.ai_error}) : l'assistant fonctionne "
            "en mode hors ligne et affiche les passages pertinents de la base de connaissances."
        )
        if st.button("Réessayer avec Gemini", key="ai_retry"):
            st.session_state.ai_error = ""
            st.session_state.ai_assistant = None
            st.rerun()
    else:
        st.info(
            "Mode hors ligne : aucune clé Gemini n'est configurée. L'assistant affiche "
            "les passages les plus pertinents de la base de connaissances, sans génération. "
            "Pour le mode RAG complet, copiez `.env.example` en `.env` et renseignez la clé."
        )


def _stream_answer(
    question: str,
    history: list[dict],
    context: str | None = None,
    sources: list[dict] | None = None,
) -> Iterator[str]:
    """Flux de réponse ; quota atteint ou erreur Gemini (réseau…) : repli hors ligne.

    ``sources`` reçoit les passages donnés à Gemini ; hors ligne, la réponse les contient déjà.
    """
    from ai.assistant import OfflineAssistant, acquire_gemini_call

    assistant = st.session_state.ai_assistant
    if assistant.mode != "offline":
        refusal = acquire_gemini_call(st.session_state)
        if refusal:
            yield f"_Gemini non sollicité ({refusal}) : réponse hors ligne._\n\n"
            yield OfflineAssistant().ask(question)
            return
    if assistant.mode == "offline":
        yield assistant.ask(question)
        return
    try:
        yield from assistant.stream_ask(
            question=question,
            conversation_history=history,
            context=context,
            sources=sources,
        )
    except Exception as exc:
        yield (
            f"\n\n_Gemini a renvoyé une erreur ({type(exc).__name__}) : "
            "réponse de secours hors ligne._\n\n"
        )
        yield OfflineAssistant().ask(question)



def _render_chat_interface() -> None:
    # Bouton reset
    _, ai_col2 = st.columns([6, 1])
    with ai_col2:
        if st.button("Effacer", key="ai_clear"):
            st.session_state.ai_messages = []
            st.rerun()

    _render_message_history()
    _render_chat_form()
    _render_suggestions()


def _render_message_history() -> None:
    with st.container():
        if not st.session_state.ai_messages:
            st.markdown(
                '<div style="background:var(--bg-surface);'
                'border-radius:4px;padding:20px;text-align:center;font-family:\'JetBrains Mono\',monospace;'
                'font-size:0.82em;letter-spacing:0.06em;">'
                "Posez une question sur le chiffrement Solitaire.<br>"
                '<span style="color:var(--muted);font-size:0.9em;">'
                "Ex : &laquo;&nbsp;Comment fonctionne la triple coupe&nbsp;?&nbsp;&raquo; &bull; "
                "&laquo;&nbsp;Quels sont les vecteurs de Schneier&nbsp;?&nbsp;&raquo;</span>"
                "</div>",
                unsafe_allow_html=True,
            )
            return

        for msg in st.session_state.ai_messages:
            if msg["role"] == "user":
                st.markdown(
                    f'<div style="background:var(--bg-surface);'
                    f'border-left:4px solid var(--c-blue);padding:10px 14px;border-radius:4px;margin:6px 0;'
                    f"font-family:'JetBrains Mono',monospace;\">"
                    f'<span style="color:var(--c-blue);font-weight:bold;font-size:0.75em;'
                    f'letter-spacing:0.1em;text-transform:uppercase;">Vous</span>'
                    f'<br>{html.escape(msg["content"])}</div>',
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    '<p style="color:var(--c-plain);font-weight:bold;margin:14px 0 2px;">Assistant</p>',
                    unsafe_allow_html=True,
                )
                # Texte du modèle : Markdown seulement, jamais de HTML.
                st.markdown(msg["content"])
                _render_sources(msg.get("sources") or [], msg["content"])


def _render_sources(sources: list[dict], answer: str) -> None:
    """Passages donnés à Gemini, numérotés comme les renvois [1], [2] de la réponse."""
    if not sources:
        return
    cited = {int(n) for group in re.findall(r"\[([\d,\s]+)\]", answer) for n in re.findall(r"\d+", group)}
    n_cited = sum(number in cited for number in range(1, len(sources) + 1))
    label = f"Passages consultés : {len(sources)}, dont {n_cited} cité{'s' if n_cited > 1 else ''}"
    with st.expander(label):
        for number, passage in enumerate(sources, 1):
            status = "cité" if number in cited else "non cité"
            st.markdown(f"**[{number}] {passage['title']}**")
            st.caption(f"{passage['source']}, {status}, similarité {passage['score']:.2f}")
            st.text(passage["text"])


def _render_chat_form() -> None:
    with st.form("ai_chat_form", clear_on_submit=True):
        user_input = st.text_area(
            "Votre question",
            placeholder="Ex: Explique-moi l'opération 3 du chiffrement Solitaire...",
            height=80,
            max_chars=1000,
            label_visibility="collapsed",
        )
        send_col, ctx_col = st.columns([3, 2])
        with send_col:
            submitted = st.form_submit_button(
                "Envoyer",
                use_container_width=True,
                type="primary",
            )
        with ctx_col:
            include_context = st.form_submit_button(
                "Envoyer + contexte démo",
                use_container_width=True,
                help="Inclut l'état actuel du paquet dans la question",
            )

    if not (submitted or include_context) or not user_input.strip():
        return

    question = user_input.strip()

    app_context = None
    if include_context:
        from ai.assistant import build_context_from_state
        app_context = build_context_from_state(dict(st.session_state))

    st.session_state.ai_messages.append({"role": "user", "content": question})

    with st.spinner("Réflexion en cours..."):
        try:
            response_text = ""
            sources: list[dict] = []
            response_placeholder = st.empty()
            for chunk in _stream_answer(
                question,
                st.session_state.ai_messages[:-1],
                context=app_context,
                sources=sources,
            ):
                response_text += chunk
                response_placeholder.markdown(response_text + "▌")
            response_placeholder.empty()
            st.session_state.ai_messages.append({
                "role": "assistant",
                "content": response_text,
                "sources": sources,
            })
        except Exception as exc:
            st.session_state.ai_messages.pop()
            st.error(f"Erreur lors de la génération : {type(exc).__name__}")
            return

    st.rerun()


SUGGESTIONS = [
    ("Les 5 opérations", "Décris les cinq opérations du chiffrement Solitaire."),
    ("Espace de clés", "Quelle est la taille théorique de l'espace de clés de Solitaire ?"),
    ("Biais de Crowley", "En quoi consiste le biais statistique mis en évidence par Crowley en 1999 ?"),
    ("Réutilisation de clé", "Pourquoi la réutilisation d'une même clé compromet-elle Solitaire ?"),
    ("Tests NIST", "Quels tests du NIST peut-on appliquer au flux de Solitaire ?"),
    ("Solitaire vs AES", "Compare les propriétés de Solitaire et d'AES."),
]


def _render_suggestions() -> None:
    st.markdown("---")
    st.markdown("**Questions fréquentes :**")
    sugg_cols = st.columns(3)
    for i, (label, question) in enumerate(SUGGESTIONS):
        col = sugg_cols[i % 3]
        with col:
            if st.button(label, key=f"sugg_{i}", use_container_width=True):
                _handle_suggestion(question)


def _handle_suggestion(question: str) -> None:
    st.session_state.ai_messages.append({"role": "user", "content": question})
    with st.spinner("Réflexion en cours..."):
        try:
            sources: list[dict] = []
            response_text = "".join(
                _stream_answer(question, st.session_state.ai_messages[:-1], sources=sources)
            )
            st.session_state.ai_messages.append({
                "role": "assistant",
                "content": response_text,
                "sources": sources,
            })
        except Exception as exc:
            st.session_state.ai_messages.pop()
            st.error(f"Erreur : {type(exc).__name__}")
            return
    st.rerun()
