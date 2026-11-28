"""Deterministic bilingual (ES/EN) intent router.

Fast-path for frequent commands: works instantly and without an LLM, which
makes the MVP usable even if Ollama is down. Anything not matched here goes
to the LLM agent with tool-calling.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

WAKE_RE = re.compile(r"^\W*(?:hey|oye|ok|okay|hola)?\W*(?:jarvis|yarvis|jarbis)\b[\s,.:;!?¡¿-]*", re.I)


def strip_accents(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def normalize(text: str) -> str:
    t = WAKE_RE.sub("", text.strip())
    t = re.sub(r"\s+", " ", t)
    return t.strip(" ¿?¡!.").strip()


def detect_language(text: str) -> str:
    t = " " + strip_accents(text.lower()) + " "
    es = sum(t.count(f" {w} ") for w in ("el", "la", "de", "que", "en", "los", "las", "por", "una", "es", "mi", "abre",
                                         "busca", "cual", "esta", "este", "resume", "dime", "que", "cuanto", "como"))
    en = sum(t.count(f" {w} ") for w in ("the", "of", "what", "is", "my", "open", "find", "search", "this", "show",
                                         "how", "please", "and", "are", "which", "summarize"))
    if re.search(r"[ñáéíóú¿¡]", text.lower()):
        es += 2
    return "en" if en > es else "es"


@dataclass
class Intent:
    kind: str  # tool | approve | reject | emergency | greeting | help | time
    tool: str | None = None
    args: dict = field(default_factory=dict)
    confidence: float = 0.9


PROJECT_NUM = r"\d{2}-\d{4,5}(?:\.\d{1,3})?"
YES = r"(?:si|sí|yes|confirmo|confirmar|confirma|adelante|hazlo|procede|ok|vale|de acuerdo|aprobado|apruebo|go ahead|do it)"
NO = r"(?:no|cancela|cancelar|cancel|rechaza|rechazar|deny|olvidalo|olvídalo|mejor no)"


def route(text: str, *, has_attachment: bool = False, pending: bool = False) -> Intent | None:
    raw = normalize(text)
    t = strip_accents(raw.lower())
    if not t:
        return Intent("greeting")

    # --- confirmations for pending actions
    if pending:
        if re.fullmatch(YES + r"(?: por favor| please)?", t):
            return Intent("approve")
        if re.fullmatch(NO + r"(?: gracias| thanks)?", t):
            return Intent("reject")

    # --- emergency stop
    if re.fullmatch(r"(?:detente|para|parar|alto|stop|deten todo|para todo|detén todo|stop everything|"
                    r"emergency stop|parada de emergencia|cancela todo|abort|aborta)", t):
        return Intent("emergency")
    if re.fullmatch(r"(?:callate|silencio|shut up|be quiet|quiet|deja de hablar|stop talking)", t):
        return Intent("stop_speaking")

    # --- greeting / help / time
    if re.fullmatch(r"(?:hola|buenos dias|buenas tardes|buenas noches|hello|hi|hey|good (?:morning|afternoon|evening)|"
                    r"estas ahi|are you there)", t):
        return Intent("greeting")
    if re.fullmatch(r"(?:ayuda|help|que puedes hacer|what can you do|comandos|commands)", t):
        return Intent("help")
    if re.fullmatch(r"(?:que hora es|what time is it|hora|que dia es hoy|what day is (?:it|today)|fecha)", t):
        return Intent("time")

    # --- reminders
    m = re.search(r"\b(?:recu[eé]rdame|recordarme|remind me(?: to)?|ponme un recordatorio(?: para)?|crea un recordatorio(?: para)?)\s+(.+)$",
                  raw, re.I)
    if m:
        rest = m.group(1)
        wm = re.search(r"((?:en|in|dentro de)\s+\d+(?:[.,]\d+)?\s*\w+|(?:mañana|manana|tomorrow)?\s*(?:a las|at)\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?|mañana|manana|tomorrow)",
                       rest, re.I)
        when = wm.group(1).strip() if wm else "en 60 minutos"
        what = (rest[:wm.start()] + rest[wm.end():]).strip(" ,.") if wm else rest
        what = re.sub(r"^(?:que|to|de)\s+", "", what, flags=re.I) or rest
        return Intent("tool", "create_reminder", {"text": what, "when": when})
    if re.search(r"\b(recordatorios|reminders|mis tareas|my tasks|pendientes)\b", t) and re.search(
            r"\b(que|cuales|lista|muestra|show|list|what|tengo|have)\b", t):
        return Intent("tool", "list_reminders")

    # --- memory
    m = re.search(r"^(?:recuerda|remember|memoriza|anota)\s+(?:que|that)\s+(.+)$", raw, re.I)
    if m:
        fact = m.group(1).strip()
        kv = re.split(r"\s+(?:es|son|is|are|=)\s+", fact, maxsplit=1)
        key, value = (kv[0], kv[1]) if len(kv) == 2 else (fact[:40], fact)
        return Intent("tool", "remember_fact", {"key": key, "value": value})
    if re.search(r"^(?:que sabes de|que recuerdas de|what do you (?:know|remember) about)\s+(.+)$", t):
        q = re.sub(r"^(?:que sabes de|que recuerdas de|what do you (?:know|remember) about)\s+", "", t)
        return Intent("tool", "recall_facts", {"query": q})

    # --- Blender render (before generic "ejecuta/open")
    if re.search(r"\b(render|renderiza|renderizar|renderea)\b", t) and ("blender" in t or has_attachment
                                                                        or ".blend" in t):
        m = re.search(r"([A-Za-z]:\\[^\"']+?\.blend|/[^\"']+?\.blend|[\w\-. ]+\.blend)", raw)
        args: dict = {"path": m.group(1).strip()} if m else {}
        if re.search(r"\b(animacion|animation|todos los frames|all frames)\b", t):
            args["animation"] = True
        fm = re.search(r"\b(?:frame|fotograma|cuadro)\s+(\d+)", t)
        if fm:
            args["frame"] = int(fm.group(1))
        return Intent("tool", "blender_render", args)

    # --- hardware
    if re.search(r"\b(gpu|grafica|tarjeta de video|nvidia|vram|rtx)\b", t) and re.search(
            r"\b(temperatura|temp|temperature|caliente|hot|grados|degrees|uso|usage|vram|memoria|estado|status|"
            r"como esta|how is)\b", t):
        return Intent("tool", "gpu_status")
    if re.search(r"\b(estado del sistema|system status|estado del (?:equipo|pc|ordenador|computador[a]?)|"
                 r"uso de (?:cpu|ram|memoria|disco)|cpu|ram|memoria ram|temperaturas?|temperature|almacenamiento|"
                 r"espacio (?:en|libre|disponible)|disk space|storage|hardware|rendimiento|performance)\b", t) and \
            not re.search(r"\b(busca|find|search)\b", t):
        return Intent("tool", "system_status")
    if re.search(r"\b(que|which|what)\b.*\b(consume|consumen|consuming|using|usa|usan|gasta|gastan)\b.*"
                 r"\b(recursos|resources|cpu|ram|memoria|memory)\b", t) or re.search(
            r"\b(procesos? (?:que mas|pesados?)|top processes|heavy processes)\b", t):
        return Intent("tool", "top_processes", {"sort": "ram" if re.search(r"\b(ram|memoria|memory)\b", t) else "cpu"})
    if re.search(r"\b(que|cuales|which|what)\b.*\b(aplicaciones|apps|programas|ventanas|windows|applications)\b.*"
                 r"\b(abiertas?|abiertos|open|running|ejecutandose|ejecucion)\b", t) or re.fullmatch(
            r"(?:aplicaciones abiertas|apps abiertas|open apps|lista (?:de )?aplicaciones)", t):
        return Intent("tool", "list_open_apps")
    if re.search(r"\b(procesos|processes)\b", t):
        m = re.search(r"\b(?:de|of|named|llamados?)\s+([\w.\- ]+)$", raw)
        return Intent("tool", "list_processes", {"filter": m.group(1).strip()} if m else {})

    # --- screenshot
    if re.search(r"\b(captura de pantalla|screenshot|pantallazo|captura la pantalla|screen capture)\b", t):
        if re.search(r"\b(analiza|describe|que ves|what do you see|interpreta|explica)\b", t):
            return Intent("tool", "screenshot", {"_then": "analyze_image"})
        return Intent("tool", "screenshot")

    # --- project search (number pattern)
    m = re.search(PROJECT_NUM, raw)
    if m and re.search(r"\b(proyecto|project|busca|find|search|abre|open|localiza|donde esta|where is)\b", t):
        if re.search(r"\b(reporte|report|informe)\b", t):
            return Intent("tool", "project_report", {"number": m.group(0)})
        return Intent("tool", "find_project", {"number": m.group(0)})

    # --- content search
    m = re.search(r"\b(?:busca|buscar|encuentra|search|find|look for)\b\s+(?:(?:los|las|todos los|all|the)\s+)?"
                  r"(?:documentos?|archivos?|ficheros?|pdfs?|documents?|files?)\s+"
                  r"(?:que\s+(?:mencionen|menciona|contengan|contiene|hablen de|hable de|digan)|"
                  r"(?:that\s+)?(?:mention(?:s|ing)?|contain(?:s|ing)?|about|with|con|sobre|acerca de|de))\s+(.+)$",
                  raw, re.I)
    if m:
        q = m.group(1).strip(" \"'«»")
        return Intent("tool", "search_content", {"query": q})

    # --- file search by name
    m = re.search(r"\b(?:busca|buscar|encuentra|search|find|look for|localiza)\b\s+(?:el|la|los|las|the|un|una|mis|my)?\s*"
                  r"(?:archivos?|ficheros?|documentos?|files?|documents?|planos?|dwgs?|pdfs?|excels?)\s+"
                  r"(?:llamados?|named|called|con nombre|de nombre)?\s*(.+)$", raw, re.I)
    if m:
        q = re.sub(r"^(?:del?|de la|de los|of the|of|for|para)\s+", "", m.group(1).strip(" \"'«»"), flags=re.I)
        kind = re.search(r"\b(dwgs?|planos?|pdfs?|excels?)\b", t)
        if kind:
            ext = {"dwg": "*.dwg", "plano": "*.dwg", "pdf": "*.pdf", "excel": "*.xlsx"}[kind.group(1).rstrip("s")]
            if q.lower() in ("", kind.group(1)):
                q = ext
        return Intent("tool", "search_files", {"query": q})

    # --- documents (attachment / path / "this")
    path_m = re.search(r"([A-Za-z]:\\[^\"'<>|]+\.\w{2,5}|/(?:[\w.\- ]+/)+[\w.\- ]+\.\w{2,5})", raw)
    doc_args = {"path": path_m.group(1).strip()} if path_m else {}
    if re.search(r"\b(contrato|contract|agreement)\b", t) and re.search(
            r"\b(analiza|analizar|revisa|revisar|analyze|review|riesgos|risks|clausulas|clauses)\b", t):
        return Intent("tool", "analyze_contract", doc_args)
    if re.search(r"\b(reunion|meeting|minuta|minutes|junta)\b", t) and re.search(
            r"\b(tareas|tasks|acciones|actions|decisiones|decisions|extrae|extract|pendientes|action items)\b", t):
        if re.search(r"\b(excel|seguimiento|tracking)\b", t):
            return Intent("tool", "create_tracking_list", {"project": "Reunion", "source_path": doc_args.get("path", "")})
        return Intent("tool", "extract_meeting_actions", doc_args)
    if re.search(r"\b(lista de seguimiento|tracking list|seguimiento del proyecto)\b", t):
        m2 = re.search(PROJECT_NUM, raw)
        return Intent("tool", "create_tracking_list", {"project": m2.group(0) if m2 else "Proyecto"})
    if re.search(r"\b(transcribe|transcribir|transcripcion|transcription|transcript)\b", t):
        return Intent("tool", "transcribe_audio", doc_args)
    if re.search(r"\b(resume|resumen|resumir|summarize|summary|sintetiza|tl;?dr)\b", t) and (
            has_attachment or doc_args or re.search(r"\b(pdf|documento|document|archivo|file|este|esta|this)\b", t)):
        focus = re.search(r"\b(?:centrate en|enfocado en|focus on|sobre)\s+(.+)$", raw, re.I)
        a = dict(doc_args)
        if focus:
            a["focus"] = focus.group(1)
        return Intent("tool", "summarize_document", a)
    if re.search(r"\b(imagen|image|foto|photo|captura|picture|plano escaneado)\b", t) and re.search(
            r"\b(que hay|que ves|describe|analiza|interpreta|what'?s in|what do you see|explain|lee|read)\b", t):
        return Intent("tool", "analyze_image", {**doc_args, "question": raw})

    # --- scripts
    if re.search(r"\b(lista|muestra|list|show)\b.*\bscripts?\b", t):
        return Intent("tool", "list_scripts")
    m = re.search(r"\b(?:ejecuta|corre|run|execute|lanza)\s+(?:el\s+)?script\s+([\w\-./\\]+)", raw, re.I)
    if m:
        return Intent("tool", "run_script", {"name": m.group(1)})

    # --- index
    if re.search(r"\b(indexa|reindexa|index|reindex|actualiza el indice|update the index)\b", t):
        return Intent("tool", "index_documents")

    # --- close / open applications
    m = re.match(r"^(?:por favor\s+)?(?:cierra|cerrar|close|quit|termina|mata|kill)\s+(?:la aplicacion\s+|el programa\s+|la app\s+)?(.+)$", t)
    if m:
        return Intent("tool", "close_app", {"name": m.group(1), "force": bool(re.search(r"\b(mata|kill|forz|force)", t))})
    m = re.match(r"^(?:por favor\s+)?(?:abre|abrir|abreme|inicia|iniciar|lanza|arranca|ejecuta|open|launch|start|run)\s+"
                 r"(?:la aplicacion\s+|el programa\s+|la app\s+|the app\s+|app\s+)?(.+?)(?:\s+por favor|\s+please)?$", t)
    if m and len(m.group(1)) < 60:
        target = m.group(1)
        if path_m:
            return Intent("tool", "open_document", {"path": path_m.group(1)})
        return Intent("tool", "open_app", {"name": target})
    return None


HELP_TEXT_ES = """Puedo ayudarte con:
• Abrir/cerrar aplicaciones: «abre Blender», «cierra Excel»
• Hardware: «¿temperatura de mi GPU?», «estado del sistema», «¿qué consume más recursos?»
• Archivos: «busca el proyecto 26-03006.02», «busca documentos que mencionen PBO 128»
• Documentos: adjunta un PDF y di «resume este PDF», «analiza este contrato»
• Reuniones: «transcribe esta grabación», «extrae las tareas de esta reunión»
• Blender/CAD: «ejecuta este render de Blender», scripts autorizados de AutoCAD/Civil 3D
• Recordatorios y memoria: «recuérdame llamar a Juan en 20 minutos», «recuerda que…»
• Capturas: «haz una captura de pantalla y descríbela»
Di «para todo» para la parada de emergencia."""

HELP_TEXT_EN = """I can help with:
• Apps: "open Blender", "close Excel"
• Hardware: "what's my GPU temperature?", "system status"
• Files: "find project 26-03006.02", "find documents mentioning PBO 128"
• Documents: attach a PDF and say "summarize this PDF", "analyze this contract"
• Meetings: "transcribe this recording", "extract the action items from this meeting"
• Blender/CAD: "run this Blender render", authorized AutoCAD/Civil 3D scripts
• Reminders & memory: "remind me to call John in 20 minutes"
Say "stop everything" for the emergency stop."""
