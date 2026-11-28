# Integraciones

Todas desactivadas por defecto salvo Ollama/FFmpeg/Blender (locales). Se configuran en
`%LOCALAPPDATA%\Jarvis\config.json → integrations`. Los tokens van al almacén DPAPI:
`.venv\Scripts\python -m jarvis secret set home_assistant_token`.

```json
"integrations": {
  "n8n": {"enabled": true, "url": "http://127.0.0.1:5678", "webhooks": {"informe_semanal": "webhook/abc123"}},
  "home_assistant": {"enabled": true, "url": "http://homeassistant.local:8123", "allowed_domains": ["light", "scene"]},
  "comfyui": {"enabled": true, "url": "http://127.0.0.1:8188"},
  "docker": {"enabled": true},
  "claude_code": {"enabled": false},
  "civil3d_mcp": {"enabled": true, "transport": "stdio", "command": "C:\\Tools\\civil3d-mcp\\server.exe", "args": []},
  "mcp_otro": {"enabled": true, "command": "npx", "args": ["-y", "@algún/mcp-server"]}
}
```

| Integración | Herramientas | Riesgo |
|---|---|---|
| Ollama | (núcleo) | — |
| n8n | `n8n_trigger` | EXTERNAL (confirma siempre) |
| Home Assistant | `home_assistant` (dominios permitidos) | EXECUTE |
| ComfyUI | `comfyui_queue` | EXECUTE |
| Docker | `docker_ps` | READ |
| FFmpeg | `ffmpeg_convert` | WRITE |
| Claude Code | `claude_code_task` (requiere transferencia externa) | EXTERNAL |
| MCP (Civil 3D, etc.) | `mcp_list_tools`, `mcp_call` | EXECUTE (confirma) |
| Paperclip / HyperFrames | Adaptadores de estado (roadmap) | — |
| Blender / AutoCAD / Civil 3D | `blender_render`, `autocad_script` (engineering) | EXECUTE |

Las salidas de integraciones se marcan como **no confiables** (anti prompt‑injection) y el *egress guard*
bloquea destinos públicos salvo `allow_external_transfer`.
