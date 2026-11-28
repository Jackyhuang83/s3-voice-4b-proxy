"""P1-2 low-cost, text-only OpenAI-compatible Chat Completions broker.

Reuses the existing A05 provider wire contract (/v1/chat/completions, SSE).
No separate LLM, no ASR, no TTS, no public provider API key, no extra daemon.
Only the owner can call this module via the P1-1 authenticated handler.
"""

import base64
import binascii
import ipaddress
import json
import os
import pathlib
import re
import stat
import threading
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2] / "webui"
FILES = {
    "/webui/": ("index.html", "text/html; charset=utf-8"),
    "/webui/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/webui/app.css": ("app.css", "text/css; charset=utf-8"),
    "/webui/audio-opus.mjs": ("audio-opus.mjs", "text/javascript; charset=utf-8"),
    "/webui/audio-ui.mjs": ("audio-ui.mjs", "text/javascript; charset=utf-8"),
    "/webui/audio-worklet.js": ("audio-worklet.js", "text/javascript; charset=utf-8"),
    "/webui/vendor/libopus/dist/index.js": ("vendor/libopus/dist/index.js", "text/javascript; charset=utf-8"),
    "/webui/vendor/libopus/dist/generated/libopus.generated.mjs": ("vendor/libopus/dist/generated/libopus.generated.mjs", "text/javascript; charset=utf-8"),
}
MAX_REQUEST_BYTES = 3 * 1024 * 1024  # single inline image
MAX_TEXT_REQUEST_BYTES = 32768
MAX_IMAGE_BYTES = 2 * 1024 * 1024
MAX_HISTORY = 20
MAX_CONTENT = 2000
MAX_TOTAL_CONTENT = 24000
MAX_OUTPUT_BYTES = 512000  # bounded upstream search metadata
# At most two simultaneous external API streams, minimizing surprise spend.
SLOTS = threading.BoundedSemaphore(2)


def validate_catalog(items):
    if not isinstance(items, list) or not (0 <= len(items) <= 4):
        raise ValueError("model catalog must contain 0-4 entries")
    result = {}
    for obj in items:
        if not isinstance(obj, dict):
            raise ValueError("model entry must be an object")
        identity = obj.get("id")
        label = obj.get("label")
        model = obj.get("model")
        base = obj.get("base_url")
        key = obj.get("api_key")
        if not isinstance(identity, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,23}", identity):
            raise ValueError("invalid model alias")
        if not isinstance(label, str) or not (1 <= len(label) <= 60):
            raise ValueError("invalid model label")
        if not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9._:/@+-]{1,128}", model):
            raise ValueError("invalid model id")
        if not isinstance(key, str) or not (8 <= len(key) <= 2048) or any(ord(c) < 33 or ord(c) > 126 for c in key):
            raise ValueError("invalid private API key")
        if not isinstance(base, str) or len(base) > 400:
            raise ValueError("invalid base URL")
        parsed = urllib.parse.urlsplit(base)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or
                parsed.fragment or parsed.query or parsed.port not in (None, 443) or
                ((parsed.hostname == "generativelanguage.googleapis.com" and
                  parsed.path.rstrip("/") != "/v1beta") or
                 (parsed.hostname != "generativelanguage.googleapis.com" and
                  parsed.path.rstrip("/") not in ("/v1", "")))):
            raise ValueError("model provider must use approved HTTPS /v1 endpoint")
        hostname = parsed.hostname
        if hostname.lower() in ("localhost", "localhost.localdomain") or hostname.endswith(".local"):
            raise ValueError("private model provider host denied")
        try:
            ip = ipaddress.ip_address(hostname)
            if not ip.is_global:
                raise ValueError("nonpublic model provider address denied")
        except ValueError as e:
            if str(e).endswith("denied"):
                raise
        if identity in result:
            raise ValueError("duplicate model alias")
        search_mode = obj.get("web_search", "off")
        if search_mode not in ("off", "deepseek", "openai_responses", "gemini_interactions"):
            raise ValueError("unsupported official web search mode")
        if search_mode == "gemini_interactions" and (
                hostname != "generativelanguage.googleapis.com" or
                not model.startswith("gemini-")):
            raise ValueError("Gemini grounding requires direct official Gemini model")
        vision = obj.get("vision", False)
        if type(vision) is not bool:
            raise ValueError("vision capability must be boolean")
        result[identity] = {
            "id": identity, "label": label, "model": model,
            "base_url": base.rstrip("/"), "api_key": key,
            "web_search": search_mode, "vision": vision
        }
    return result


