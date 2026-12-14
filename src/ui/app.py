"""Streamlit-UI für das AI Enablement Kit (Standalone, ohne FastAPI)."""

import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path
import openai
import requests 
import time 


# Projekt-Root zum Suchpfad hinzufügen
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import streamlit as st
from md2pdf import convert

# --- WICHTIG: set_page_config muss die erste Streamlit-Funktion sein ---
st.set_page_config(
    page_title="AI Enablement Kit",
    page_icon="🚀",  
    layout="wide",
)

# --- Logo laden ---
try:
    st.logo("assets/logo.svg")
except Exception:
    pass  # Falls das Logo fehlt, App nicht crashen

# --- Secrets / Env laden ---
# Streamlit-Secrets (Cloud) haben Vorrang, sonst .env (lokal).
from dotenv import load_dotenv
load_dotenv()

def _secret(name: str) -> str | None:
    try:
        return st.secrets[name]
    except Exception:
        return None

for _name in ("ANTHROPIC_API_KEY", "DATABASE_URL"):
    _value = _secret(_name)
    if _value:
        os.environ[_name] = _value

# --- Agenten importieren und instanziieren (erst NACH set_page_config) ---
from src.agents import (  # noqa: E402
    ContentAdapter,
    Documenter,
    MeetingSummarizer,
    UseCaseDiscoverer,
)

@st.cache_resource
def get_agents():
    agents = {
        "discoverer": UseCaseDiscoverer(),
        "summarizer": MeetingSummarizer(),
        "adapter": ContentAdapter(),
    }
    # Documenter nur laden, wenn DB funktioniert (auf Cloud oft nicht)
    try:
        agents["documenter"] = Documenter()
        agents["kb"] = agents["documenter"].kb
    except Exception as e:
        agents["documenter"] = None
        agents["kb"] = None
        print(f"Wissensbasis nicht verfügbar: {e}")
    return agents

agents = get_agents()

# --- Ab hier UI ---
st.title("🚀 AI Enablement Kit")
st.caption(
    "Interne KI-Tools – Use Cases entdecken, Meetings zusammenfassen, "
    "Content adaptieren."
)

# NEU: Sidebar für Unternehmenskontext
st.sidebar.header("⚙️ Einstellungen")
company_name = st.sidebar.text_input(
    "Unternehmen",
    value="Ihr Unternehmen",
    help="Name des Unternehmens – die KI passt Beispiele und Sprache an.",
)

tab1, tab2, tab3, tab4 = st.tabs(
    ["🔍 Use Cases", "📝 Meeting", "✍️ Content", "📚 Wissensbasis"]
)


@st.cache_data(show_spinner=False)
def markdown_to_pdf(markdown_text: str) -> bytes:
    with tempfile.NamedTemporaryFile(
        suffix=".md", delete=False, mode="w", encoding="utf-8"
    ) as f:
        f.write(markdown_text)
        md_path = f.name
    pdf_path = md_path.replace(".md", ".pdf")
    try:
        convert(md_path, pdf_path)
        with open(pdf_path, "rb") as f:
            return f.read()
    finally:
        for p in (md_path, pdf_path):
            if os.path.exists(p):
                os.unlink(p)


def render_pdf_download(markdown_text: str, filename: str, key: str) -> None:
    try:
        pdf_bytes = markdown_to_pdf(markdown_text)
        st.download_button(
            label="📥 Als PDF herunterladen",
            data=pdf_bytes,
            file_name=filename,
            mime="application/pdf",
            key=key,
        )
    except Exception as e:
        st.error(f"PDF-Fehler: {e}")


KB_CATEGORIES = ["tool", "use_case", "best_practice", "meeting", "content", "notiz"]


