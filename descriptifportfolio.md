# Pontifex — Solitaire Cipher Suite

## Tagline
Full implementation of Bruce Schneier's Solitaire cipher with Streamlit UI, RAG assistant, and cryptanalysis tools.

## Description
A complete implementation of the Solitaire/Pontifex cipher (from Neal Stephenson's Cryptonomicon) — a stream cipher operable by hand with a deck of playing cards. Features a multi-tab Streamlit UI for encryption/decryption/demo, security vulnerability demonstrations (key reuse, frequency analysis), and a RAG-powered AI assistant using ChromaDB + Gemini for cryptography Q&A.

## Motivation
Cryptography course project combining classical cipher implementation with modern AI-assisted analysis — demonstrating both the elegance and vulnerabilities of hand-operable cryptographic systems.

## Tech Stack
- **Frontend**: Streamlit (multi-tab UI)
- **Backend**: Python
- **AI/ML**: Google Gemini through Vertex AI or AI Studio (`gemini-3.5-flash-lite` by default on Vertex AI, `gemini-2.5-flash` with an AI Studio key, `gemini-embedding-001` for embeddings, `gemini-2.5-flash-image` for card artwork), ChromaDB
- **Analysis**: Plotly, NumPy, SciPy, pandas
- **Testing**: pytest (210 tests), Node test runner for the web demo, ruff, GitHub Actions CI (Python 3.11, 3.13, 3.14)
- **Visualization**: Pillow (card rendering)

## Key Features
- Complete Solitaire/Pontifex cipher (encrypt, decrypt, keystream) with all 5 deck operations, checked against Schneier's official test vectors
- Multi-tab Streamlit UI (encrypt, decrypt, step-by-step demo on a card table, analysis, AI assistant, report)
- Keystream analysis: χ², Shannon entropy, index of coincidence, NIST runs test, avalanche effect, Crowley's bias
- RAG assistant with ChromaDB vector store + Gemini LLM: numbered citations, retrieved passages shown under each answer, off-topic questions refused; retrieval measured on 28 test questions (an expected passage in the top 5 for 20/20, 6/8 off-topic refused, `evaluation/`); offline retrieval mode without an API key; Gemini call quotas for the public demo
- Security demonstrations: key reuse vulnerability and frequency analysis
- Card visualization via Gemini image generation + Pillow

## Skills Demonstrated
- Cryptographic algorithm implementation
- RAG pipeline design (ChromaDB + Gemini)
- Interactive data visualization (Plotly, Streamlit)
- Security analysis and vulnerability demonstration
- Scientific computing (NumPy, SciPy)

## Category
`Security` · `Cryptography` · `AI` · `Academic`

## Status
Complete

## Complexity
⭐⭐⭐⭐⭐ Advanced

## Links
- GitHub: https://github.com/yanimohellebi26/crypto
- Demo: https://solitaire-pontifex.vercel.app/ (static page, runs in the browser)
- Streamlit app: https://crypto-master1.streamlit.app/ (Streamlit Community Cloud, sleeps when idle)
- Report: [rapport.pdf](rapport.pdf) (16 pages)
