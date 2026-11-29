#!/usr/bin/env python3
"""Guarded WebChat search+image rollout. Reuses existing UI-v3 backup/probe/publish."""
import ast
import difflib
import importlib.util
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request

BASE = Path("/opt/s3-voice-webui")
SRC = BASE / "src"
PRIVATE = BASE / "private"
MODELS = PRIVATE / "models.json"
COMMIT = "b9d2f999c1276701169ca58f4671ba0670d925e7"
REPO = "Jackyhuang83/s3-voice-4b-proxy"
OLD_PUBLISH_COMMIT = "e11fa5c7dfa476ecb4497ed6372da1f3231744aa"
OLD_PUBLISH_BLOB = "31a577588897629f71b07b58301fb67354f69db0"
OLD = {
    "webui/index.html": "27c3c74e83b9b7f386ddfeea285f7c05bf291f13",
    "webui/app.css": "4200c04066e60ab59cc4cf31c3a4fd2b9e0e0d1b",
    "webui/app.js": "e2907dae0492cbfd6fa53346cb35c2aa2393163d",
    "tools/ai/webui_text.py": "4993aee97b01e9888d01b4bf4849ba312d795c09",
}
NEW = {
    "webui/index.html": "8456bc0a97f763c0fb6f6332a649777fca4cac9f",
    "webui/app.css": "d6010e4f83b0bb2e02af30288b235e324b473db1",
    "webui/app.js": "e5f8150b83f94d2a2132fac124c255737c858ec0",
    "tools/ai/webui_text.py": "ab7f73e765a5e1bf667f27c97dbf298d42742ff0",
}
# Exact reviewed previous broker blobs; no unknown server-side edits are overwritten.
# Early P1 and the merged GPT/DeepSeek/Gemini PR versions are in the same
# repository history. These are compat *input* baselines, not output assets.
REVIEWED_TEXT_BLOBS = {
    OLD["tools/ai/webui_text.py"],
    "3d7b337b7344b804e57a3864161911139d67cf7f",  # original P1
    "8b0f9efd7d1e313af18b33c56ec42dbbca8c3fe9",  # Opus P2
    "96d30118bdf646eae83ef8f3453d6fa441cbc467",  # PR #53
    "de89a8fa52b3d6f982ff386d7d2356d85e8ecbc7",  # PR #54
}
# Pinned verified merge bases; use the mature git merge-file algorithm.
MERGE_BASES = (
    (OLD_PUBLISH_COMMIT, OLD["tools/ai/webui_text.py"]),
    ("60332516d4cfc4dd526c7c5509c6e9b9c2a05de5",
     "3d7b337b7344b804e57a3864161911139d67cf7f"),
    ("3985f9c465c2f2260d4bb0ee0bbfccf67c9dcdfb",
     "8b0f9efd7d1e313af18b33c56ec42dbbca8c3fe9"),
    ("e4405fb6dbfd2541f833c8bb4376897d62dff736",
     "96d30118bdf646eae83ef8f3453d6fa441cbc467"),
    ("0e6beec92f483cbf214c4c833a1ea8c2add731dd",
     "de89a8fa52b3d6f982ff386d7d2356d85e8ecbc7"),
    (COMMIT, NEW["tools/ai/webui_text.py"]),
)
# Official provider, authentication, request and static-CSP contracts cannot
# be changed by an unknown production patch during automatic reconciliation.
LOCKED_DEFINITIONS = (
    "FILES", "validate_catalog", "read_catalog", "static_target",
    "serve_static", "visible_models", "checked_image_data",
    "check_messages", "build_official_request", "safe_citation",
    "official_request_headers", "google_search_suggestions",
    "parse_official_event", "NoRedirect", "forward_text",
)
GROUNDING_PATH = "webui/grounding-frame.html"
GROUNDING_BLOB = "87abd2dae826faec29458885d5e5bf2a974c38c8"
# Reviewed 64×64 solid blue PNG to verify actual visual understanding.
PNG = ("data:image/png;base64,"
       "iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAIAAAAlC+aJAAAAUUlEQVR42u3PMQ0A"
       "MAgAMJgG1OE/6JgKDpLWQbN64rIXxwkICAgICAgICAgICAgICAgICAgICAgICAgICA"
       "gICAgICAgICAgICAgICAgICAgICAgICAgICAjs+1Y6AdR9R7r8AAAAAElFTkSuQmCC")