def render_save_to_kb(title: str, category: str, content: str, tags: list[str], key: str) -> None:
    """Button „In Wissensbasis speichern“ für ein Ergebnis (einmal pro Ergebnis)."""
    kb = agents.get("kb")
    if kb is None:
        return
    saved = st.session_state.setdefault("kb_saved_keys", set())
    if key in saved:
        st.success("✅ In der Wissensbasis gespeichert")
        return
    if st.button("💾 In Wissensbasis speichern", key=key):
        try:
            kb.add(title=title, category=category, content=content, tags=tags)
            saved.add(key)
            st.rerun()
        except Exception as e:
            st.error(f"Speichern fehlgeschlagen: {e}")


# ---------------------------------------------------------------------------
# Tab 1
# ---------------------------------------------------------------------------
with tab1:
    st.subheader("KI-Use-Cases entdecken")
    st.write("Beschreibe den Arbeitsablauf einer Abteilung – die KI findet Potenziale.")

    col1, col2, col3 = st.columns([3, 1, 1])
    with col1:
        department = st.text_input("Abteilung", value="Operations")
    with col2:
        team_size = st.number_input("Teamgröße", 1, 100, 5)
    with col3:
        max_cases = st.number_input("Max. Use Cases", 3, 15, 5)

    workflow = st.text_area(
        "Beschreibe den aktuellen Workflow",
        height=150,
        placeholder="z. B. Wir überwachen 40+ Satelliten ...",
    )

    if st.button("🔍 Use Cases finden", type="primary"):
        if not workflow.strip():
            st.warning("Bitte einen Workflow beschreiben.")
        else:
            with st.spinner("Claude analysiert den Workflow..."):
                try:
                    cases = agents["discoverer"].discover(
                        department=department,
                        workflow=workflow,
                        team_size=int(team_size),
                        max_cases=int(max_cases),
                        company=company_name
                    )
                    st.session_state["tab1_result"] = {
                        "cases": cases,
                        "department": department,
                        "id": time.time(),
                    }
                except Exception as e:
                    st.error(f"Fehler: {e}")

    # Ergebnis bleibt sichtbar (auch nach Klick auf „Speichern“)
    tab1_result = st.session_state.get("tab1_result")
    if tab1_result:
        cases = tab1_result["cases"]
        st.success(f"✅ {len(cases)} Use Cases gefunden")

        for uc in cases:
            with st.expander(f"**{uc.title}**"):
                st.markdown(f"**Pain Point:** {uc.pain_point}")
                st.markdown(f"**Lösung:** {uc.ai_solution}")
                col_a, col_b = st.columns(2)
                col_a.metric("Impact", uc.impact)
                col_b.metric("Effort", uc.effort)
                st.markdown(f"**Tools:** {', '.join(uc.tools_needed)}")

        markdown_report = agents["discoverer"].format_as_markdown(cases)
        with st.expander("📄 Markdown-Report"):
            st.markdown(markdown_report)

        dept = tab1_result["department"]
        date_str = datetime.now().strftime("%Y-%m-%d")
        col_pdf, col_kb = st.columns(2)
        with col_pdf:
            render_pdf_download(markdown_report, f"use_cases_{dept.lower()}_{date_str}.pdf", key="pdf_tab1")
        with col_kb:
            render_save_to_kb(
                f"Use Cases: {dept}", "use_case", markdown_report,
                [dept.lower(), "use_case"], key=f"kb_tab1_{tab1_result['id']}",
            )


