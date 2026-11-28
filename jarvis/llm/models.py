"""Model catalogue tuned for an RTX 5070 (12 GB VRAM) + 32 GB RAM.

Sizes are approximate Q4_K_M download sizes / resident VRAM with 8k context.
The installer only pulls the *recommended* set after checking free disk and
VRAM. Everything is configurable in Settings.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class ModelSpec:
    name: str
    role: str  # chat | vision | embed | code
    size_gb: float
    vram_gb: float
    languages: str
    tools: bool
    notes: str
    recommended: bool = False


CATALOG: list[ModelSpec] = [
    ModelSpec("qwen3:8b", "chat", 5.2, 6.5, "es/en + 100 idiomas", True,
              "Mejor equilibrio velocidad/calidad con tool-calling nativo. Predeterminado.", True),
    ModelSpec("qwen2.5vl:7b", "vision", 6.0, 7.5, "es/en", False,
              "Visión: capturas de pantalla, planos, fotos de obra, OCR.", True),
    ModelSpec("nomic-embed-text", "embed", 0.27, 0.6, "en (aceptable es)", False,
              "Embeddings para búsqueda semántica (opcional).", True),
    ModelSpec("gemma3:12b", "vision", 8.1, 10.5, "es/en", False,
              "Alternativa multimodal de mayor calidad; ocupa casi toda la VRAM."),
    ModelSpec("qwen3:14b", "chat", 9.3, 11.0, "es/en", True,
              "Más razonamiento; deja poca VRAM para Whisper. Usar sin voz simultánea."),
    ModelSpec("llama3.1:8b", "chat", 4.9, 6.2, "en (es correcto)", True, "Alternativa estable."),
    ModelSpec("qwen2.5-coder:7b", "code", 4.7, 6.0, "en", True, "Scripts AutoCAD/Blender/PowerShell."),
]

# Budget: chat (6.5) + whisper large-v3-turbo fp16 (~1.6) + overhead fits in 12 GB.
# Vision model is loaded on demand; Ollama unloads the idle model automatically.


def recommended(vram_gb: float | None = None) -> list[ModelSpec]:
    rec = [m for m in CATALOG if m.recommended]
    if vram_gb is not None and vram_gb < 8:
        rec = [m for m in rec if m.vram_gb <= vram_gb - 1] or [ModelSpec(
            "qwen3:4b", "chat", 2.6, 3.5, "es/en", True, "Fallback para GPUs pequeñas", True)]
    return rec


def catalog_dicts() -> list[dict]:
    return [asdict(m) for m in CATALOG]
