# Hardware y optimización (Alienware Aurora ACT1250)

| Componente | Uso en JARVIS |
|---|---|
| RTX 5070 12 GB (Blackwell) | Ollama (CUDA), Faster‑Whisper fp16, Blender Cycles OptiX |
| Core Ultra 7 265KF (20 núcleos) | openWakeWord, VAD, Piper, indexación, CPU fallback |
| 32 GB DDR5 | Modelos de hasta 14B con offload parcial si hiciera falta |
| NVMe 1 TB | Modelos (~13 GB), índice FTS |

## Requisitos de driver
Blackwell necesita driver NVIDIA **≥ 572** (CUDA 12.8). INSTALL/DOCTOR lo comprueban con `nvidia-smi`.
Faster‑Whisper usa CTranslate2 + cuBLAS/cuDNN 9 instalados por pip (`nvidia-cublas-cu12`, `nvidia-cudnn-cu12`).
Si la GPU falla, cae automáticamente a CPU int8 y DOCTOR lo informa.

## Telemetría
- GPU: NVML (temperatura, uso, VRAM, potencia, ventilador, procesos).
- CPU/RAM/discos: psutil.
- **Temperatura de CPU**: Windows no la expone sin drivers. Opcional: ejecutar
  [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor) con
  *Options → Remote/WMI* activo; JARVIS lee `root/LibreHardwareMonitor` automáticamente.

## Modelos (ver `jarvis/llm/models.py`)
Recomendados: `qwen3:8b` (chat+tools), `qwen2.5vl:7b` (visión), `nomic-embed-text`.
Alternativas: `gemma3:12b` (visión de mayor calidad), `qwen3:14b` (más razonamiento, sin voz simultánea).
`python -m jarvis pull-models --dry-run` muestra qué se descargaría tras comprobar VRAM y disco.