class Blocked(RuntimeError):
    pass


def gate(value):
    if not value:
        # Pinpoint the failed safety condition without printing source, keys,
        # model responses or the owner's private configuration.
        caller = sys._getframe(1)
        raise Blocked("RELEASE_SAFETY_GATE_FAILED:" +
                      caller.f_code.co_name + ":" + str(caller.f_lineno))


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_existing_publisher():
    # The UI-v3 publisher was downloaded to /tmp in the last one-shot release
    # and is NOT part of the original staged SOURCE_FILES. Reuse its immutable
    # official reviewed GitHub blob, not an unverified local copy.
    path = SRC / "tools/ai/webui_v3_publish.py"
    if path.is_file() and not path.is_symlink():
        data = path.read_bytes()
    else:
        uri = ("https://raw.githubusercontent.com/" + REPO + "/" +
               OLD_PUBLISH_COMMIT + "/tools/ai/webui_v3_publish.py")
        req = urllib.request.Request(uri, headers={"User-Agent": "S3-Voice-Pinned-UIv3-Reuse"})
        with urllib.request.urlopen(req, timeout=25) as response:
            gate(response.status == 200)
            data = response.read(50001)
    digest = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
    gate(0 < len(data) <= 50000 and digest == OLD_PUBLISH_BLOB)
    with tempfile.NamedTemporaryFile(prefix="s3-original-publisher-", suffix=".py", delete=False) as tmp:
        tmp.write(data)
        filename = tmp.name
    try:
        return load(filename, "existing_guarded_v3_publisher")
    finally:
        os.unlink(filename)


def version(pub):
    return {p: pub.git_blob((SRC / p).read_bytes()) for p in OLD}


def verified_legacy_broker(pub):
    # AST-equivalence is accepted only against this pinned byte-reviewed file.
    # No remote search, no serving unknown source, and no arbitrary diff allowlist.
    uri = ("https://raw.githubusercontent.com/" + REPO + "/" +
           OLD_PUBLISH_COMMIT + "/tools/ai/webui_text.py")
    req = urllib.request.Request(uri, headers={"User-Agent": "S3-Voice-Legacy-Source-Audit"})
    with urllib.request.urlopen(req, timeout=25) as response:
        gate(response.status == 200)
        data = response.read(100001)
    gate(0 < len(data) <= 100000 and
         pub.git_blob(data) == OLD["tools/ai/webui_text.py"])
    return data


def approved_baseline(pub, current):
    # The front-end must remain the *exact* reviewed stable UI v3.
    for path in ("webui/index.html", "webui/app.css", "webui/app.js"):
        if current.get(path) != OLD[path]:
            raise Blocked("UNREVIEWED_STABLE_UI_FILE:" + path)
    path = SRC / "tools/ai/webui_text.py"
    if not path.is_file() or path.is_symlink():
        raise Blocked("BROKER_SOURCE_MISSING_OR_SYMLINK")
    digest = current["tools/ai/webui_text.py"]
    if digest in REVIEWED_TEXT_BLOBS:
        print("WEBCHAT_REVIEWED_LEGACY_BROKER_PASS", flush=True)
        return
    # Optional local comment/format-only changes are acceptable only when
    # Python's complete parsed AST is identical to pinned official old code.
    # This verifies behavior without running unknown VPS source code.
    try:
        remote_ast = ast.dump(ast.parse(verified_legacy_broker(pub).decode("utf-8")),
                              include_attributes=False)
        current_ast = ast.dump(ast.parse(path.read_text(encoding="utf-8")),
                               include_attributes=False)
        if current_ast == remote_ast:
            print("WEBCHAT_AST_EQUIVALENT_LEGACY_BROKER_PASS", flush=True)
            return
    except (SyntaxError, UnicodeError, OSError) as error:
        print("WEBCHAT_BROKER_AST_COMPARISON_NOT_PASSED:" +
              type(error).__name__, flush=True)
    print("WEBCHAT_UNKNOWN_LOCAL_BROKER_WILL_TRY_PINNED_GIT_MERGE", flush=True)
    return False


