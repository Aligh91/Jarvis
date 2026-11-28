"""Civil-engineering PM analysis: projects, contracts, meetings, reports.

All heuristics work offline; when the local LLM is available it refines the
results. Only fictitious data is used in tests (see tests/fixtures).
"""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

from jarvis.tools.extract import file_kind

# --------------------------------------------------------------- projects
PROJECT_RE_DEFAULT = r"\b\d{2}-\d{4,5}(?:\.\d{1,3})?\b"


def find_project_numbers(text: str, regex: str = PROJECT_RE_DEFAULT) -> list[str]:
    return list(dict.fromkeys(re.findall(regex, text)))


def project_matches(name: str, number: str) -> bool:
    """'26-03006.02' matches folders '26-03006.02 Foo', '26-03006_02', '2603006.02'."""
    n = name.lower()
    num = number.lower()
    variants = {num, num.replace(".", "_"), num.replace(".", "-"), num.replace("-", ""), num.replace(".", " ")}
    if any(v in n for v in variants):
        return True
    base = num.split(".")[0]
    return "." not in num and base in n


def classify_project_files(paths: list[str]) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = {"cad": [], "pdf": [], "excel": [], "word": [], "blender": [], "audio": [],
                                    "image": [], "other": []}
    for p in paths:
        groups[file_kind(p)].append(p)
    return groups


# -------------------------------------------------------------- contracts
CLAUSES = {
    "parties": [r"\b(entre|between)\b.{0,200}?\b(y|and)\b", r"\b(contratista|contractor|owner|propietario|cliente|client)\b"],
    "scope": [r"\b(alcance|scope of (work|services))\b"],
    "price": [r"(\$|USD|US\$|€|MXN)\s?[\d.,]{3,}", r"\b(precio|monto|contract (sum|price)|lump sum|suma alzada)\b"],
    "payment_terms": [r"\b(net\s?\d{2}|\d{2,3}\s*(días|days))\b", r"\b(forma de pago|payment terms?|pago[s]? mensual)"],
    "retainage": [r"\b(retenci[oó]n|retainage|retention)\b"],
    "schedule": [r"\b(plazo|substantial completion|terminaci[oó]n sustancial|notice to proceed|orden de inicio|cronograma|schedule)\b"],
    "liquidated_damages": [r"\b(liquidated damages|penalizaci[oó]n|pena convencional|daños liquidados)\b"],
    "insurance": [r"\b(seguro|insurance|p[oó]liza|bond|fianza)\b"],
    "indemnification": [r"\b(indemni[zf]\w*|hold harmless)\b"],
    "termination": [r"\b(terminaci[oó]n anticipada|rescisi[oó]n|termination for (cause|convenience))\b"],
    "change_orders": [r"\b(change orders?|[oó]rdenes de cambio|modificaciones? al contrato)\b"],
    "warranty": [r"\b(garant[ií]a|warranty)\b"],
    "dispute": [r"\b(arbitra(je|tion)|disputes?|controversias?|jurisdicci[oó]n|governing law)\b"],
    "confidentiality": [r"\b(confidencial\w*|confidentiality|non-disclosure)\b"],
}
CLAUSE_LABELS_ES = {
    "parties": "Partes", "scope": "Alcance", "price": "Precio / monto", "payment_terms": "Condiciones de pago",
    "retainage": "Retenciones", "schedule": "Plazos", "liquidated_damages": "Penalizaciones / daños liquidados",
    "insurance": "Seguros y fianzas", "indemnification": "Indemnización", "termination": "Terminación",
    "change_orders": "Órdenes de cambio", "warranty": "Garantías", "dispute": "Resolución de disputas",
    "confidentiality": "Confidencialidad",
}
RISK_FLAGS = [
    (r"\b(unlimited liability|responsabilidad ilimitada)\b", "Responsabilidad ilimitada"),
    (r"\b(pay[- ]when[- ]paid|pay[- ]if[- ]paid|pago cuando se pague)\b", "Cláusula pay-when/if-paid"),
    (r"\b(consequential damages|daños consecuenciales)\b", "Daños consecuenciales (revisar exclusión)"),
    (r"\b(no damages? for delay|sin compensaci[oó]n por demora)\b", "No damages for delay"),
    (r"\b(sole discretion|a su entera discreci[oó]n|exclusivo criterio)\b", "Decisiones a discreción unilateral"),
    (r"\b(termination for convenience|terminaci[oó]n por conveniencia)\b", "Terminación por conveniencia"),
    (r"\b(waive[sr]?|renuncia)\b.{0,40}\b(claims?|reclamaciones?|derechos?)\b", "Renuncia a reclamaciones"),
    (r"\b(\d{1,2}(?:[.,]\d+)?)\s?%\s?(de )?(retenci[oó]n|retainage)", "Retención porcentual (verificar %)"),
]


