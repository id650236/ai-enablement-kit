"""Zentraler Client für alle Claude-Interaktionen.

Kapselt die Anthropic-API und bietet Hilfsmethoden für
strukturierte Ausgaben (JSON) und einfache Completion.
"""

import json
import logging
from typing import Any

import anthropic

from src.core.config import get_settings

logger = logging.getLogger(__name__)


class ClaudeClient:
    """Wrapper um den Anthropic-Client.

    Bietet:
    - complete(): einfache Text-Generierung
    - complete_json(): erzwungene JSON-Antwort mit robustem Parsing
    """

    def __init__(self) -> None:
        settings = get_settings()
        self.client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
        self.model = settings.model_name
        logger.info("ClaudeClient initialisiert mit Modell %s", self.model)

    def complete(
        self,
        system: str,
        user: str,
        max_tokens: int = 2000,
    ) -> str:
        """Einfache Text-Completion."""
        logger.debug("Claude complete() – system=%d chars, user=%d chars",
                     len(system), len(user))

        response = self.client.beta.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            # Inhalte generieren/extrahieren: "low" hält Denkzeit und Latenz kurz.
            output_config={"effort": "low"},
            # Bei einer Ablehnung durch die Sicherheitsfilter automatisch
            # auf ein passendes Fallback-Modell ausweichen.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )

        if response.stop_reason == "refusal":
            category = response.stop_details.category if response.stop_details else None
            raise RuntimeError(f"Claude hat die Anfrage abgelehnt (Kategorie: {category})")
        if response.stop_reason == "max_tokens":
            logger.warning("Antwort bei max_tokens=%d abgeschnitten", max_tokens)

        # Die Antwort kann mit thinking-Blöcken beginnen: nur Text-Blöcke lesen.
        return "".join(b.text for b in response.content if b.type == "text")

    def detect_language(self, text: str) -> str:
        """Erkennt die Sprache eines Textes (z. B. "French") mit einem kurzen Aufruf."""
        try:
            name = self.complete(
                "Identify the language of the user's text. Reply with only the "
                "language name in English (for example: French). Nothing else.",
                text[:3000],
                max_tokens=200,
            ).strip().strip(".").split("\n")[0]
            if name and len(name) <= 40:
                return name
        except Exception as exc:  # Spracherkennung darf nie den Hauptaufruf blockieren
            logger.warning("Spracherkennung fehlgeschlagen: %s", exc)
        return "the same language as the user's content"

    def language_instruction(self, text: str) -> str:
        """Anweisung, die gesamte Antwort in der Sprache von ``text`` zu schreiben."""
        lang = self.detect_language(text)
        logger.info("Antwortsprache: %s", lang)
        return (
            f"\n\nIMPORTANT: Write the entire response in {lang} only: every sentence, "
            "including the title, hook and first lines. Keep JSON keys and fixed values "
            "(such as low|medium|high) exactly as specified."
        )

    def complete_json(
        self,
        system: str,
        user: str,
        max_tokens: int = 2000,
    ) -> dict[str, Any]:
        """Erzwingt eine JSON-Antwort und parst sie robust."""
        system_json = (
            system
            + "\n\nWICHTIG: Antworte AUSSCHLIESSLICH mit validem JSON. "
            + "Keine Erklärungen, kein Markdown, keine Code-Fences."
        )

        raw = self.complete(system_json, user, max_tokens)
        logger.debug("Claude raw JSON response: %s", raw[:200])

        cleaned = raw.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else cleaned
            cleaned = cleaned.rsplit("```", 1)[0]
        cleaned = cleaned.strip()

        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            cleaned = cleaned[start : end + 1]

        try:
            return json.loads(cleaned)
        except json.JSONDecodeError as exc:
            logger.error("JSON-Parsing fehlgeschlagen: %s", cleaned[:500])
            raise ValueError(
                f"Claude-Antwort ist kein valides JSON: {exc}"
            ) from exc