def verified_merge_base(pub, commit, expected):
    uri = ("https://raw.githubusercontent.com/" + REPO + "/" + commit +
           "/tools/ai/webui_text.py")
    request = urllib.request.Request(uri,
        headers={"User-Agent": "S3-Voice-Immutable-Merge-Base"})
    with urllib.request.urlopen(request, timeout=25) as response:
        gate(response.status == 200)
        data = response.read(100001)
    gate(0 < len(data) <= 100000 and pub.git_blob(data) == expected)
    return data


def source_definitions(source):
    tree = ast.parse(source.decode("utf-8"))
    result = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            result[node.name] = ast.dump(node, include_attributes=False)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name):
                    result[target.id] = ast.dump(node, include_attributes=False)
    return result


def immutable_top_level(source):
    # Imports, assignments, docstrings and any executable module statements
    # must be byte-independent AST-identical to the reviewed official output.
    tree = ast.parse(source.decode("utf-8"))
    return [ast.dump(node, include_attributes=False) for node in tree.body
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                     ast.ClassDef))]


def safe_local_helpers(merged, official):
    official_names = set(source_definitions(official))
    for node in ast.parse(merged.decode("utf-8")).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name not in official_names:
            if (node.decorator_list or node.args.defaults or
                    any(k is not None for k in node.args.kw_defaults)):
                return False
        elif isinstance(node, ast.ClassDef) and node.name not in official_names:
            return False
    return immutable_top_level(merged) == immutable_top_level(official)


def run_three_way(local, ancestor, official):
    # All sources and candidates live in 0700 private temp dir, never in GitHub.
    with tempfile.TemporaryDirectory(prefix=".s3-three-way-", dir=str(PRIVATE)) as folder:
        paths = [Path(folder) / name for name in ("local", "base", "official")]
        for path, data in zip(paths, (local, ancestor, official)):
            path.write_bytes(data)
            path.chmod(0o600)
        proc = subprocess.run(
            ["git", "merge-file", "--no-diff3", "-p", "--",
             str(paths[0]), str(paths[1]), str(paths[2])],
            capture_output=True, timeout=15, check=False)
        if proc.returncode != 0 or not proc.stdout or len(proc.stdout) > 100000:
            return None
        return proc.stdout


def reconcile_unknown_broker(pub, local, official):
    if len(local) > 100000 or not local:
        raise Blocked("LOCAL_BROKER_SIZE_GATE_FAILED")
    expected = source_definitions(official)
    for name in LOCKED_DEFINITIONS:
        gate(name in expected)
    successful = []
    for commit, expected_blob in MERGE_BASES:
        ancestor = (official if expected_blob == NEW["tools/ai/webui_text.py"]
                    else verified_merge_base(pub, commit, expected_blob))
        similarity = difflib.SequenceMatcher(
            None, ancestor.splitlines(), local.splitlines(),
            autojunk=False).ratio()
        if similarity < 0.80:
            continue
        merged = run_three_way(local, ancestor, official)
        if merged is None:
            continue
        try:
            compile(merged.decode("utf-8"), "reviewed_three_way_broker", "exec")
            got = source_definitions(merged)
            base_defs = source_definitions(ancestor)
            local_defs = source_definitions(local)
        except (UnicodeError, SyntaxError, ValueError):
            continue
        # Refuse to modify official entrypoints or their policy/credentials.
        if (any(got.get(name) != expected[name] for name in LOCKED_DEFINITIONS)
                or not safe_local_helpers(merged, official)):
            continue
        # Any new local helper must survive byte-identical in the parsed AST.
        extra = set(local_defs) - set(base_defs)
        if any(got.get(name) != local_defs[name] for name in extra):
            continue
        successful.append((similarity, pub.git_blob(merged), merged))
    if not successful:
        raise Blocked("LOCAL_BROKER_THREE_WAY_MERGE_UNSAFE:" + pub.git_blob(local))
    # Prefer the exact nearest ancestor; divergent results at equal similarity
    # indicate ambiguity, in which case keep the production service unchanged.
    successful.sort(key=lambda x: x[0], reverse=True)
    best = successful[0]
    if any(abs(s - best[0]) < 1e-9 and blob != best[1]
           for s, blob, _ in successful[1:]):
        raise Blocked("LOCAL_BROKER_MERGE_AMBIGUOUS")
    print("WEBCHAT_GIT_THREE_WAY_REUSE_PASS", flush=True)
    return best[2]