def read_catalog(env):
    path = env.get("S3_WEBUI_MODELS_FILE", "")
    if not path:
        return {}
    if not pathlib.Path(path).is_absolute() or not (
        path.startswith("/run/secrets/") or
        path.startswith("/opt/s3-voice-webui/private/")
    ):
        raise ValueError("model catalog path must be under approved private directory")
    info = os.stat(path)
    if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) & 0o077:
        raise ValueError("model catalog must be a private regular file")
    if info.st_size > 16384:
        raise ValueError("model catalog too large")
    return validate_catalog(json.loads(pathlib.Path(path).read_text(encoding="utf-8")))


def static_target(request_path):
    """Allow Access callback query strings only on the public landing page.

    Other static paths and all owner/API/auth routes stay exact; a query string
    cannot widen a privileged route, reveal a token, or become a file path.
    """
    if request_path == "/webui" or request_path in FILES:
        return request_path
    if request_path.startswith(("/webui?", "/webui/?")):
        return request_path.split("?", 1)[0]
    return None


def serve_static(handler):
    target = static_target(handler.path)
    if target == "/webui":
        handler.send_response(302)
        handler.send_header("Location", "/webui/")
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("Content-Length", "0")
        handler.end_headers()
        return
    if target is None or target not in FILES:
        return handler.deny(404)
    relative, mime = FILES[target]
    try:
        content = (ROOT / relative).read_bytes()
    except OSError:
        return handler.deny(503)
    handler.send_response(200)
    handler.send_header("Content-Type", mime)
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("X-Frame-Options", "DENY")
    handler.send_header("Referrer-Policy", "no-referrer")
    handler.send_header("Content-Security-Policy",
        "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self'; "
        "connect-src 'self'; img-src 'self' data:; base-uri 'none'; "
        "form-action 'self'; object-src 'none'; frame-ancestors 'none'")
    handler.send_header("Content-Length", str(len(content)))
    handler.end_headers()
    handler.wfile.write(content)


def visible_models(handler):
    if not handler.server.state.active(handler.cookie()):
        return handler.deny(401)
    handler.respond(200, {"models": [
        {"id": model["id"], "label": model["label"],
         "web_search": model.get("web_search", "off") != "off",
         "vision": model.get("vision", False)}
        for model in handler.server.cfg.models.values()
    ]})


def checked_image_data(image_data):
    """Reject URL fetching: accept only bounded inline JPEG, PNG or WebP."""
    if not isinstance(image_data, str) or len(image_data) > 4 * MAX_IMAGE_BYTES // 3 + 64:
        raise ValueError("invalid image size")
    match = re.fullmatch(r"data:image/(jpeg|png|webp);base64,([A-Za-z0-9+/]+={0,2})", image_data)
    if not match:
        raise ValueError("invalid image data URL")
    try:
        image = base64.b64decode(match.group(2), validate=True)
    except binascii.Error as exc:
        raise ValueError("invalid image encoding") from exc
    if not (12 <= len(image) <= MAX_IMAGE_BYTES):
        raise ValueError("image exceeds 2MiB")
    checks = {
        "jpeg": image.startswith(b"\xff\xd8\xff"),
        "png": image.startswith(b"\x89PNG\r\n\x1a\n"),
        "webp": image.startswith(b"RIFF") and image[8:12] == b"WEBP",
    }
    if not checks[match.group(1)]:
        raise ValueError("image MIME and header mismatch")
    return image_data


def check_messages(data, models):
    if not isinstance(data, dict):
        raise ValueError("invalid object")
    identity = data.get("model")
    if not isinstance(identity, str) or identity not in models:
        raise ValueError("unknown model")
    model = models[identity]
    search = data.get("search", False)
    if type(search) is not bool or (search and model.get("web_search", "off") == "off"):
        raise ValueError("web search not enabled for this model")
    image_data = data.get("image_data")
    if image_data is not None:
        if model.get("vision") is not True:
            raise ValueError("image input not enabled for this model")
        image_data = checked_image_data(image_data)
    messages = data.get("messages")
    if not isinstance(messages, list) or not (1 <= len(messages) <= MAX_HISTORY):
        raise ValueError("invalid history length")
    total = 0
    cleaned = []
    for item in messages:
        if not isinstance(item, dict) or item.get("role") not in ("user", "assistant"):
            raise ValueError("invalid role")
        content = item.get("content")
        if not isinstance(content, str) or not (1 <= len(content) <= MAX_CONTENT):
            raise ValueError("invalid message length")
        total += len(content)
        if total > MAX_TOTAL_CONTENT:
            raise ValueError("history too large")
        cleaned.append({"role": item["role"], "content": content})
    if cleaned[-1]["role"] != "user":
        raise ValueError("last message must be user")
    return model, cleaned, image_data, search


