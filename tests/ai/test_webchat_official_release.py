"""Mock-only production release tests. No real Docker, GitHub, credentials, or API spend."""
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "webchat_release", ROOT / "tools/ai/webchat_official_release.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)
REAL_LIVE_CANARY = release.live_canary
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
        patches = [
            mock.patch.object(release, "load_existing_publisher", return_value=self.pub),
            mock.patch.object(release, "load_new", return_value=new_model),
            mock.patch.object(release, "get_sources", return_value=self.new),
            mock.patch.object(release, "live_canary", return_value=True),
            mock.patch.object(release.os, "geteuid", return_value=0),
        ]
        for patch in patches: patch.start()
        self.addCleanup(lambda: [p.stop() for p in reversed(patches)])

    def test_gemini_provider_gate_requires_google_direct_and_supported_model(self):
        model = {"base_url": "https://generativelanguage.googleapis.com/v1beta",
                 "model": "gemini-3.8-flash"}
        self.assertEqual(release.capability(model), "gemini_interactions")
        self.assertIsNone(release.capability(dict(model, base_url="https://proxy.example/v1")))
        self.assertIsNone(release.capability(dict(model, model="other-model")))

    def test_gemini_real_provider_canary_contract_mock_only(self):
        model = new_model.validate_catalog([{
            "id": "G", "label": "Gemini", "model": "gemini-3.8-flash",
            "base_url": "https://generativelanguage.googleapis.com/v1beta",
            "api_key": "ci-only-gemini-api-key",
            "web_search": "gemini_interactions", "vision": True}])["G"]
        official = {"status": "completed", "steps": [
            {"type": "google_search_call", "arguments": {"queries": ["news"]}},
            {"type": "model_output", "content": [
                {"type": "text", "text": "新闻与图片",
                 "annotations": [{"type": "url_citation",
                                   "url": "https://news.example/1",
                                   "title": "新闻"}]}]}]}
        class FakeResponse:
            status = 200
            headers = {"Content-Type": "application/json"}
            def __init__(self, data): self.data = data
            def __enter__(self): return self
            def __exit__(self, *_): return False
            def read(self, *_): return self.data
        upstream = mock.MagicMock()
        with mock.patch.object(release.urllib.request, "build_opener", return_value=upstream):
            upstream.open.return_value = FakeResponse(json.dumps(official).encode())
            self.assertTrue(REAL_LIVE_CANARY(new_model, model))
            request = upstream.open.call_args.args[0]
            self.assertIn("x-goog-api-key", {k.lower() for k in request.headers})
            self.assertNotIn("Authorization", request.headers)
            sent = json.loads(request.data)
            self.assertEqual([{"type": "google_search"}], sent["tools"])
            self.assertEqual(500, sent["generation_config"]["max_output_tokens"])
            self.assertEqual("image/png", sent["input"][-1]["content"][1]["mime_type"])
            official["steps"][1]["content"][0]["annotations"] = []
            upstream.open.return_value = FakeResponse(json.dumps(official).encode())
            self.assertFalse(REAL_LIVE_CANARY(new_model, model))

    def test_immutable_original_publisher_contract_is_pinned(self):
        self.assertEqual(
            "31a577588897629f71b07b58301fb67354f69db0",
            release.OLD_PUBLISH_BLOB)
        self.assertEqual(
            "e11fa5c7dfa476ecb4497ed6372da1f3231744aa",
            release.OLD_PUBLISH_COMMIT)

    def test_success_one_restart_and_ui_backend_catalog(self):
        release.main()
        self.assertEqual(self.pub.restarts, 1)
        self.assertEqual(release.version(self.pub), release.NEW)
        updated = json.loads(self.private.read_bytes())
        self.assertTrue(updated[0]["vision"])
        self.assertEqual(updated[0]["web_search"], "deepseek")
        backup = self.base / "private" / "backups" / "ui-v3"
        self.assertEqual((backup / "models.json").read_bytes(), self.catalog)
        self.assertEqual((backup / "webui_text.py").read_bytes(),
                         self.old["tools/ai/webui_text.py"])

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
        self.assertEqual(self.private.read_bytes(), self.catalog)
        self.assertEqual(self.pub.runtime_identities()["s3-voice-ai-server"],
                         ("voice-id", "old"))

    def test_idempotent_on_reviewed_new_sources(self):
        for path, data in self.new.items():
            (self.base / "src" / path).write_bytes(data)
        release.main()
        self.assertEqual(self.pub.restarts, 0)


if __name__ == "__main__":
    unittest.main()