def protected(pub):
    # Retain original voice, device, gateway and authentication byte-hash guards.
    previous = pub.CODE_GUARDS
    try:
        pub.CODE_GUARDS = tuple(p for p in previous if p != "tools/ai/webui_text.py")
        return pub.protected_hashes()
    finally:
        pub.CODE_GUARDS = previous


def get_sources(pub):
    files = {}
    for path, expected in {**NEW, GROUNDING_PATH: GROUNDING_BLOB}.items():
        uri = "https://raw.githubusercontent.com/" + REPO + "/" + COMMIT + "/" + path
        req = urllib.request.Request(uri, headers={"User-Agent": "S3-Voice-Reviewed-Release"})
        with urllib.request.urlopen(req, timeout=25) as response:
            gate(response.status == 200)
            content = response.read(100001)
        gate(0 < len(content) <= 100000 and pub.git_blob(content) == expected)
        files[path] = content
    compile(files["tools/ai/webui_text.py"].decode("utf-8"), "webui_text.py", "exec")
    gate(b"/webui/grounding-frame.html" in files["webui/app.js"])
    gate(b"zc5hdDJbtQatKY/ewR6HF/yNP802ZzkGbyRuIAwtskk=" in files["tools/ai/webui_text.py"])
    gate(b'kind!=="s3-google-grounding"' in files[GROUNDING_PATH])
    for marker in (b'id="imageButton"', b'id="searchButton"',
                   b'id="messageInput"', b'id="voiceButton"',
                   b'/webui/audio-ui.mjs'):
        gate(marker in files["webui/index.html"])
    return files


def private_catalog():
    gate(MODELS.is_file() and not MODELS.is_symlink())
    st = MODELS.stat()
    gate(stat.S_IMODE(st.st_mode) == 0o600 and st.st_size <= 16384)
    return MODELS.read_bytes(), st.st_ino


def capability(entry):
    url = urllib.parse.urlsplit(str(entry.get("base_url", "")))
    model = entry.get("model", "")
    if url.scheme != "https" or url.port not in (None, 443):
        return None
    # The previously configured owner-controlled HTTPS gateway is not
    # assumed to provide any hosted tools. It is only a *canary candidate*;
    # capability flags are written strictly after real upstream search,
    # citation, and image input all pass.
    existing_proxy = (url.hostname == "ai.vpsnat.com" and
                      url.path.rstrip("/") == "/v1")
    if (url.hostname == "generativelanguage.googleapis.com" and
            url.path.rstrip("/") == "/v1beta/openai" and
            isinstance(model, str) and re.fullmatch(r"gemini-[A-Za-z0-9._-]+", model)):
        return "gemini_native"
    if ((url.hostname == "api.deepseek.com" and
         url.path.rstrip("/") in ("", "/v1")) or existing_proxy):
        if model in ("deepseek-flash", "deepseek-chat"):
            return "deepseek"
    if ((url.hostname == "api.openai.com" and
         url.path.rstrip("/") in ("", "/v1")) or existing_proxy):
        if (isinstance(model, str) and
            re.fullmatch(r"gpt-(4\.1|4o|5|6)(?:[.-][A-Za-z0-9.-]+)?", model)):
            return "openai_responses"
    return None


def parse_config(mod, raw):
    items = json.loads(raw)
    gate(isinstance(items, list))
    models = mod.validate_catalog(items)
    options = [(it["id"], capability(it)) for it in items if capability(it)]
    if not options:
        raise Blocked("NO_OFFICIAL_DIRECT_SEARCH_AND_VISION_MODEL")
    return items, models, options