## ---------------------------------------------------------------------------
# Tab 2: Meeting zusammenfassen (mit MeetStream SDK)
# ---------------------------------------------------------------------------
with tab2:
    st.subheader("Meeting zusammenfassen")
    st.write("Füge ein Transkript ein, nimm das Meeting auf oder starte einen Bot für ein Online-Meeting.")

    input_method = st.radio(
        "Eingabemethode wählen:",
        ["Text einfügen", "Audio aufnehmen", "Online-Meeting (MeetStream)"],
        horizontal=True,
        key="input_method_radio_ms"
    )

    transcript_text = ""
    meeting_title = st.text_input(
        "Meeting-Titel", value="Ops Weekly", key="meeting_title_ms"
    )

    # =========================================================
    # MODUS 1: Text einfügen
    # =========================================================
    if input_method == "Text einfügen":
        transcript_text = st.text_area(
            "Transkript", height=250, key="text_input_transcript_ms"
        )

    # =========================================================
    # MODUS 2: Audio aufnehmen
    # =========================================================
    elif input_method == "Audio aufnehmen":
        audio_value = st.audio_input("Meeting aufnehmen", key="audio_recorder_ms")
        if audio_value:
            st.audio(audio_value)
            if st.button("Transkription starten", key="btn_transcribe_ms"):
                with st.spinner("Audio wird transkribiert..."):
                    try:
                        import openai
                        client = openai.OpenAI(api_key=st.secrets["OPENAI_API_KEY"])
                        transcript_response = client.audio.transcriptions.create(
                            model="whisper-1",
                            file=audio_value,  # Sprache wird automatisch erkannt
                        )
                        st.session_state["ms_transcript_text"] = transcript_response.text
                        st.success("Transkription abgeschlossen!")
                    except Exception as e:
                        st.error(f"Transkriptionsfehler: {e}")

        if "ms_transcript_text" in st.session_state:
            transcript_text = st.text_area(
                "Transkribierter Text (bearbeitbar)",
                value=st.session_state["ms_transcript_text"],
                height=200,
                key="transcribed_text_area_ms"
            )

    # =========================================================
    # MODUS 3: Online-Meeting (MeetStream) – Automatisiert
    # =========================================================
    elif input_method == "Online-Meeting (MeetStream)":
        st.info("Der Bot tritt dem Meeting bei, zeichnet es auf und erstellt automatisch ein Transkript mit Sprecher-Labels.")

        meeting_url = st.text_input(
            "Meeting-URL (Zoom, Teams, Google Meet)",
            placeholder="https://meet.google.com/abc-defg-hij",
            key="ms_meeting_url"
        )

        # Post-Call-Transkription mit automatischer Spracherkennung
        # (ohne festen "language"-Wert, damit jede Sprache erkannt wird).
        ms_provider = {
            "deepgram": {"model": "nova-3", "detect_language": True, "diarize": True}
        }

        # --- Bot erstellen ---
        if st.button("🤖 Bot starten & Meeting aufzeichnen", key="btn_create_bot_ms"):
            if not meeting_url:
                st.warning("Bitte eine Meeting-URL eingeben.")
            else:
                with st.spinner("Bot wird erstellt..."):
                    try:
                        from meetstream import MeetStream
                        ms = MeetStream()  # liest MEETSTREAM_API_KEY

                        bot = ms.bots.create({
                            "meeting_link": meeting_url,  # Wichtig: meeting_link, nicht meeting_url
                            "bot_name": "AI Enablement Bot",
                            "video_required": False,     # Audio-only ist schneller
                            "recording_config": {"transcript": {"provider": ms_provider}},
                            # Standard wäre 10 Min. allein im Call, bevor der Bot geht.
                            # Das Transkript entsteht erst danach – also früh gehen.
                            "automatic_leave": {"everyone_left_timeout": 60},
                        })

                        st.session_state["ms_bot_id"] = bot["bot_id"]
                        st.session_state["ms_transcript_id"] = bot.get("transcript_id")
                        st.session_state.pop("ms_transcript_text", None)
                        st.session_state.pop("ms_offer_retranscribe", None)
                        st.success(
                            f"Bot erstellt (ID: {bot['bot_id']}). Lass ihn ins Meeting. "
                            "Nach dem Meeting: „Bot verlassen lassen“ klicken, dann das Transkript abrufen."
                        )

                    except Exception as e:
                        st.error(f"Fehler beim Erstellen des Bots: {e}")

        # --- Bot steuern & Transkript abrufen ---
        if "ms_bot_id" in st.session_state:
            bot_id = st.session_state["ms_bot_id"]
            col_leave, col_fetch = st.columns(2)

            if col_leave.button("⏹️ Bot verlassen lassen (Meeting beendet)", key="btn_remove_bot_ms"):
                try:
                    from meetstream import MeetStream
                    MeetStream().bots.remove(bot_id)
                    st.success("Der Bot verlässt das Meeting. Das Transkript ist meist nach 1–3 Minuten bereit.")
                except Exception as e:
                    st.error(f"Bot konnte nicht entfernt werden: {e}")

            if col_fetch.button("🔄 Transkript abrufen", key="btn_check_status_ms"):
                with st.spinner("Prüfe Status und Transkript (max. 1 Minute)..."):
                    try:
                        from meetstream import MeetStream, MeetStreamError, NotReadyError
                        ms = MeetStream()

                        status_resp = ms.bots.status(bot_id)
                        status = (status_resp.get("status") if isinstance(status_resp, dict) else str(status_resp)) or ""
                        s = status.lower()
                        in_meeting = {"scheduled", "joining", "inwaitingroom", "inmeeting", "recording", "active"}
                        failed = {"notallowed", "denied", "failed", "error", "mediaexpired", "cancelled"}

                        if s in in_meeting:
                            st.info(
                                f"Bot-Status: {status}. Der Bot ist noch im Meeting – das Transkript "
                                "entsteht erst, wenn er es verlässt. Klicke auf „Bot verlassen lassen“, "
                                "wenn das Meeting vorbei ist."
                            )
                        elif s in failed:
                            st.error(
                                f"Bot-Status: {status}. Der Bot wurde nicht ins Meeting gelassen oder ist "
                                "fehlgeschlagen – es gibt keine Aufnahme. Bitte einen neuen Bot starten."
                            )
                        else:
                            transcript_id = st.session_state.get("ms_transcript_id")
                            if not transcript_id:
                                transcript_id = ms.bots.detail(bot_id).get("transcript_id")
                                st.session_state["ms_transcript_id"] = transcript_id

                            if not transcript_id:
                                st.warning("Noch keine transcript_id verfügbar. Bitte gleich erneut versuchen.")
                            else:
                                try:
                                    transcript_data = ms.transcripts.wait_for(
                                        transcript_id, timeout=60, interval=5
                                    )
                                except NotReadyError:
                                    transcript_data = None
                                    if s == "done":
                                        st.session_state["ms_offer_retranscribe"] = True
                                        st.warning("Verarbeitung abgeschlossen, aber kein Transkript. Audio neu transkribieren?")
                                    else:
                                        st.info(f"Bot-Status: {status}. Das Transkript wird noch erstellt – bitte in 1–2 Minuten erneut abrufen.")
                                except MeetStreamError as e:
                                    transcript_data = None
                                    st.session_state["ms_offer_retranscribe"] = True
                                    st.warning(f"Transkription fehlgeschlagen ({e}). Audio neu transkribieren?")

                                if transcript_data is not None:
                                    # Segmente robust parsen: Liste ODER Dict mit "segments"
                                    if isinstance(transcript_data, list):
                                        segments = transcript_data
                                    elif isinstance(transcript_data, dict):
                                        segments = transcript_data.get("segments", [])
                                    else:
                                        segments = []

                                    lines = []
                                    for seg in segments:
                                        speaker = seg.get("speaker", "Unbekannt")
                                        # MeetStream nutzt "transcript", nicht "text"
                                        text = seg.get("transcript") or seg.get("text") or ""
                                        if text.strip():
                                            lines.append(f"{speaker}: {text}")

                                    if lines:
                                        st.session_state["ms_transcript_text"] = "\n".join(lines)
                                        st.session_state.pop("ms_offer_retranscribe", None)
                                        st.success("Transkript abgerufen!")
                                    else:
                                        st.session_state["ms_offer_retranscribe"] = True
                                        st.warning(
                                            "Das Transkript ist leer (z. B. niemand hat gesprochen oder "
                                            "die Sprache wurde nicht erkannt). Audio neu transkribieren?"
                                        )

                    except Exception as e:
                        st.error(f"Fehler beim Abrufen des Transkripts: {e}")

            # --- Rettung: gespeichertes Audio erneut transkribieren ---
            if st.session_state.get("ms_offer_retranscribe"):
                if st.button("🔁 Audio neu transkribieren", key="btn_retranscribe_ms"):
                    try:
                        from meetstream import MeetStream
                        result = MeetStream().transcripts.transcribe_bot_audio(
                            bot_id, {"provider": ms_provider}
                        )
                        st.session_state["ms_transcript_id"] = result.get("transcript_id")
                        st.session_state.pop("ms_offer_retranscribe", None)
                        st.success("Neue Transkription gestartet – in 1–3 Minuten „Transkript abrufen“ klicken.")
                    except Exception as e:
                        st.error(f"Neu-Transkription fehlgeschlagen: {e}")

            # Wenn Transkript bereits vorhanden, anzeigen
            if "ms_transcript_text" in st.session_state:
                transcript_text = st.text_area(
                    "Transkript (bearbeitbar)",
                    value=st.session_state["ms_transcript_text"],
                    height=250,
                    key="ms_transcript_display_2"
                )

    # =========================================================
    # Zusammenfassung (für alle Modi)
    # =========================================================
    if st.button("📝 Zusammenfassen", type="primary", key="btn_summarize_final_ms"):
        if len(transcript_text.strip()) < 20:
            st.warning("Bitte ein Transkript einfügen, aufnehmen oder per Bot abrufen.")
        else:
            with st.spinner("Claude fasst zusammen..."):
                try:
                    summary = agents["summarizer"].summarize(
                        transcript_text, meeting_title
                    )
                    st.session_state["tab2_result"] = {
                        "summary": summary,
                        "title": meeting_title,
                        "id": time.time(),
                    }
                except Exception as e:
                    st.error(f"Fehler: {e}")

    # Ergebnis bleibt sichtbar (auch nach Klick auf „Speichern“)
    tab2_result = st.session_state.get("tab2_result")
    if tab2_result:
        summary = tab2_result["summary"]
        title = tab2_result["title"]

        st.markdown("### 📋 Zusammenfassung")
        st.write(summary.summary)

        col1, col2 = st.columns(2)
        with col1:
            st.markdown(f"### ✅ Action Items ({len(summary.action_items)})")
            for item in summary.action_items:
                owner = item.owner or "—"
                deadline = item.deadline or "—"
                st.markdown(
                    f"- **{item.task}**  \n"
                    f"  _Owner:_ {owner} · _Deadline:_ {deadline}"
                )
        with col2:
            st.markdown(f"### 🎯 Entscheidungen ({len(summary.decisions)})")
            for d in summary.decisions:
                st.markdown(f"- {d}")
            st.markdown(f"### ❓ Offene Fragen ({len(summary.open_questions)})")
            for q in summary.open_questions:
                st.markdown(f"- {q}")

        md_lines = [
            f"# Meeting: {title}\n",
            f"## Zusammenfassung\n{summary.summary}\n",
            "## Action Items",
        ]
        for item in summary.action_items:
            md_lines.append(
                f"- {item.task} (Owner: {item.owner or '—'}, Deadline: {item.deadline or '—'})"
            )
        md_lines.append("\n## Entscheidungen")
        for d in summary.decisions:
            md_lines.append(f"- {d}")
        md_lines.append("\n## Offene Fragen")
        for q in summary.open_questions:
            md_lines.append(f"- {q}")
        meeting_md = "\n".join(md_lines)

        safe_title = title.lower().replace(" ", "_")
        col_pdf, col_kb = st.columns(2)
        with col_pdf:
            render_pdf_download(meeting_md, f"meeting_{safe_title}.pdf", key="pdf_tab2_ms")
        with col_kb:
            render_save_to_kb(
                f"Meeting: {title}", "meeting", meeting_md,
                ["meeting", safe_title], key=f"kb_tab2_{tab2_result['id']}",
            )


