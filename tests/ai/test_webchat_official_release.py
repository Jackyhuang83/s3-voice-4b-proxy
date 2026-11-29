"""Mock-only production release tests. No real Docker, GitHub, credentials, or API spend."""
import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "webchat_release", ROOT / "tools/ai/webchat_official_release.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)
REAL_FRAME_VERIFY = release.verify_grounding_frame
REAL_OWNER_CHAT_SSE = release.verify_owner_chat_sse
spec = importlib.util.spec_from_file_location(
    "webchat_text", ROOT / "tools/ai/webui_text.py")
new_model = importlib.util.module_from_spec(spec)
spec.loader.exec_module(new_model)
BASELINE = "e11fa5c7dfa476ecb4497ed6372da1f3231744aa"
FAKE_KEY = "ci-fake-deepseek-key-not-a-secret"


def blob(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


class StubPub:
    SOURCE_COMMIT = "8ac66608fcbe4c7f7e9241e1c940773d040e25d8"
    AUTH = "s3-voice-webui-auth"
    CODE_GUARDS = ("tools/ai/webui_text.py", "webui/audio-ui.mjs")
    def __init__(self, root, fail_after=False):
        self.WEBUI = root / "src" / "webui"
        self.root = root
        self.fail_after = fail_after
        self.restarts = 0
        self.auth_starts = "old"
        self.base = root
    def assert_safe_files(self): pass
    def inspect(self, name):
        assert name == self.AUTH
        return {"Mounts": [{"Source": str(self.root / "private" / "models.json"),
                            "Destination": "/run/secrets/s3-webui-models.json",
                            "RW": False}]}
    def git_blob(self, data): return blob(data)
    def runtime_identities(self):
        return {
            self.AUTH: ("auth-container-id", self.auth_starts),
            "s3-voice-webui-gateway": ("gateway-id", "old"),
            "s3-voice-ai-server": ("voice-id", "old"),
            "s3-voice-ai-gateway": ("device-id", "old")
        }
    def protected_hashes(self):
        return {"webui/audio-ui.mjs": "unchanged"}
    def verify(self, files, wait_seconds=12):
        for name, content in files.items():
            assert (self.WEBUI / name).read_bytes() == content
        if self.fail_after and files["index.html"] == (ROOT / "webui/index.html").read_bytes():
            raise RuntimeError("SIMULATED_GATEWAY_HTTP_FAILURE")
    def atomic_publish(self, name, data):
        (self.WEBUI / name).write_bytes(data)
    def safe_backup(self, before, after):
        path = self.root / "private" / "backups" / "ui-v3"
        path.mkdir(parents=True)
        for key, val in before.items():
            (path / key).write_bytes(val)
        return path
    def run(self, args, timeout):
        assert args[:2] == ["docker", "restart"]
        assert args[-1] == self.AUTH
        self.restarts += 1
        self.auth_starts = "restart-" + str(self.restarts)


class MockRelease(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        (self.base / "src" / "webui").mkdir(parents=True)
        (self.base / "src" / "tools" / "ai").mkdir(parents=True)
        (self.base / "private").mkdir()
        self.old = {}
        self.new = {}
        for path, expected in release.OLD.items():
            data = subprocess.check_output(
                ["git", "show", BASELINE + ":" + path], cwd=ROOT)
            self.assertEqual(blob(data), expected)
            self.old[path] = data
            target = self.base / "src" / path
            target.write_bytes(data)
            self.new[path] = (ROOT / path).read_bytes()
            self.assertEqual(blob(self.new[path]), release.NEW[path])
        self.new[release.GROUNDING_PATH] = (ROOT / release.GROUNDING_PATH).read_bytes()
        self.assertEqual(blob(self.new[release.GROUNDING_PATH]), release.GROUNDING_BLOB)
        (self.base / "src" / "tools" / "ai" / "webui_v3_publish.py").write_text("# existing")
        self.catalog = json.dumps([{
            "id": "DeepSeek", "label": "DeepSeek",
            "model": "deepseek-flash", "base_url": "https://api.deepseek.com/v1",
            "api_key": FAKE_KEY
        }]).encode()
        self.private = self.base / "private" / "models.json"
        self.private.write_bytes(self.catalog)
        self.private.chmod(0o600)
        self.pub = StubPub(self.base)
        self.stack = mock.patch.multiple(
            release, SRC=self.base / "src",
            PRIVATE=self.base / "private", MODELS=self.private)
        self.stack.start()
        self.addCleanup(self.stack.stop)
        self.unpatched_live_canary = release.live_canary
        patches = [
            mock.patch.object(release, "load_existing_publisher", return_value=self.pub),
            mock.patch.object(release, "load_new", return_value=new_model),
            mock.patch.object(release, "get_sources", return_value=self.new),
            mock.patch.object(release, "verified_legacy_broker",
                              return_value=self.old["tools/ai/webui_text.py"]),
            mock.patch.object(release, "verified_merge_base",
                              side_effect=lambda pub, commit, expected:
                                  subprocess.check_output(
                                      ["git", "show", commit + ":tools/ai/webui_text.py"],
                                      cwd=ROOT)),
            mock.patch.object(release, "live_canary", return_value=True),
            mock.patch.object(release, "verify_owner_chat_sse", return_value=None),
            mock.patch.object(release, "verify_grounding_frame", return_value=None),
            mock.patch.object(release.os, "geteuid", return_value=0),
        ]
        for patch in patches: patch.start()
        self.addCleanup(lambda: [p.stop() for p in reversed(patches)])

    def test_dedicated_grounding_http_csp_verified(self):
        frame = self.new[release.GROUNDING_PATH]
        def headers(csp, xfo="SAMEORIGIN"):
            return json.dumps({
                "status": 200,
                "sha256": hashlib.sha256(frame).hexdigest(),
                "csp": csp,
                "xfo": xfo,
            }).encode()
        good = ("default-src 'none'; script-src "
                "'sha256-zc5hdDJbtQatKY/ewR6HF/yNP802ZzkGbyRuIAwtskk='; "
                "style-src 'unsafe-inline'; frame-ancestors 'self'")
        with mock.patch.object(self.pub, "run", return_value=headers(good)) as run:
            REAL_FRAME_VERIFY(self.pub, frame)
            self.assertEqual(run.call_args.args[0][:3], ["docker", "exec", "-i"])
        with mock.patch.object(self.pub, "run", return_value=headers(good, "DENY")):
            with self.assertRaises(release.Blocked):
                REAL_FRAME_VERIFY(self.pub, frame)
        with mock.patch.object(self.pub, "run", return_value=headers(
                "script-src 'unsafe-inline'; style-src 'unsafe-inline'")):
            with self.assertRaises(release.Blocked):
                REAL_FRAME_VERIFY(self.pub, frame)

    def test_immutable_original_publisher_contract_is_pinned(self):
        self.assertEqual(
            "31a577588897629f71b07b58301fb67354f69db0",
            release.OLD_PUBLISH_BLOB)
        self.assertEqual(
            "e11fa5c7dfa476ecb4497ed6372da1f3231744aa",
            release.OLD_PUBLISH_COMMIT)

    def test_gemini_official_native_capability_only(self):
        direct={"model":"gemini-3.8-flash",
                "base_url":"https://generativelanguage.googleapis.com/v1beta/openai"}
        self.assertEqual(release.capability(direct),"gemini_native")
        self.assertIsNone(release.capability(
            dict(direct,base_url="https://ai.vpsnat.com/v1")))
        self.assertIsNone(release.capability(dict(direct,model="fake-model")))

    def test_gemini_live_canary_requires_sources_tool_and_suggestions(self):
        event={"candidates":[{
            "content":{"parts":[{"text":"今天新闻"}]},
            "groundingMetadata":{
                "webSearchQueries":["today science news"],
                "groundingChunks":[{"web":{"uri":"https://news.example/one","title":"news"}}],
                "searchEntryPoint":{"renderedContent":"<div>Google Search</div>"}
            },
            "finishReason":"STOP"
        }]}
        class Upstream:
            status=200
            headers={"Content-Type":"text/event-stream; charset=utf-8"}
            def __init__(self,body):
                self.body=body
            def __enter__(self): return self
            def __exit__(self,*_): return False
            def __iter__(self):
                yield ("data: "+json.dumps(self.body)+"\n\n").encode()
        class Opener:
            def __init__(self,body): self.body=body
            def open(self,req,timeout):
                self.last_request=req
                assert req.get_header("X-goog-api-key") == FAKE_KEY
                assert "Authorization" not in req.headers
                return Upstream(self.body)
        model={"model":"gemini-3.8-flash",
               "base_url":"https://generativelanguage.googleapis.com/v1beta/openai",
               "api_key":FAKE_KEY,"web_search":"gemini_native","vision":True}
        with mock.patch.object(release.urllib.request, "build_opener",return_value=Opener(event)):
            self.assertTrue(self.unpatched_live_canary(new_model,model))
        event["candidates"][0]["groundingMetadata"]["searchEntryPoint"].pop("renderedContent")
        with mock.patch.object(release.urllib.request,"build_opener",return_value=Opener(event)):
            self.assertFalse(self.unpatched_live_canary(new_model,model))

    def test_existing_owner_gateway_candidate_requires_real_tools(self):
        proxy_gpt = {"model": "gpt-6",
                     "base_url": "https://ai.vpsnat.com/v1"}
        proxy_deepseek = {"model": "deepseek-flash",
                          "base_url": "https://ai.vpsnat.com/v1"}
        self.assertEqual(release.capability(proxy_gpt), "openai_responses")
        self.assertEqual(release.capability(proxy_deepseek), "deepseek")
        self.assertIsNone(release.capability(
            dict(proxy_gpt, base_url="https://fake.ai.vpsnat.com/v1")))
        self.assertIsNone(release.capability(
            dict(proxy_gpt, base_url="https://ai.vpsnat.com/other")))
        self.assertIsNone(release.capability(
            dict(proxy_gpt, model="gemini-3.8-flash")))
        data = [{
            "id": "GPT", "label": "GPT", "model": "gpt-6",
            "base_url": "https://ai.vpsnat.com/v1", "api_key": FAKE_KEY
        }]
        original = json.dumps(data).encode()
        self.private.write_bytes(original)
        with mock.patch.object(release, "live_canary", return_value=False):
            with self.assertRaisesRegex(release.Blocked,
                                        "NO_REAL_PROVIDER_PASSED"):
                release.main()
        self.assertEqual(self.pub.restarts, 0)
        self.assertEqual(self.private.read_bytes(), original)
        self.assertFalse((self.base / "private/backups").exists())
        # A *real* tool+source+vision canary is the only path to upgrade.
        release.main()
        promoted = json.loads(self.private.read_bytes())
        self.assertEqual(promoted[0]["web_search"], "openai_responses")
        self.assertTrue(promoted[0]["vision"])
        self.assertEqual(self.pub.restarts, 1)

    def test_real_64px_image_canary_bytes(self):
        img = base64.b64decode(release.PNG.split(",", 1)[1], validate=True)
        self.assertEqual(img[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(img[16:24],
                         b"\x00\x00\x00@\x00\x00\x00@")
        self.assertLess(len(img), 1024)

    def test_one_shot_owner_sse_probe_never_exposes_secret(self):
        fake = SimpleNamespace(returncode=0,
            stdout=b"WEBCHAT_OWNER_AUTH_SEARCH_IMAGE_SSE_PASS\n",
            stderr=b"")
        with mock.patch.object(release.subprocess, "run", return_value=fake) as run:
            REAL_OWNER_CHAT_SSE(self.pub, "DeepSeek")
            self.assertEqual(run.call_count, 1)
            args = run.call_args
            self.assertEqual(args.args[0][:4],
                             ["docker", "exec", "-i", self.pub.AUTH])
            script = args.kwargs["input"]
            compile(script.decode("utf-8"), "real_owner_smoke", "exec")
            self.assertIn(b"S3_WEBUI_OWNER_SECRET", script)
            self.assertIn(b"DeepSeek", script)
            self.assertNotIn(FAKE_KEY.encode(), script)
            self.assertEqual(args.kwargs["timeout"], 160)
        for ret in (1, 12):
            with mock.patch.object(release.subprocess, "run",
                                   return_value=SimpleNamespace(
                                       returncode=ret, stdout=b"", stderr=b"secret")):
                with self.assertRaisesRegex(release.Blocked,
                                            "G3_OWNER_AUTH_CHAT_SSE_NOT_PASSED"):
                    REAL_OWNER_CHAT_SSE(self.pub, "DeepSeek")

    def test_owner_sse_failure_rolls_back_original_webui(self):
        original = {p: (self.base / "src" / p).read_bytes()
                    for p in release.OLD}
        with mock.patch.object(release, "verify_owner_chat_sse",
                               side_effect=release.Blocked(
                                   "G3_OWNER_AUTH_CHAT_SSE_NOT_PASSED")):
            with self.assertRaisesRegex(release.Blocked,
                                        "G3_OWNER_AUTH_CHAT_SSE_NOT_PASSED"):
                release.main()
        for p, data in original.items():
            self.assertEqual((self.base / "src" / p).read_bytes(), data)
        self.assertEqual(self.pub.restarts, 2)
        self.assertFalse((self.pub.WEBUI / "grounding-frame.html").exists())
        self.assertEqual(self.private.read_bytes(), self.catalog)

    def test_success_one_restart_and_ui_backend_catalog(self):
        release.main()
        self.assertEqual(self.pub.restarts, 1)
        self.assertEqual(release.version(self.pub), release.NEW)
        self.assertEqual((self.pub.WEBUI / "grounding-frame.html").read_bytes(),
                         self.new[release.GROUNDING_PATH])
        updated = json.loads(self.private.read_bytes())
        self.assertTrue(updated[0]["vision"])
        self.assertEqual(updated[0]["web_search"], "deepseek")
        backup = self.base / "private" / "backups" / "ui-v3"
        self.assertEqual((backup / "models.json").read_bytes(), self.catalog)
        self.assertEqual((backup / "webui_text.py").read_bytes(),
                         self.old["tools/ai/webui_text.py"])

    def test_reviewed_prior_pr53_broker_is_upgraded_without_reverting_frontend(self):
        path = "tools/ai/webui_text.py"
        previous = subprocess.check_output(
            ["git", "show", "e4405fb6dbfd2541f833c8bb4376897d62dff736:" + path],
            cwd=ROOT)
        self.assertEqual(blob(previous), "96d30118bdf646eae83ef8f3453d6fa441cbc467")
        (self.base / "src" / path).write_bytes(previous)
        release.main()
        self.assertEqual(self.pub.restarts, 1)
        self.assertEqual(release.version(self.pub), release.NEW)
        self.assertEqual((self.base / "private/backups/ui-v3/webui_text.py").read_bytes(),
                         previous)

    def test_reviewed_prior_broker_rollback_restores_exact_vps_version(self):
        path = "tools/ai/webui_text.py"
        previous = subprocess.check_output(
            ["git", "show", "e4405fb6dbfd2541f833c8bb4376897d62dff736:" + path],
            cwd=ROOT)
        (self.base / "src" / path).write_bytes(previous)
        self.pub.fail_after = True
        with self.assertRaisesRegex(RuntimeError, "SIMULATED_GATEWAY"):
            release.main()
        self.assertEqual((self.base / "src" / path).read_bytes(), previous)
        self.assertEqual(self.pub.restarts, 2)
        self.assertFalse((self.pub.WEBUI / "grounding-frame.html").exists())
        self.assertEqual(self.private.read_bytes(), self.catalog)

    def test_only_ast_identical_local_comment_is_accepted(self):
        path = "tools/ai/webui_text.py"
        previous = self.old[path] + b"\n# nonfunctional server-local note\n"
        (self.base / "src" / path).write_bytes(previous)
        release.main()
        self.assertEqual(self.pub.restarts, 1)
        self.assertEqual((self.base / "private/backups/ui-v3/webui_text.py").read_bytes(),
                         previous)

    def test_three_way_preserves_local_helper_and_official_code(self):
        path = "tools/ai/webui_text.py"
        previous = (self.old[path] +
                    b"\n\ndef _local_debug_hint():\n    return \'kept-via-git\'\n")
        (self.base / "src" / path).write_bytes(previous)
        release.main()
        merged = (self.base / "src" / path).read_bytes()
        self.assertNotEqual(merged, (ROOT / path).read_bytes())
        self.assertIn(b"def _local_debug_hint():", merged)
        self.assertIn(b"def build_official_request(", merged)
        self.assertEqual(self.pub.restarts, 1)
        self.assertEqual((self.base / "private/backups/ui-v3/webui_text.py").read_bytes(),
                         previous)

    def test_three_way_failure_restores_unknown_original_bytes(self):
        path = "tools/ai/webui_text.py"
        previous = self.old[path] + b"\n\ndef _local_debug_hint():\n    return 101\n"
        (self.base / "src" / path).write_bytes(previous)
        self.pub.fail_after = True
        with self.assertRaisesRegex(RuntimeError, "SIMULATED_GATEWAY"):
            release.main()
        self.assertEqual((self.base / "src" / path).read_bytes(), previous)
        self.assertEqual(self.pub.restarts, 2)
        self.assertFalse((self.pub.WEBUI / "grounding-frame.html").exists())
        self.assertEqual(self.private.read_bytes(), self.catalog)

    def test_three_way_rejects_modified_auth_handler_without_restart(self):
        path = "tools/ai/webui_text.py"
        previous = self.old[path].replace(
            b"def forward_text(handler):",
            b"def forward_text(handler):\n    print(\'modified auth flow\')", 1)
        self.assertNotEqual(previous, self.old[path])
        (self.base / "src" / path).write_bytes(previous)
        with self.assertRaisesRegex(release.Blocked, "LOCAL_BROKER_THREE_WAY_MERGE_UNSAFE"):
            release.main()
        self.assertEqual((self.base / "src" / path).read_bytes(), previous)
        self.assertEqual(self.pub.restarts, 0)
        self.assertFalse((self.base / "private/backups").exists())

    def test_unreviewed_semantic_broker_change_blocks_without_backup_or_restart(self):
        path = "tools/ai/webui_text.py"
        modified = self.old[path] + b"\nunsafe_new_broker_logic = True\n"
        (self.base / "src" / path).write_bytes(modified)
        with self.assertRaisesRegex(release.Blocked,
                                    "LOCAL_BROKER_THREE_WAY_MERGE_UNSAFE:" + blob(modified)):
            release.main()
        self.assertEqual((self.base / "src" / path).read_bytes(), modified)
        self.assertEqual(self.pub.restarts, 0)
        self.assertEqual(self.private.read_bytes(), self.catalog)
        self.assertFalse((self.base / "private/backups").exists())

    def test_no_real_provider_pass_means_no_changes(self):
        with mock.patch.object(release, "live_canary", return_value=False):
            with self.assertRaisesRegex(release.Blocked, "NO_REAL_PROVIDER"):
                release.main()
        self.assertEqual(self.pub.restarts, 0)
        self.assertEqual(release.version(self.pub), release.OLD)
        self.assertEqual(self.private.read_bytes(), self.catalog)
        self.assertFalse((self.base / "private" / "backups").exists())

    def test_unknown_gateway_blocks_before_backup(self):
        data = json.loads(self.catalog)
        data[0]["base_url"] = "https://untrusted-proxy.example/v1"
        self.private.write_text(json.dumps(data))
        with self.assertRaisesRegex(release.Blocked, "NO_OFFICIAL_DIRECT"):
            release.main()
        self.assertEqual(self.pub.restarts, 0)
        self.assertFalse((self.base / "private" / "backups").exists())

    def test_unexpected_old_source_aborts_no_overwrite(self):
        (self.base / "src" / "webui" / "app.js").write_bytes(b"unexpected")
        with self.assertRaises(release.Blocked):
            release.main()
        self.assertEqual(self.pub.restarts, 0)
        self.assertEqual(self.private.read_bytes(), self.catalog)

    def test_failed_new_gateway_http_restores_old_bytes(self):
        self.pub.fail_after = True
        with self.assertRaisesRegex(RuntimeError, "SIMULATED_GATEWAY"):
            release.main()
        self.assertEqual(self.pub.restarts, 2)
        self.assertEqual(release.version(self.pub), release.OLD)
        self.assertFalse((self.pub.WEBUI / "grounding-frame.html").exists())
        self.assertEqual(self.private.read_bytes(), self.catalog)
        self.assertEqual(self.pub.runtime_identities()["s3-voice-ai-server"],
                         ("voice-id", "old"))

    def test_idempotent_on_reviewed_new_sources(self):
        for path, data in self.new.items():
            (self.base / "src" / path).write_bytes(data)
        existing = json.loads(self.catalog)
        existing[0]["web_search"] = "deepseek"
        existing[0]["vision"] = True
        self.private.write_text(json.dumps(existing))
        release.main()
        self.assertEqual(self.pub.restarts, 0)


if __name__ == "__main__":
    unittest.main()