def live_canary(mod, model):
    # ONE small request per direct provider: image + hosted web-search together.
    message = {"role": "user", "content":
               "Search the web for a recent science news report, cite the source, "
               "and describe the attached tiny image in a few words."}
    url, payload, protocol = mod.build_official_request(model, [message], PNG, True)
    if protocol == "gemini_native":
        payload["generationConfig"] = {"maxOutputTokens":500}
    else:
        payload["max_output_tokens" if protocol == "responses" else "max_tokens"] = 500
    req = urllib.request.Request(url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=mod.official_request_headers(model, protocol),
        method="POST")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), mod.NoRedirect())
    text_seen = citation_seen = tool_seen = suggestions_seen = False
    total = 0
    try:
        with opener.open(req, timeout=85) as resp:
            if resp.status != 200 or "text/event-stream" not in resp.headers.get("Content-Type", "").lower():
                return False
            for line in resp:
                total += len(line)
                if total > 500000:
                    return False
                if not line.startswith(b"data:"):
                    continue
                data = line[5:].strip()
                if data == b"[DONE]":
                    break
                event = json.loads(data)
                delta, citations = mod.parse_official_event(event, protocol)
                text_seen |= isinstance(delta, str) and bool(delta.strip())
                citation_seen |= bool(citations)
                if protocol == "responses":
                    tool_seen |= event.get("type") in ("response.web_search_call.searching",
                                                      "response.web_search_call.completed")
                elif protocol == "gemini_native":
                    choices = event.get("candidates") or []
                    metadata = choices[0].get("groundingMetadata") if choices else {}
                    tool_seen |= bool((metadata or {}).get("webSearchQueries"))
                    suggestions_seen |= bool(mod.google_search_suggestions(event))
                else:
                    choices = event.get("choices") or []
                    tool_seen |= bool(choices and choices[0].get("server_tool_event"))
        return text_seen and citation_seen and tool_seen and (
            protocol != "gemini_native" or suggestions_seen)
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return False