def build_official_request(model, messages, image_data=None, search=False):
    """Map to official provider formats. Server-side tools run at provider."""
    mode = model.get("web_search", "off") if search else "off"
    if model["base_url"] == "https://generativelanguage.googleapis.com/v1beta":
        # Native stateless Interactions API: preserve all existing chat roles.
        # Google Search is a provider-executed tool, not OpenAI function-calling.
        steps = []
        for index, message in enumerate(messages):
            blocks = [{"type": "text", "text": message["content"]}]
            if image_data is not None and index == len(messages) - 1:
                mime, encoded = image_data[5:].split(";base64,", 1)
                blocks.append({"type": "image", "mime_type": mime, "data": encoded})
            steps.append({
                "type": "user_input" if message["role"] == "user" else "model_output",
                "content": blocks
            })
        payload = {"model": model["model"], "input": steps, "store": False,
                   "generation_config": {"max_output_tokens": 2048}}
        if mode == "gemini_interactions":
            payload["tools"] = [{"type": "google_search"}]
        return model["base_url"] + "/interactions", payload, "gemini"
    if mode == "openai_responses":
        items = []
        for index, message in enumerate(messages):
            item = dict(message)
            if image_data is not None and index == len(messages) - 1:
                item["content"] = [
                    {"type": "input_text", "text": message["content"]},
                    {"type": "input_image", "image_url": image_data, "detail": "auto"}
                ]
            items.append(item)
        return model["base_url"] + "/responses", {
            "model": model["model"], "input": items,
            "tools": [{"type": "web_search"}],
            "stream": True, "max_output_tokens": 2048
        }, "responses"
    items = [dict(message) for message in messages]
    if image_data is not None:
        items[-1]["content"] = [
            {"type": "text", "text": items[-1]["content"]},
            {"type": "image_url", "image_url": {"url": image_data, "detail": "auto"}}
        ]
    request = {"model": model["model"], "messages": items,
               "stream": True, "max_tokens": 1024}
    if mode == "deepseek":
        request["tools"] = [{"type": "deepseek_web_search"},
                            {"type": "deepseek_read_url"}]
        request["thinking"] = {"type": "disabled"}
    return model["base_url"] + "/chat/completions", request, "chat"


def safe_citation(annotation):
    if not isinstance(annotation, dict):
        return None
    item = annotation.get("url_citation", annotation)
    if not isinstance(item, dict):
        return None
    url = item.get("url", "")
    if not isinstance(url, str) or len(url) > 2048:
        return None
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        return None
    title = item.get("title", url)
    if not isinstance(title, str):
        title = url
    return {"url": url, "title": title[:150]}


def parse_official_event(event, protocol):
    """Forward only final text and public citations, never tool internals."""
    if protocol == "responses":
        kind = event.get("type")
        if kind == "response.output_text.delta":
            return event.get("delta"), []
        if kind == "response.output_text.annotation.added":
            citation = safe_citation(event.get("annotation"))
            return None, [citation] if citation else []
        if kind in ("response.failed", "response.incomplete", "error"):
            raise ValueError("provider response failed")
        return None, []
    if "error" in event:
        raise ValueError("provider chat stream failed")
    choices = event.get("choices")
    if not isinstance(choices, list) or not choices:
        return None, []
    delta = choices[0].get("delta", {})
    if not isinstance(delta, dict):
        return None, []
    sources = []
    for annotation in delta.get("annotations") or []:
        citation = safe_citation(annotation)
        if citation:
            sources.append(citation)
    return delta.get("content"), sources


def parse_gemini_response(event):
    """Extract only final model text and official url_citation annotations."""
    if not isinstance(event, dict) or event.get("status") != "completed":
        raise ValueError("incomplete Gemini interaction")
    segments, citations, searched = [], [], False
    for step in event.get("steps", []):
        if not isinstance(step, dict):
            continue
        if step.get("type") == "google_search_call":
            searched = True
        if step.get("type") != "model_output":
            continue
        for block in step.get("content") or []:
            if not isinstance(block, dict) or block.get("type") != "text":
                continue
            value = block.get("text")
            if isinstance(value, str):
                segments.append(value)
            for annotation in block.get("annotations") or []:
                source = safe_citation(annotation)
                if source and len(citations) < 8 and source not in citations:
                    citations.append(source)
    text = "".join(segments)
    if not text.strip() or len(text) > 50000:
        raise ValueError("Gemini returned no bounded final text")
    return text, citations, searched


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        # An upstream redirect must never forward the private bearer key.
        return None