def _sentences(text: str) -> list[str]:
    text = re.sub(r"[ \t]+", " ", text)
    return [s.strip() for s in re.split(r"(?<=[.;:])\s+|\n{1,}", text) if len(s.strip()) > 15]


def analyze_contract(text: str) -> dict:
    sents = _sentences(text)
    clauses: dict[str, list[str]] = {}
    for key, pats in CLAUSES.items():
        hits = []
        for snt in sents:
            if any(re.search(p, snt, re.I) for p in pats):
                hits.append(snt[:400])
            if len(hits) >= 3:
                break
        if hits:
            clauses[key] = hits
    risks = []
    for pat, label in RISK_FLAGS:
        m = re.search(pat, text, re.I)
        if m:
            start = max(0, m.start() - 120)
            risks.append({"risk": label, "context": re.sub(r"\s+", " ", text[start:m.end() + 160]).strip()})
    amounts = list(dict.fromkeys(re.findall(r"(?:\$|USD|US\$|€|MXN)\s?[\d][\d.,]{2,}(?:\.\d{2})?", text)))[:10]
    dates = list(dict.fromkeys(re.findall(
        r"\b(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}-\d{2}-\d{2}|\d{1,2} de [a-záéíóú]+ de \d{4}|"
        r"(?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}, \d{4})\b",
        text, re.I)))[:15]
    durations = list(dict.fromkeys(re.findall(r"\b\d{1,4}\s*(?:días|dias|days|semanas|weeks|meses|months)(?:\s+(?:naturales|calendario|calendar|hábiles|working|business))?\b", text, re.I)))[:10]
    missing = [CLAUSE_LABELS_ES[k] for k in ("insurance", "indemnification", "termination", "change_orders",
                                              "dispute", "payment_terms") if k not in clauses]
    return {"clauses": clauses, "risks": risks, "amounts": amounts, "dates": dates, "durations": durations,
            "missing_clauses": missing}


def contract_report_md(name: str, a: dict, llm_summary: str | None = None) -> str:
    lines = [f"# Análisis preliminar de contrato: {name}", "",
             f"_Generado por JARVIS el {dt.datetime.now():%Y-%m-%d %H:%M}. Documento de apoyo: "
             "requiere revisión legal profesional._", ""]
    if llm_summary:
        lines += ["## Resumen ejecutivo", llm_summary, ""]
    lines += ["## Montos detectados", ", ".join(a["amounts"]) or "—", "",
              "## Fechas y plazos", ", ".join(a["dates"] + a["durations"]) or "—", "",
              "## Cláusulas identificadas"]
    for k, hits in a["clauses"].items():
        lines.append(f"### {CLAUSE_LABELS_ES.get(k, k)}")
        lines += [f"- {h}" for h in hits]
    lines += ["", "## Riesgos señalados"]
    lines += [f"- **{r['risk']}** — «{r['context']}»" for r in a["risks"]] or ["- No se detectaron patrones de riesgo comunes."]
    lines += ["", "## Cláusulas no encontradas (verificar)"]
    lines += [f"- {m}" for m in a["missing_clauses"]] or ["- —"]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------- meetings
ACTION_PATTERNS = [
    r"^\s*(?:[-*•]|\d+[.)])?\s*(?:acci[oó]n|action(?: item)?|tarea|todo|pendiente|ai)\s*[:\-]\s*(?P<t>.+)",
    r"(?P<who>[A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s[A-ZÁÉÍÓÚ][a-záéíóúñ]+)?)\s+(?:se encargar[aá] de|enviar[aá]|revisar[aá]|preparar[aá]|coordinar[aá]|entregar[aá]|will|to send|to review|to prepare|to coordinate|to submit)\s+(?P<t>.+)",
    r"(?:queda pendiente|se acord[oó] que|we need to|need to|hay que|debe(?:mos|rá|n)?)\s+(?P<t>.+)",
]
DECISION_PATTERNS = [
    r"^\s*(?:[-*•]|\d+[.)])?\s*(?:decisi[oó]n|decision|acuerdo|agreed|resolved)\s*[:\-]\s*(?P<t>.+)",
    r"(?:se decidi[oó]|se aprob[oó]|se acord[oó]|decidimos|we decided|it was agreed|approved)\s+(?:que\s+|to\s+|that\s+)?(?P<t>.+)",
]
DUE_RE = re.compile(r"\b(?:para el|antes del?|by|due|el)\s+((?:lunes|martes|miércoles|miercoles|jueves|viernes|monday|tuesday|wednesday|thursday|friday)|\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?|\d{1,2} de [a-z]+)", re.I)