def atomic_code(path, data):
    gate(path.is_file() and not path.is_symlink())
    st = path.stat()
    fd, temp = tempfile.mkstemp(prefix=".s3-webchat-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chown(temp, st.st_uid, st.st_gid)
        os.chmod(temp, stat.S_IMODE(st.st_mode))
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def write_catalog(data, inode):
    # File bind mount: must preserve inode; rename would leave running Docker
    # mount on the old file even after a restart.
    gate(not MODELS.is_symlink() and MODELS.stat().st_ino == inode)
    fd = os.open(MODELS, os.O_WRONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "wb") as stream:
        stream.truncate(0)
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    gate(MODELS.stat().st_ino == inode and MODELS.read_bytes() == data)


def restart(pub):
    pub.run(["docker", "restart", "--time", "8", pub.AUTH], timeout=45)


def runtime(pub, original):
    identities = pub.runtime_identities()
    for name, value in original.items():
        if name == pub.AUTH:
            gate(identities[name][0] == value[0])
        else:
            gate(identities[name] == value)


def publish_ui(pub, name, data):
    if (pub.WEBUI / name).read_bytes() != data:
        pub.atomic_publish(name, data)


def publish_grounding_frame(pub, data):
    target = pub.WEBUI / "grounding-frame.html"
    gate(not target.exists() and not target.is_symlink())
    fd, filename = tempfile.mkstemp(prefix=".s3-grounding-", dir=str(pub.WEBUI))
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(filename, 0o644)
        os.replace(filename, target)
    finally:
        if os.path.exists(filename):
            os.unlink(filename)
    gate(target.is_file() and pub.git_blob(target.read_bytes()) == GROUNDING_BLOB)


def verify_grounding_frame(pub, expected):
    # HTTP verification runs via the existing owner's Auth container/network.
    # No extra published port, new container, or Cloudflare modification.
    code = b"""
import hashlib, http.client, json
c = http.client.HTTPConnection("s3-voice-webui-gateway", 8080, timeout=7)
try:
    c.request("GET", "/webui/grounding-frame.html")
    r = c.getresponse()
    raw = r.read(100001)
    print(json.dumps({"status":r.status,"sha256":hashlib.sha256(raw).hexdigest(),
                      "csp":r.getheader("Content-Security-Policy",""),
                      "xfo":r.getheader("X-Frame-Options","")}))
finally:
    c.close()
"""
    output = pub.run(["docker", "exec", "-i", pub.AUTH, "python3", "-B", "-"],
                     input_data=code, timeout=35)
    result = json.loads(output.decode("utf-8"))
    gate(result["status"] == 200 and result["sha256"] == hashlib.sha256(expected).hexdigest())
    gate(result["xfo"] == "SAMEORIGIN")
    gate("style-src 'unsafe-inline'" in result["csp"])
    gate("script-src 'sha256-zc5hdDJbtQatKY/ewR6HF/yNP802ZzkGbyRuIAwtskk='" in result["csp"])


def restore(pub, old, catalog, inode, guards, identities, original_version):
    frame = pub.WEBUI / "grounding-frame.html"
    if frame.is_file() and not frame.is_symlink():
        gate(pub.git_blob(frame.read_bytes()) == GROUNDING_BLOB)
        frame.unlink()
    atomic_code(SRC / "tools/ai/webui_text.py", old["tools/ai/webui_text.py"])
    for name in ("app.css", "app.js", "index.html"):
        publish_ui(pub, name, old["webui/" + name])
    write_catalog(catalog, inode)
    restart(pub)
    pub.verify({n: old["webui/" + n] for n in ("index.html", "app.css", "app.js")})
    runtime(pub, identities)
    gate(version(pub) == original_version and protected(pub) == guards)
    print("WEBCHAT_AUTO_ROLLBACK_PASS", flush=True)



def verify_owner_chat_sse(pub, selected):
    """One actual owner-authenticated model+vision+search SSE round trip.

    Runs INSIDE the existing private Auth container: no new port, sidecar,
    copied secrets, browser account, or Cloudflare route. It reads the already
    configured owner secret only from that container's process environment.
    Failures are redacted before returning to the VPS console.
    """
    gate(isinstance(selected, str) and 1 <= len(selected) <= 100 and
         re.fullmatch(r"[A-Za-z0-9_-]+", selected))
    code = r"""
import http.client, json, os, sys
MODEL = __MODEL__
PNG = __PNG__
origin = os.environ.get("S3_WEBUI_ORIGIN", "")
secret = os.environ.get("S3_WEBUI_OWNER_SECRET", "")
port = int(os.environ.get("S3_WEBUI_PORT", "19011"))
if not (origin.startswith("https://") and len(secret) >= 32):
    sys.exit(11)

con = http.client.HTTPConnection("127.0.0.1", port, timeout=135)
cookie = None
try:
    con.request("GET", "/webui/api/models")
    denied = con.getresponse()
    denied.read()
    if denied.status != 401:
        sys.exit(12)

    body = json.dumps({"secret":secret}).encode("utf-8")
    con.request("POST", "/webui/api/login", body=body,
                headers={"Origin":origin,"Content-Type":"application/json"})
    login = con.getresponse()
    cookie = login.getheader("Set-Cookie","").split(";",1)[0]
    login.read()
    if login.status != 200 or "=" not in cookie:
        sys.exit(13)

    con.request("GET", "/webui/api/models", headers={"Cookie":cookie})
    listing = con.getresponse()
    catalog = json.loads(listing.read(20000))
    if listing.status != 200 or not any(
            m.get("id") == MODEL and m.get("web_search") is True
            and m.get("vision") is True for m in catalog.get("models",[])):
        sys.exit(14)

    payload = json.dumps({
        "model": MODEL, "messages": [{"role":"user",
            "content":"Use your hosted web search to locate a recent scientific news "
                      "article, provide a real HTTPS source, and identify "
                      "the dominant color in the attached image."}],
        "search": True, "image_data": PNG
    }).encode("utf-8")
    con.request("POST", "/webui/api/chat", body=payload, headers={
        "Origin":origin,"Cookie":cookie,"Content-Type":"application/json",
        "Accept":"text/event-stream"})
    stream = con.getresponse()
    if stream.status != 200 or "text/event-stream" not in stream.getheader("Content-Type",""):
        sys.exit(15)
    text_ok = source_ok = done_ok = False
    deltas = []
    total = 0
    for line in stream:
        total += len(line)
        if total > 400000:
            break
        if not line.startswith(b"data:"):
            continue
        data = line[5:].strip()
        if data == b"[DONE]":
            done_ok = True
            break
        event = json.loads(data)
        if not isinstance(event,dict) or event.get("error"):
            sys.exit(16)
        if isinstance(event.get("delta"), str):
            text_ok |= bool(event["delta"].strip())
            deltas.append(event["delta"])

        sources = event.get("sources",[])
        source_ok |= any(isinstance(x,dict) and
                         isinstance(x.get("url"),str) and
                         x["url"].startswith("https://") for x in sources)
    image_text = "".join(deltas).lower()
    image_ok = any(color in image_text for color in ("blue", "蓝", "青色"))
    if not (text_ok and source_ok and done_ok and image_ok):
        sys.exit(17)
    print("WEBCHAT_OWNER_AUTH_SEARCH_IMAGE_SSE_PASS",flush=True)
finally:
    con.close()
    if cookie:
        try:
            bye = http.client.HTTPConnection("127.0.0.1", port, timeout=8)
            bye.request("POST", "/webui/api/logout", body=b"{}", headers={
                "Origin":origin,"Cookie":cookie,
                "Content-Type":"application/json"})
            bye.getresponse().read()
            bye.close()
        except Exception:
            pass
"""
    # The argument is always a strict model ID string, never a secret.
    code = code.replace("__MODEL__", json.dumps(selected)).replace(
        "__PNG__", json.dumps(PNG))
    try:
        proc = subprocess.run(
            ["docker", "exec", "-i", pub.AUTH, "python3", "-B", "-"],
            input=code.encode("utf-8"), capture_output=True, timeout=160,
            check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise Blocked("G3_OWNER_AUTH_CHAT_SSE_TIMEOUT_OR_UNAVAILABLE")
    if (proc.returncode != 0 or
            b"WEBCHAT_OWNER_AUTH_SEARCH_IMAGE_SSE_PASS" not in proc.stdout):
        raise Blocked("G3_OWNER_AUTH_CHAT_SSE_NOT_PASSED:CODE_" +
                      str(proc.returncode))
    print("WEBCHAT_OWNER_AUTH_SEARCH_IMAGE_SSE_PASS", flush=True)


def main():
    gate(os.geteuid() == 0)
    pub = load_existing_publisher()
    gate(pub.SOURCE_COMMIT == "8ac66608fcbe4c7f7e9241e1c940773d040e25d8")
    pub.assert_safe_files()
    # The secret models catalog must really be the existing read-only file bind.
    mounts = pub.inspect(pub.AUTH).get("Mounts", [])
    gate(any(m.get("Source") == str(MODELS) and
             m.get("Destination") == "/run/secrets/s3-webui-models.json" and
             not m.get("RW", True) for m in mounts))
    live = version(pub)
    frame = pub.WEBUI / "grounding-frame.html"
    if live == NEW:
        gate(frame.is_file() and not frame.is_symlink() and
             pub.git_blob(frame.read_bytes()) == GROUNDING_BLOB)
        pub.verify({f: (pub.WEBUI / f).read_bytes() for f in ("index.html","app.css","app.js")})
        verify_grounding_frame(pub, frame.read_bytes())
        existing = json.loads(MODELS.read_bytes())
        ready = [entry["id"] for entry in existing if
                 entry.get("web_search", "off") != "off" and entry.get("vision") is True]
        if not ready:
            raise Blocked("G3_NO_PREVIOUSLY_VERIFIED_MODEL_CAPABILITY")
        print("WEBCHAT_RELEASE_GATE=AUTHENTICATED_MODEL_E2E", flush=True)
        verify_owner_chat_sse(pub, ready[0])
        print("WEBCHAT_OFFICIAL_FEATURE_ALREADY_DEPLOYED_PASS", flush=True)
        print("WEBCHAT_G3_AUTOMATED_ACCEPTANCE_PASS", flush=True)
        return
    reviewed = approved_baseline(pub, live)
    gate(not frame.exists() and not frame.is_symlink())
    catalog, inode = private_catalog()
    identities = pub.runtime_identities()
    guards = protected(pub)
    old = {rel: (SRC / rel).read_bytes() for rel in OLD}
    old_ui = {f: old["webui/" + f] for f in ("index.html","app.css","app.js")}
    pub.verify(old_ui, wait_seconds=6)
    print("WEBCHAT_STABLE_BASELINE_PASS", flush=True)
    print("WEBCHAT_RELEASE_GATE=REVIEWED_ASSET_DOWNLOAD", flush=True)
    files = get_sources(pub)
    print("WEBCHAT_REVIEWED_ASSETS_VERIFIED_PASS", flush=True)
    if reviewed is False:
        print("WEBCHAT_RELEASE_GATE=LOCAL_BROKER_RECONCILIATION", flush=True)
        files["tools/ai/webui_text.py"] = reconcile_unknown_broker(
            pub, old["tools/ai/webui_text.py"], files["tools/ai/webui_text.py"])
    final_version = dict(NEW, **{
        "tools/ai/webui_text.py": pub.git_blob(files["tools/ai/webui_text.py"])})
    candidate = load_new(files["tools/ai/webui_text.py"])
    print("WEBCHAT_RELEASE_GATE=DIRECT_PROVIDER_CAPABILITY", flush=True)
    items, models, modes = parse_config(candidate, catalog)
    print("WEBCHAT_DIRECT_PROVIDER_CAPABILITY_PASS:" + str(len(modes)),
          flush=True)
    verified = []
    print("WEBCHAT_RELEASE_GATE=REAL_OFFICIAL_MODEL_CANARY", flush=True)
    for name, mode in modes:
        model = dict(models[name], web_search=mode, vision=True)
        if live_canary(candidate, model):
            verified.append((name, mode))
            print("WEBCHAT_REAL_SEARCH_AND_VISION_CANARY_PASS:" + name, flush=True)
        else:
            print("WEBCHAT_REAL_PROVIDER_CANARY_NOT_PASSED:" + name, flush=True)
    if not verified:
        raise Blocked("NO_REAL_PROVIDER_PASSED_SEARCH_AND_IMAGE")
    allowed = dict(verified)
    for item in items:
        if item["id"] in allowed:
            item["web_search"] = allowed[item["id"]]
            item["vision"] = True
    upgraded = (json.dumps(items, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    gate(len(upgraded) <= 16384)
    candidate.validate_catalog(json.loads(upgraded))
    print("WEBCHAT_OFFICIAL_UPSTREAM_VERIFIED_PASS", flush=True)
    new_ui = {f: files["webui/" + f] for f in old_ui}
    # Existing publisher manages 0600 backups, HTTP hash verification and
    # atomic web assets. Additional private files join the SAME backup.
    backup = pub.safe_backup(old_ui, new_ui)
    for name, data in (("webui_text.py", old["tools/ai/webui_text.py"]),
                       ("models.json", catalog)):
        path = backup / name
        with path.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        path.chmod(0o600)
    print("WEBCHAT_BACKUP_PASS", flush=True)
    changed = False
    try:
        gate(version(pub) == live and MODELS.read_bytes() == catalog)
        gate(pub.runtime_identities() == identities and protected(pub) == guards)
        changed = True
        atomic_code(SRC / "tools/ai/webui_text.py", files["tools/ai/webui_text.py"])
        publish_grounding_frame(pub, files[GROUNDING_PATH])
        write_catalog(upgraded, inode)
        # Reload the compatible backend FIRST; while loading, the public
        # static UI still has the old working controls. Switch HTML last.
        restart(pub)
        for name in ("app.css", "app.js", "index.html"):
            publish_ui(pub, name, new_ui[name])
        pub.verify(new_ui, wait_seconds=24)
        verify_grounding_frame(pub, files[GROUNDING_PATH])
        runtime(pub, identities)
        gate(version(pub) == final_version and protected(pub) == guards)
        gate(pub.git_blob(frame.read_bytes()) == GROUNDING_BLOB)
        gate(MODELS.read_bytes() == upgraded)
        print("WEBCHAT_RELEASE_GATE=AUTHENTICATED_MODEL_E2E", flush=True)
        verify_owner_chat_sse(pub, verified[0][0])
        print("WEBCHAT_OFFICIAL_FEATURE_HTTP_PASS", flush=True)
        print("WEBCHAT_AUTH_ONLY_RESTART_A03_A04_GATEWAY_VOICE_UNCHANGED_PASS", flush=True)
        print("WEBCHAT_BACKUP_PATH=" + str(backup), flush=True)
        print("WEBCHAT_OFFICIAL_RELEASE_SUCCESS", flush=True)
        print("WEBCHAT_G3_AUTOMATED_ACCEPTANCE_PASS", flush=True)
    except Exception:
        if changed:
            try:
                restore(pub, old, catalog, inode, guards, identities, live)
            except Exception as error:
                print("WEBCHAT_ROLLBACK_REQUIRES_REVIEW:" + type(error).__name__, flush=True)
        raise


def load_new(data):
    with tempfile.NamedTemporaryFile(suffix=".py", delete=False) as tmp:
        tmp.write(data)
        path = tmp.name
    try:
        return load(path, "reviewed_webui_text")
    finally:
        os.unlink(path)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("WEBCHAT_RELEASE_BLOCKED:" + type(error).__name__ + ":" +
              (str(error) if isinstance(error, Blocked) else "SAFE_STOP"), flush=True)
        sys.exit(1)