# ---------------------------------------------------------------------------
# Tab 3
# ---------------------------------------------------------------------------
with tab3:
    st.subheader("Content für verschiedene Kanäle adaptieren")
    st.write("Ein Originaltext – angepasst an LinkedIn, Newsletter, Slack oder interne Doku.")

    text = st.text_area("Originaltext", height=150)
    channel = st.selectbox(
        "Zielkanal",
        ["linkedin", "newsletter", "slack", "internal_doc"],
    )

    if st.button("✍️ Adaptieren", type="primary"):
        if len(text.strip()) < 10:
            st.warning("Bitte einen Text einfügen.")
        else:
            with st.spinner(f"Claude adaptiert für {channel}..."):
                try:
                    adapted = agents["adapter"].adapt(text, channel, company=company_name)
                    st.session_state["tab3_result"] = {
                        "adapted": adapted,
                        "channel": channel,
                        "id": time.time(),
                    }
                except Exception as e:
                    st.error(f"Fehler: {e}")

    # Ergebnis bleibt sichtbar (auch nach Klick auf „Speichern“)
    tab3_result = st.session_state.get("tab3_result")
    if tab3_result:
        adapted = tab3_result["adapted"]
        ch = tab3_result["channel"]
        st.markdown(f"### Ergebnis für **{ch}**")
        st.markdown(adapted)
        st.code(adapted, language="markdown")

        col_pdf, col_kb = st.columns(2)
        with col_pdf:
            render_pdf_download(adapted, f"content_{ch}.pdf", key="pdf_tab3")
        with col_kb:
            first_line = adapted.strip().splitlines()[0][:80] if adapted.strip() else ch
            render_save_to_kb(
                f"Content ({ch}): {first_line}", "content", adapted,
                ["content", ch], key=f"kb_tab3_{tab3_result['id']}",
            )


