"""Captures d'écran de l'application pour le README.

Lance un serveur Streamlit temporaire, capture les onglets principaux dans
docs/screenshots/, puis arrête le serveur (même en cas d'erreur).

    pip install playwright && playwright install chromium
    python take_screenshots.py
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "docs" / "screenshots"
# Fenêtre haute : la zone principale de Streamlit défile dans un conteneur
# interne, tout doit donc tenir dans la fenêtre pour être capturé.
VIEWPORT = {"width": 1400, "height": 2200}


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start_server(port: int) -> subprocess.Popen:
    cmd = [
        sys.executable, "-m", "streamlit", "run", str(ROOT / "app.py"),
        "--server.headless=true",
        f"--server.port={port}",
        "--server.address=127.0.0.1",
        "--client.toolbarMode=minimal",
        "--browser.gatherUsageStats=false",
    ]
    proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    health = f"http://127.0.0.1:{port}/_stcore/health"
    for _ in range(60):
        try:
            with urllib.request.urlopen(health, timeout=1) as resp:
                if resp.status == 200:
                    return proc
        except OSError:
            time.sleep(0.5)
    proc.terminate()
    raise RuntimeError("Le serveur Streamlit n'a pas démarré.")


def _launch_browser(p):
    try:
        return p.chromium.launch()
    except PlaywrightError:
        return p.chromium.launch(channel="chrome")  # Chrome installé sur le système


_IDLE_JS = """() => !document.querySelector(
    '[data-stale="true"], [data-testid="stSpinner"]'
) && !/Running|En cours/i.test(
    (document.querySelector('[data-testid="stStatusWidget"]') || {}).innerText || ''
)"""


def _wait_idle(page: Page) -> None:
    """Attend la fin des reruns Streamlit (plus d'élément périmé ni de spinner).

    Un bouton peut enchaîner deux exécutions (callback puis ``st.rerun()``) :
    l'état « inactif » doit donc tenir deux vérifications de suite.
    """
    page.wait_for_timeout(800)
    for _ in range(30):
        page.wait_for_function(_IDLE_JS, timeout=90_000)
        page.wait_for_timeout(1500)
        if page.evaluate(_IDLE_JS):
            return
    raise TimeoutError("L'application ne se stabilise pas.")


def _shoot_main(page: Page, name: str) -> Path:
    """Capture la zone principale (sans la barre latérale)."""
    out = OUT_DIR / name
    page.locator('[data-testid="stMainBlockContainer"]').screenshot(path=str(out))
    return out


def _open_tab(page: Page, name: str) -> None:
    page.get_by_role("tab", name=name).click()
    _wait_idle(page)


def capture(base_url: str) -> list[Path]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    shots: list[Path] = []
    with sync_playwright() as p:
        browser = _launch_browser(p)
        page = browser.new_page(viewport=VIEWPORT, device_scale_factor=1)
        page.goto(base_url)
        page.wait_for_selector('[data-testid="stTabs"]', timeout=60_000)
        _wait_idle(page)

        # 1. Chiffrement d'un message avec le paquet standard
        panel = page.locator('[role="tabpanel"]:visible')
        panel.get_by_label("Message en clair").fill("Rendez-vous a minuit sous le pont")
        panel.get_by_role("button", name="Chiffrer").click()
        _wait_idle(page)
        shots.append(_shoot_main(page, "chiffrement.png"))

        # 2. Démonstration pas à pas (quelques opérations sur le paquet)
        _open_tab(page, "Démonstration")
        panel = page.locator('[role="tabpanel"]:visible')
        panel.get_by_label("Mot à chiffrer").fill("CRYPTO")
        panel.get_by_role("button", name="Lancer la démonstration").click()
        _wait_idle(page)
        for _ in range(3):
            panel.get_by_role("button", name="Suivant").click()
            _wait_idle(page)
        shots.append(_shoot_main(page, "demonstration.png"))

        # 3. Analyse statistique du flux de clés
        _open_tab(page, "Analyse")
        panel = page.locator('[role="tabpanel"]:visible')
        panel.get_by_role("button", name="Lancer l'analyse", exact=True).click()
        _wait_idle(page)
        out = OUT_DIR / "analyse.png"
        panel.locator('[data-testid="stPlotlyChart"]').first.screenshot(path=str(out))
        shots.append(out)

        # 4. Assistant IA (Gemini si GEMINI_API_KEY est défini, sinon mode hors ligne)
        _open_tab(page, "Assistant IA")
        panel = page.locator('[role="tabpanel"]:visible')
        panel.get_by_role("button", name="Biais de Crowley").click()
        _wait_idle(page)
        name = "assistant.png" if os.getenv("GEMINI_API_KEY") else "assistant_hors_ligne.png"
        shots.append(_shoot_main(page, name))

        browser.close()
    return shots


def main() -> None:
    port = _free_port()
    server = _start_server(port)
    try:
        for path in capture(f"http://127.0.0.1:{port}"):
            print(f"Capture : {path.relative_to(ROOT)}")
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()


if __name__ == "__main__":
    os.chdir(ROOT)
    main()
