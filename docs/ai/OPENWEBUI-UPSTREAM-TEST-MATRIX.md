# P1-2 upstream-only acceptance: no bespoke search/voice reimplementation

Pinned image: ghcr.io/open-webui/open-webui:v0.13.4 standard (not slim).

This CI starts the official upstream container in an isolated Docker Compose project with non-secret placeholders, no published ports, no A03/A04/ESP32 files and no Cloudflare route. It probes **only** the official /health endpoint and verifies upstream-bundled DDGS package presence. Docker Compose source includes native image/voice settings but NO custom client or server code. Workflow destroys the CI volume on completion.

What this automated check can prove: upstream image can be pulled and starts, application is healthy; native DDGS is bundled; private configuration can be supplied through Docker Compose env_file, and production services are not part of this deployment.

What it cannot prove yet: actual VPS memory headroom; the existing provider credentials working with Open WebUI; real web queries and citations; a model capable of visual image interpretation; iPhone Safari audio permission/output; any prior custom XiaoZhi WebSocket audio behavior. Those require noninteractive authenticated production integration or an equivalent test environment with valid provider secrets. Owner explicitly declines participation in manual testing, so all unsupported acceptance remains BLOCKED rather than requesting user tests.

Official docs:
- https://docs.openwebui.com/getting-started/quick-start/?setup-method=docker-compose
- https://docs.openwebui.com/features/chat-conversations/web-search/providers/ddgs/
- https://docs.openwebui.com/features/chat-conversations/chat-features/voice-mode/
- https://docs.openwebui.com/reference/env-configuration/
