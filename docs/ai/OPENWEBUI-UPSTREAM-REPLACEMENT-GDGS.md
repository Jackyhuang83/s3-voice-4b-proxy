# S3-Voice WebUI: full upstream replacement and custom-code retirement

2026-11-29. Baseline branch: release/s3-voice-ui-v3-20261128, commit fba9f4a77a665842baade41f4c27637223e659ea.

## Scope and user constraints

Owner explicitly orders ALL assistant-developed browser WebUI search, image and voice functionality and related homemade compatibility/release logic removed, without fallback stubs. Retire the *WebUI* only; protect original XiaoZhi A03/A04 and ESP32 4B firmware, Cloudflare Access/Tunnel and unrelated projects. Do not run user-directed VPS tests or request private keys. No production mutation without independent authorized VPS access and completed upstream acceptance. The stable old Git ref remains a disaster recovery marker, not a runtime fallback.

## Mature upstream selection and evidence

* [Open WebUI](https://github.com/open-webui/open-webui), stable [v0.13.4](https://github.com/open-webui/open-webui/releases/tag/v0.13.4), published 2026-11-17.
* Pin official image ghcr.io/open-webui/open-webui:v0.13.4, never rolling main/latest. Use STANDARD image, not slim: official [Docker image matrix](https://docs.openwebui.com/getting-started/quick-start/?setup-method=docker-compose) specifies SLIM lacks built-in DDGS, Whisper and local TTS, so slim would violate standalone native search/voice without extra providers.
* Built-in [DDGS DuckDuckGo search](https://docs.openwebui.com/features/chat-conversations/web-search/providers/ddgs/) uses WEB_SEARCH_ENGINE=duckduckgo and ENABLE_WEB_SEARCH=true; no homemade provider search/citation interception, custom SSE, Google grounding iframe.
* Built-in [image attachment](https://docs.openwebui.com/features/), only vision-enabled models can actually interpret images. No homemade Canvas re-encoding or Python image_data handling.
* Built-in [voice mode](https://docs.openwebui.com/features/chat-conversations/chat-features/voice-mode/) and [audio settings](https://docs.openwebui.com/features/chat-conversations/audio/). This is NOT a proved drop-in replacement for custom XiaoZhi A03 WebSocket/Opus; do not invent a bridge.
* Existing private https://ai.vpsnat.com/v1 may be connected through native [OpenAI-compatible model provider](https://docs.openwebui.com/getting-started/quick-start/connect-a-provider/starting-with-openai-compatible/) only after real /models and /chat/completions support is proven. No LiteLLM installed without evidence.
* Official [environment configuration](https://docs.openwebui.com/reference/env-configuration/) supports WEBUI_SECRET_KEY, OPENAI_API_BASE_URL, OPENAI_API_KEY, owner admin provisioning, ENABLE_SIGNUP, ENABLE_OPENAI_API_PASSTHROUGH=false. Secrets never committed; do not assume existing models.json can be read as an env file.
* [License](https://docs.openwebui.com/license/) includes branding provisions; use upstream UI unmodified and retain notices.
* Historic VPS has about 3.6 GiB physical RAM, previously about 1.5 GiB available; standard image memory headroom and image pull are NOT proven. Any staging requires read-only resource check on the authorized VPS.

## Full GDGS roadmap: 8 PRs, two per stage

| Stage | Weight | PR count, per-PR weight | Deliverables; dependency; acceptance |
|---|---:|---|---|
| P0 audit | 15% | P0-1 8%, P0-2 7% | Official release/feature/voice/license evidence and exact deletion inventory; baseline protected; no prod mutation |
| P1 vanilla deployment | 40% | P1-1 20%, P1-2 20% | Pin vanilla image, isolated Docker Compose, existing-model API config; P0 prerequisite; official container health and proxy compatibility confirmed in isolated CI |
| P2 delete homemade code | 30% | P2-1 15%, P2-2 15% | Physically delete all WebUI custom runtime, search/image/voice modules, gateway configs, release scripts, tests and obsolete WebUI-specific CI/docs; P1 prerequisite; no A03/A04/4B changes |
| P3 acceptance and release | 15% | P3-1 8%, P3-2 7% | Standard Docker/CI verification of health, login, model, search, attachment, upstream voice; then production safe cutover and rollback only with authorized VPS access; cannot claim live PASS without it |

No bespoke search, voice codec, voice bridge, image processor, SSE proxy, user-auth sidecar, Caddy replacement, merge script or deployment/rollback Python is permitted. Simple Docker Compose and CI configuration are necessary adaptation, not feature reimplementation.

## Deletion inventory (replacement branch only)

- Entire custom webui directory (seven files): index.html, app.css, app.js, audio-opus.mjs, audio-ui.mjs, audio-worklet.js, grounding-frame.html.
- Custom runtime and installers: tools/ai/webui_auth.py, webui_text.py, webchat_official_release.py, webui_pilot.py, webui_preflight.py, webui_v2_publish.py, webui_v3_publish.py, webui-vendor-opus.sh.
- Entire deploy/ai/webui tree: Caddyfile.ci, Caddyfile.fragment, Caddyfile.isolated, docker-compose.ci.yml, docker-compose.isolated.ci.yml, docker-compose.isolated.example.yml, docker-compose.production.example.yml.
- WebUI-only tests: test_webchat_official_release.py, test_webchat_official_tools.py, test_webui_audio_ui.mjs, test_webui_auth.py, test_webui_caddy.py, test_webui_isolated_gateway.py, test_webui_official.py, test_webui_opus.mjs, test_webui_pilot.py, test_webui_pilot_docker.py, test_webui_preflight.py, test_webui_text.py, test_webui_v2.mjs, test_webui_v2.py, test_webui_v2_browser.mjs, test_webui_v2_publish.py, test_webui_v3_publish.py, webui_fake_voice.py.
- WebUI-only workflows: ai-webchat-release.yml, ai-webui-isolated.yml, ai-webui-p0.yml, ai-webui-p1-preflight.yml, ai-webui-p1-text.yml, ai-webui-p1.yml, ai-webui-p2.yml, ai-webui-v2.yml.
- Obsolete WebUI-specific docs including WEBCHAT and WEBUI plans; retain this replacement record.
- **Never delete:** tools/ai/a03-server.sh, a04-edge.sh, a05/a06 scripts, deploy/ai/a03 and a04, 4B ESP32 firmware, R1/R2 CI, Cloudflare and other VPS services.

## Acceptance and progress

Each PR requires verified source, CI, tested functionality where feasible, and a reversible production plan. Only merge after relevant acceptance evidence. Production safety and user secrets remain separate. New replacement project progress starts 0% (P0 0, P1 0, P2 0, P3 0); it does not inherit the 90% source progress of the rejected homemade project. Without a real VPS connector, stop short of production deployment and never ask user to run multiple diagnostics.