def extract_meeting_items(text: str) -> dict:
    actions, decisions = [], []
    seen = set()
    for line in re.split(r"\n|(?<=[.!?])\s+", text):
        line = line.strip()
        if len(line) < 8:
            continue
        for pat in DECISION_PATTERNS:
            m = re.search(pat, line, re.I)
            if m and line not in seen:
                decisions.append({"decision": m.group("t").strip(" .")[:300]})
                seen.add(line)
                break
        if line in seen:
            continue
        for pat in ACTION_PATTERNS:
            m = re.search(pat, line, re.I if "who" not in pat else 0)
            if m and line not in seen:
                who = m.groupdict().get("who")
                due = DUE_RE.search(line)
                actions.append({"task": m.group("t").strip(" .")[:300], "owner": who or "",
                                "due": due.group(1) if due else ""})
                seen.add(line)
                break
    return {"actions": actions, "decisions": decisions}


def meeting_minutes_md(title: str, items: dict, summary: str | None = None) -> str:
    out = [f"# Minuta: {title}", "", f"_Generada por JARVIS {dt.datetime.now():%Y-%m-%d %H:%M}_", ""]
    if summary:
        out += ["## Resumen", summary, ""]
    out += ["## Decisiones"] + ([f"- {d['decision']}" for d in items["decisions"]] or ["- —"]) + [""]
    out += ["## Tareas", "| # | Tarea | Responsable | Fecha |", "|---|---|---|---|"]
    out += [f"| {n} | {a['task']} | {a['owner'] or '—'} | {a['due'] or '—'} |" for n, a in enumerate(items["actions"], 1)]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- reports
def write_tracking_xlsx(path: Path, project: str, rows: list[dict]) -> Path:
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Seguimiento"
    ws["A1"] = f"Seguimiento del proyecto {project}"
    ws["A1"].font = Font(bold=True, size=14, color="00B7EB")
    ws["A2"] = f"Generado {dt.datetime.now():%Y-%m-%d %H:%M} por JARVIS"
    headers = ["ID", "Tarea / Entregable", "Responsable", "Fecha límite", "Estado", "Prioridad", "Origen", "Notas"]
    ws.append([])
    ws.append(headers)
    hdr_row = ws.max_row
    for c in ws[hdr_row]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="0B1D33")
        c.alignment = Alignment(horizontal="center")
    for n, r in enumerate(rows, 1):
        ws.append([n, r.get("task", ""), r.get("owner", ""), r.get("due", ""), r.get("status", "Pendiente"),
                   r.get("priority", "Media"), r.get("source", ""), r.get("notes", "")])
    dv = DataValidation(type="list", formula1='"Pendiente,En curso,Bloqueado,Completado"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"E{hdr_row + 1}:E{hdr_row + max(200, len(rows))}")
    for col, w in zip("ABCDEFGH", (6, 60, 20, 14, 14, 10, 30, 40)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = ws.cell(row=hdr_row + 1, column=1)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(path))
    return path


def write_report_docx(path: Path, title: str, sections: list[tuple[str, str]]) -> Path:
    import docx
    from docx.shared import Pt, RGBColor

    d = docx.Document()
    h = d.add_heading(title, 0)
    for run in h.runs:
        run.font.color.rgb = RGBColor(0x0B, 0x1D, 0x33)
    p = d.add_paragraph(f"Reporte preliminar generado por JARVIS el {dt.datetime.now():%Y-%m-%d %H:%M}. "
                        "Borrador para revisión del Project Manager.")
    p.runs[0].font.size = Pt(9)
    for heading, body in sections:
        d.add_heading(heading, level=1)
        for para in body.split("\n"):
            if para.strip().startswith(("- ", "• ")):
                d.add_paragraph(para.strip()[2:], style="List Bullet")
            elif para.strip():
                d.add_paragraph(para.strip())
    path.parent.mkdir(parents=True, exist_ok=True)
    d.save(str(path))
    return path