def forward_text(handler):
    if not handler.server.state.active(handler.cookie()):
        return handler.deny(401)
    if handler.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
        return handler.deny(415)
    try:
        length = int(handler.headers.get("Content-Length", "-1"))
        if not 0 < length <= MAX_REQUEST_BYTES:
            return handler.deny(413)
        obj = json.loads(handler.rfile.read(length))
        if length > MAX_TEXT_REQUEST_BYTES and not obj.get("image_data"):
            return handler.deny(413)
        model, messages, image_data, search = check_messages(obj, handler.server.cfg.models)
    except (ValueError, UnicodeDecodeError, TypeError):
        return handler.deny(400)

    if not SLOTS.acquire(blocking=False):
        return handler.deny(429)
    try:
        endpoint, official_payload, protocol = build_official_request(
            model, messages, image_data, search)
        payload = json.dumps(official_payload, ensure_ascii=False,
                             separators=(",", ":")).encode("utf-8")
        headers = {
            "Authorization": "Bearer " + model["api_key"],
            "Content-Type": "application/json", "Accept": "text/event-stream"
        }
        if protocol == "gemini":
            headers = {"x-goog-api-key": model["api_key"],
                       "Api-Revision": "2026-05-20",
                       "Content-Type": "application/json",
                       "Accept": "application/json"}
        req = urllib.request.Request(
            endpoint, data=payload, headers=headers, method="POST"
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        try:
            upstream = opener.open(req, timeout=75 if search else 20)
        except (OSError, urllib.error.HTTPError):
            return handler.deny(503)
        with upstream:
            mime = upstream.headers.get("Content-Type", "").lower()
            expected = "application/json" if protocol == "gemini" else "text/event-stream"
            if upstream.status != 200 or expected not in mime:
                return handler.deny(503)
            if protocol == "gemini":
                body = upstream.read(MAX_OUTPUT_BYTES + 1)
                if len(body) > MAX_OUTPUT_BYTES:
                    return handler.deny(503)
                try:
                    answer, sources, _ = parse_gemini_response(json.loads(body))
                except (ValueError, TypeError, UnicodeDecodeError):
                    return handler.deny(503)
            handler.send_response(200)
            handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
            handler.send_header("Cache-Control", "no-store, no-transform")
            handler.send_header("X-Content-Type-Options", "nosniff")
            handler.send_header("X-Accel-Buffering", "no")
            handler.send_header("Referrer-Policy", "no-referrer")
            handler.send_header("Connection", "close")
            handler.end_headers()
            handler.close_connection = True
            if protocol == "gemini":
                # Adapt the final official response to the unchanged WebChat SSE.
                handler.wfile.write(("data: " + json.dumps(
                    {"delta": answer}, ensure_ascii=False) + "\n\n").encode("utf-8"))
                if sources:
                    handler.wfile.write(("data: " + json.dumps(
                        {"sources": sources}, ensure_ascii=False) + "\n\n").encode("utf-8"))
                handler.wfile.write(b"data: [DONE]\n\n")
                handler.wfile.flush()
                return

            sent = 0
            read = 0
            finished = False
            citations = {}
            def remember(source):
                if source and len(citations) < 8:
                    citations[source["url"]] = source
            for line in upstream:
                read += len(line)
                if read > MAX_OUTPUT_BYTES or len(line) > 65536:
                    break
                if not line.startswith(b"data:"):
                    continue
                raw = line[5:].strip()
                if raw == b"[DONE]":
                    finished = True
                    break
                try:
                    event = json.loads(raw)
                    delta, new_sources = parse_official_event(event, protocol)
                    for source in new_sources:
                        remember(source)
                    if protocol == "responses" and event.get("type") == "response.completed":
                        finished = True
                except (ValueError, TypeError, KeyError, IndexError):
                    break
                if not isinstance(delta, str) or len(delta) > 4096:
                    if delta is None:
                        continue
                    break
                sent += len(delta)
                if sent > 50000:
                    break
                data = json.dumps({"delta": delta}, ensure_ascii=False)
                handler.wfile.write(("data: " + data + "\n\n").encode("utf-8"))
                handler.wfile.flush()
            if finished and sent:
                if citations:
                    data = json.dumps({"sources": list(citations.values())},
                                      ensure_ascii=False)
                    handler.wfile.write(("data: " + data + "\n\n").encode("utf-8"))
                handler.wfile.write(b"data: [DONE]\n\n")
                handler.wfile.flush()
            else:
                handler.wfile.write(b'data: {"error":"stream_interrupted"}\n\n')
                handler.wfile.flush()
    except (OSError, ValueError, TypeError):
        # No provider error string, bearer key or user text goes to logs.
        # Once SSE starts, terminate without [DONE] on unexpected failures.
        pass
    finally:
        SLOTS.release()
