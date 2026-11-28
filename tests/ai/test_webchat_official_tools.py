"""Official provider web-search / vision interface contracts. No paid API traffic."""
import base64
import importlib.util
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("webui_text", ROOT / "tools/ai/webui_text.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

PNG = b"\x89PNG\r\n\x1a\n" + b"testpngbytes"
IMG = "data:image/png;base64," + base64.b64encode(PNG).decode()
GPT_KEY = "fake-gpt-credential-ci-only"
DS_KEY = "fake-deepseek-credential-ci-only"


def config():
    return mod.validate_catalog([
        {"id": "Legacy", "label": "Legacy", "model": "gpt-old",
         "base_url": "https://provider.example/v1", "api_key": GPT_KEY},
        {"id": "DeepSeek", "label": "DeepSeek", "model": "deepseek-flash",
         "base_url": "https://api.deepseek.com/v1", "api_key": DS_KEY,
         "web_search": "deepseek", "vision": True},
        {"id": "GPT", "label": "GPT", "model": "gpt-6.2-astra",
         "base_url": "https://api.openai.com/v1", "api_key": GPT_KEY,
         "web_search": "openai_responses", "vision": True},
    ])


class OfficialTools(unittest.TestCase):
    def message(self, model="Legacy", image=None, search=False):
        req = {"model": model, "messages": [
            {"role": "user", "content": "这张图是什么，今日新闻是什么？"}],
            "search": search}
        if image is not None:
            req["image_data"] = image
        return req

    def test_legacy_config_is_no_tools_default(self):
        models = config()
        model, messages, image, search = mod.check_messages(
            self.message(), models)
        self.assertFalse(search)
        self.assertIsNone(image)
        url, body, protocol = mod.build_official_request(model, messages)
        self.assertEqual("https://provider.example/v1/chat/completions", url)
        self.assertEqual("chat", protocol)
        self.assertNotIn("tools", body)
        self.assertIsInstance(body["messages"][-1]["content"], str)

    def test_capability_public_flags_do_not_disclose_secrets(self):
        for model in config().values():
            self.assertIn("web_search", model)
            self.assertIn("vision", model)
        self.assertFalse(config()["Legacy"]["vision"])

    def test_deepseek_server_side_search_and_vision(self):
        model, messages, img, search = mod.check_messages(
            self.message("DeepSeek", IMG, True), config())
        url, payload, proto = mod.build_official_request(
            model, messages, img, search)
        self.assertEqual("chat", proto)
        self.assertTrue(url.endswith("/v1/chat/completions"))
        self.assertEqual(["deepseek_web_search", "deepseek_read_url"],
                         [t["type"] for t in payload["tools"]])
        self.assertEqual("disabled", payload["thinking"]["type"])
        self.assertEqual(IMG, payload["messages"][-1]["content"][1]["image_url"]["url"])
        self.assertEqual("text", payload["messages"][-1]["content"][0]["type"])

    def test_openai_responses_search_and_vision(self):
        model, messages, img, search = mod.check_messages(
            self.message("GPT", IMG, True), config())
        url, payload, proto = mod.build_official_request(
            model, messages, img, search)
        self.assertEqual("https://api.openai.com/v1/responses", url)
        self.assertEqual("responses", proto)
        self.assertEqual([{"type": "web_search"}], payload["tools"])
        self.assertEqual("input_image", payload["input"][-1]["content"][1]["type"])
        self.assertEqual(IMG, payload["input"][-1]["content"][1]["image_url"])

    def test_vision_without_search_keeps_existing_chat_completion(self):
        model, messages, img, search = mod.check_messages(
            self.message("GPT", IMG), config())
        url, payload, proto = mod.build_official_request(model, messages, img, search)
        self.assertEqual("chat", proto)
        self.assertTrue(url.endswith("/chat/completions"))
        self.assertNotIn("tools", payload)
        self.assertEqual(IMG, payload["messages"][-1]["content"][1]["image_url"]["url"])

    def test_gemini_native_grounding_and_multiturn_inline_vision(self):
        models=mod.validate_catalog([{
            "id":"Gemini","label":"Gemini official","model":"gemini-3.8-flash",
            "base_url":"https://generativelanguage.googleapis.com/v1beta/openai",
            "api_key":"ci-only-google-key-abcdefgh",
            "web_search":"gemini_native","vision":True
        }])
        request={"model":"Gemini","search":True,"image_data":IMG,
                 "messages":[{"role":"user","content":"你好"},
                             {"role":"assistant","content":"您好"},
                             {"role":"user","content":"最新新闻？"}]}
        model,messages,image,search=mod.check_messages(request,models)
        endpoint,payload,protocol=mod.build_official_request(
            model,messages,image,search)
        self.assertEqual("gemini_native",protocol)
        self.assertEqual(
            "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:streamGenerateContent?alt=sse",
            endpoint)
        self.assertEqual([{"google_search":{}}],payload["tools"])
        self.assertEqual(["user","model","user"],
                         [item["role"] for item in payload["contents"]])
        imagepart=payload["contents"][-1]["parts"][1]["inline_data"]
        self.assertEqual("image/png",imagepart["mime_type"])
        self.assertEqual(IMG.partition(",")[2],imagepart["data"])
        headers=mod.official_request_headers(model,protocol)
        self.assertEqual(model["api_key"],headers["x-goog-api-key"])
        self.assertNotIn("Authorization",headers)
        event={"candidates":[{
            "content":{"parts":[{"text":"今天新闻"}]},
            "groundingMetadata":{
                "webSearchQueries":["today news"],
                "groundingChunks":[{"web":{"uri":"https://news.example/latest","title":"新闻来源"}}],
                "searchEntryPoint":{"renderedContent":"<div>Google Search Suggestion</div>"}
            },
            "finishReason":"STOP"
        }]}
        delta,sources=mod.parse_official_event(event,protocol)
        self.assertEqual("今天新闻",delta)
        self.assertEqual("https://news.example/latest",sources[0]["url"])
        self.assertEqual("<div>Google Search Suggestion</div>",
                         mod.google_search_suggestions(event))

    def test_gemini_requires_native_official_domain_no_proxy_upgrade(self):
        entry={"id":"Gemini","label":"Gemini","model":"gemini-3.8-flash",
               "api_key":"ci-only-google-key-abcdefgh",
               "web_search":"gemini_native","vision":True}
        for base in ("https://proxy.example/v1",
                     "https://generativelanguage.googleapis.com/v1",
                     "https://evil.example/v1beta/openai"):
            with self.subTest(base=base):
                with self.assertRaises(ValueError):
                    mod.validate_catalog([dict(entry,base_url=base)])
        with self.assertRaises(ValueError):
            mod.validate_catalog([dict(entry,base_url="https://generativelanguage.googleapis.com/v1beta/openai",
                                       model="other-provider")])
        with self.assertRaises(ValueError):
            mod.build_official_request(
                dict(entry,base_url="https://proxy.example/v1"),[{"role":"user","content":"News"}],
                IMG,True)

    def test_legacy_model_cannot_use_unapproved_capabilities(self):
        for req in (self.message("Legacy", search=True),
                    self.message("Legacy", image=IMG)):
            with self.assertRaises(ValueError):
                mod.check_messages(req, config())

    def test_no_remote_image_or_bad_magic(self):
        for bad in ("https://example.com/photo.jpg",
                    "data:image/jpeg;base64," + base64.b64encode(PNG).decode(),
                    "data:image/png;base64,ZGF0YQ==",
                    "data:text/plain;base64,ZGF0YQ==",
                    "data:image/png;base64,not-valid&"):
            with self.subTest(bad=bad[:32]):
                with self.assertRaises(ValueError):
                    mod.check_messages(self.message("GPT", bad), config())

    def test_bounded_image_and_boolean_validation(self):
        too_large = "data:image/png;base64," + base64.b64encode(
            PNG + b"x" * mod.MAX_IMAGE_BYTES).decode()
        with self.assertRaises(ValueError):
            mod.checked_image_data(too_large)
        with self.assertRaises(ValueError):
            mod.check_messages(self.message("DeepSeek", search="true"), config())
        for field, value in (("web_search", "untrusted"), ("vision", "yes")):
            obj = {"id": "X", "label": "x", "model": "x",
                   "base_url": "https://provider.example/v1", "api_key": GPT_KEY, field:value}
            with self.assertRaises(ValueError):
                mod.validate_catalog([obj])

    def test_citation_metadata_is_https_only(self):
        self.assertEqual(
            mod.safe_citation({"type": "url_citation", "url": "https://news.example/1", "title": "新闻"}),
            {"url": "https://news.example/1", "title": "新闻"})
        for bad in ("http://example.com", "javascript:alert(1)",
                    "https://user:pass@example.com/foo", "file:///etc/passwd"):
            self.assertIsNone(mod.safe_citation({"url":bad}))

    def test_deepseek_stream_text_and_final_annotations(self):
        event = {"choices": [{"delta": {
            "content": "头条",
            "annotations": [{"type": "url_citation", "url_citation": {
                "url": "https://news.example/article", "title": "新闻源"}}]}}]}
        delta, sources = mod.parse_official_event(event, "chat")
        self.assertEqual(delta, "头条")
        self.assertEqual(sources[0]["title"], "新闻源")

    def test_openai_responses_delta_annotation_and_failure(self):
        self.assertEqual(
            mod.parse_official_event({"type":"response.output_text.delta", "delta":"最新"}, "responses"),
            ("最新", []))
        delta, sources = mod.parse_official_event(
            {"type": "response.output_text.annotation.added",
             "annotation": {"type": "url_citation", "url": "https://news.example/gpt", "title": "来源"}},
            "responses")
        self.assertIsNone(delta)
        self.assertEqual(sources[0]["url"], "https://news.example/gpt")
        for event in ({"type": "response.failed"}, {"type": "error"}):
            with self.assertRaises(ValueError):
                mod.parse_official_event(event, "responses")


if __name__ == "__main__":
    unittest.main()