# ---------------------------------------------------------------------------
# Tab 4
# ---------------------------------------------------------------------------
with tab4:
    kb = agents.get("kb")

    if kb is None:
        st.error(
            "Die Wissensbasis konnte nicht geladen werden (Datenbankverbindung). "
            "Prüfe DATABASE_URL in den Secrets."
        )
    else:
        # Rückmeldung nach Speichern/Löschen (überlebt den Neustart des Skripts)
        flash = st.session_state.pop("kb_flash", None)
        if flash:
            st.success(flash)

        storage = "Postgres – dauerhaft gespeichert" if kb.is_persistent else (
            "SQLite – lokal; auf Streamlit Cloud gehen Einträge beim Neustart verloren"
        )
        st.caption(f"📦 {kb.count()} Einträge · Speicher: {storage}")

        # ---------------- Durchsuchen ----------------
        st.subheader("🔍 Wissensbasis durchsuchen")
        col1, col2 = st.columns([3, 1])
        with col1:
            query = st.text_input("Suchbegriff (leer = neueste Einträge)", value="")
        with col2:
            category = st.selectbox("Kategorie", ["alle"] + KB_CATEGORIES)

        try:
            cat = None if category == "alle" else category
            if query.strip():
                entries = kb.search(query.strip(), category=cat)
                st.info(f"{len(entries)} Treffer für „{query}“")
            else:
                entries = kb.list_recent(category=cat)
                if entries:
                    st.write(f"Neueste {len(entries)} Einträge:")
                else:
                    st.info("Noch keine Einträge. Lege unten einen an oder speichere ein Ergebnis aus den anderen Tabs.")

            for entry in entries:
                with st.expander(f"**{entry.title}** — _{entry.category}_"):
                    meta = []
                    if entry.tags:
                        meta.append(f"Tags: {entry.tags}")
                    if entry.created_at:
                        meta.append(entry.created_at.strftime("%d.%m.%Y %H:%M"))
                    if meta:
                        st.caption(" · ".join(meta))
                    st.markdown(entry.content)

                    col_dl, col_del = st.columns(2)
                    with col_dl:
                        st.download_button(
                            "📥 Als Markdown",
                            data=f"# {entry.title}\n\n{entry.content}",
                            file_name=f"wissen_{entry.id}.md",
                            mime="text/markdown",
                            key=f"kb_dl_{entry.id}",
                        )
                    with col_del:
                        if st.button("🗑️ Löschen", key=f"kb_del_{entry.id}"):
                            kb.delete(entry.id)
                            st.session_state["kb_flash"] = f"Gelöscht: „{entry.title}“"
                            st.rerun()
        except Exception as e:
            st.error(f"Fehler: {e}")

        st.divider()

        # ---------------- Neuer Eintrag ----------------
        st.subheader("➕ Neuer Eintrag")
        mode = st.radio(
            "Wie möchtest du den Eintrag erstellen?",
            ["✏️ Selbst schreiben", "🤖 Anleitung von Claude schreiben lassen"],
            horizontal=True,
            key="kb_mode",
        )

        if mode.startswith("✏️"):
            with st.form("kb_form_manual", clear_on_submit=True):
                new_title = st.text_input("Titel")
                new_category = st.selectbox("Kategorie", KB_CATEGORIES, index=KB_CATEGORIES.index("notiz"))
                new_content = st.text_area("Inhalt (Markdown möglich)", height=200)
                new_tags = st.text_input("Tags (mit Komma getrennt)", placeholder="z. B. couture, kunden")
                if st.form_submit_button("💾 Speichern", type="primary"):
                    if not new_title.strip() or not new_content.strip():
                        st.warning("Bitte Titel und Inhalt ausfüllen.")
                    else:
                        tags = [t.strip() for t in new_tags.split(",") if t.strip()]
                        kb.add(title=new_title.strip(), category=new_category, content=new_content.strip(), tags=tags)
                        st.session_state["kb_flash"] = f"Gespeichert: „{new_title.strip()}“"
                        st.rerun()
        else:
            if agents.get("documenter") is None:
                st.warning("Der Documenter ist nicht verfügbar.")
            else:
                with st.form("kb_form_claude", clear_on_submit=True):
                    tool_name = st.text_input("Tool / Thema", placeholder="z. B. Claude, Excel, WhatsApp Business")
                    use_case = st.text_input("Wofür wird es genutzt?", placeholder="z. B. Kundenanfragen jeden Morgen zusammenfassen")
                    steps_raw = st.text_area("Schritte (eine Zeile pro Schritt)", height=120)
                    claude_tags = st.text_input("Tags (mit Komma getrennt)")
                    if st.form_submit_button("🤖 Anleitung erstellen & speichern", type="primary"):
                        steps = [s.strip() for s in steps_raw.splitlines() if s.strip()]
                        if not tool_name.strip() or not use_case.strip() or not steps:
                            st.warning("Bitte Tool, Zweck und mindestens einen Schritt angeben.")
                        else:
                            with st.spinner("Claude schreibt die Anleitung..."):
                                try:
                                    tags = [t.strip() for t in claude_tags.split(",") if t.strip()] or None
                                    agents["documenter"].document_tool(tool_name.strip(), use_case.strip(), steps, tags=tags)
                                    st.session_state["kb_flash"] = f"Anleitung „{tool_name.strip()}“ erstellt und gespeichert."
                                    st.rerun()
                                except Exception as e:
                                    st.error(f"Fehler: {e}")
