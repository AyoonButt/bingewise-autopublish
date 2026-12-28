import io
import json
import unittest
from unittest import mock

from shared.publish import caption_generator as cg


class _FakeResponse:
    def __init__(self, payload):
        self._data = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class CaptionProviderChainTest(unittest.TestCase):
    def setUp(self):
        self._provider = cg.CAPTION_PROVIDER
        self._gemini = cg.GEMINI_API_KEY
        self._llm_key = cg.LLM_API_KEY
        self._llm_url = cg.LLM_BASE_URL
        self._llm_model = cg.LLM_MODEL

    def tearDown(self):
        cg.CAPTION_PROVIDER = self._provider
        cg.GEMINI_API_KEY = self._gemini
        cg.LLM_API_KEY = self._llm_key
        cg.LLM_BASE_URL = self._llm_url
        cg.LLM_MODEL = self._llm_model

    def test_auto_with_no_keys_uses_template_only(self):
        cg.CAPTION_PROVIDER = "auto"
        cg.GEMINI_API_KEY = ""
        cg.LLM_API_KEY = ""
        cg.LLM_BASE_URL = "https://api.openai.com/v1"
        self.assertEqual(cg._provider_order(), ["template"])

    def test_auto_order_with_keys(self):
        cg.CAPTION_PROVIDER = "auto"
        cg.GEMINI_API_KEY = "g-key"
        cg.LLM_API_KEY = "l-key"
        self.assertEqual(cg._provider_order(), ["gemini", "openai", "template"])

    def test_auto_allows_keyless_local_llm(self):
        cg.CAPTION_PROVIDER = "auto"
        cg.GEMINI_API_KEY = ""
        cg.LLM_API_KEY = ""
        cg.LLM_BASE_URL = "http://localhost:11434/v1"
        self.assertEqual(cg._provider_order(), ["openai", "template"])

    def test_explicit_provider_modes(self):
        cg.CAPTION_PROVIDER = "template"
        self.assertEqual(cg._provider_order(), ["template"])
        cg.CAPTION_PROVIDER = "gemini"
        self.assertEqual(cg._provider_order(), ["gemini", "template"])
        cg.CAPTION_PROVIDER = "groq"
        self.assertEqual(cg._provider_order(), ["openai", "template"])

    def test_template_caption_contract_all_web_niches(self):
        cg.CAPTION_PROVIDER = "template"
        for slug in ("anime_feed", "horror_feed", "romcom_feed", "scifi_feed",
                     "thriller_feed", "shonen_action", "regency_romance"):
            caption = cg.generate(slug)
            body, tags = caption.rsplit("\n\n", 1)
            first_line = body.splitlines()[0]
            self.assertLessEqual(len(first_line), 100, slug)
            self.assertGreaterEqual(len(body), 150, slug)
            self.assertLessEqual(len(body), 280, slug)
            self.assertEqual(len(tags.split()), 5, slug)
            self.assertTrue(all(t.startswith("#") for t in tags.split()), slug)
            self.assertIn("BingeWise", body)

    def test_template_hook_contract_all_web_niches(self):
        cg.CAPTION_PROVIDER = "template"
        for slug in ("anime_feed", "horror_feed", "romcom_feed", "scifi_feed",
                     "thriller_feed", "shonen_action", "regency_romance"):
            hook = cg.generate_hook(slug)
            self.assertLessEqual(len(hook), 40, slug)
            self.assertGreaterEqual(len(hook), 10, slug)
            self.assertIn("feed", hook.lower(), slug)
            self.assertNotIn("\n", hook)

    def test_openai_compatible_request_and_parse(self):
        cg.LLM_API_KEY = "test-key"
        cg.LLM_BASE_URL = "https://llm.example/v1/"
        cg.LLM_MODEL = "test-model"
        payload = {"choices": [{"message": {"content": "  generated text  "}}]}
        with mock.patch.object(cg.urllib.request, "urlopen",
                               return_value=_FakeResponse(payload)) as urlopen:
            text = cg._openai_compatible_generate("write a caption")
        self.assertEqual(text, "generated text")
        req = urlopen.call_args[0][0]
        self.assertEqual(req.full_url, "https://llm.example/v1/chat/completions")
        self.assertEqual(req.headers.get("Authorization"), "Bearer test-key")
        sent = json.loads(req.data.decode("utf-8"))
        self.assertEqual(sent["model"], "test-model")
        self.assertEqual(sent["messages"][-1]["content"], "write a caption")

    def test_openai_compatible_supports_ollama_native_shape(self):
        cg.LLM_BASE_URL = "http://localhost:11434/v1"
        payload = {"message": {"content": "local text"}}
        with mock.patch.object(cg.urllib.request, "urlopen",
                               return_value=_FakeResponse(payload)):
            text = cg._openai_compatible_generate("hook")
        self.assertEqual(text, "local text")

    def test_generate_falls_back_from_gemini_to_openai_compatible(self):
        cg.CAPTION_PROVIDER = "auto"
        cg.GEMINI_API_KEY = "g-key"
        cg.LLM_API_KEY = "l-key"
        cg.LLM_BASE_URL = "https://llm.example/v1"
        cg.LLM_MODEL = "m"
        payload = {"choices": [{"message": {"content": "ALT CAPTION"}}]}
        with mock.patch.object(cg, "_gemini_generate",
                               side_effect=RuntimeError("429 quota exhausted")), \
             mock.patch.object(cg.urllib.request, "urlopen",
                               return_value=_FakeResponse(payload)):
            caption = cg.generate("anime_feed")
        self.assertEqual(caption, "ALT CAPTION")

    def test_generate_falls_back_to_template_when_all_providers_fail(self):
        cg.CAPTION_PROVIDER = "auto"
        cg.GEMINI_API_KEY = "g-key"
        cg.LLM_API_KEY = "l-key"
        cg.LLM_BASE_URL = "https://llm.example/v1"
        with mock.patch.object(cg, "_gemini_generate",
                               side_effect=RuntimeError("504 timeout")), \
             mock.patch.object(cg, "_openai_compatible_generate",
                               side_effect=RuntimeError("connection refused")):
            caption = cg.generate("anime_feed")
        self.assertIn("BingeWise", caption)
        self.assertIn("#anime", caption)

    def test_generate_hook_uses_openai_and_sanitizes(self):
        cg.CAPTION_PROVIDER = "openai"
        cg.LLM_API_KEY = "l-key"
        cg.LLM_BASE_URL = "https://llm.example/v1"
        cg.LLM_MODEL = "m"
        payload = {"choices": [{"message": {"content": '\"A feed for anime people\"\nextra'}}]}
        with mock.patch.object(cg.urllib.request, "urlopen",
                               return_value=_FakeResponse(payload)):
            hook = cg.generate_hook("anime_feed")
        self.assertEqual(hook, "A feed for anime people")

    def test_generate_hook_falls_back_to_template(self):
        cg.CAPTION_PROVIDER = "auto"
        cg.GEMINI_API_KEY = "g-key"
        cg.LLM_API_KEY = ""
        with mock.patch.object(cg, "_gemini_generate",
                               side_effect=RuntimeError("quota")):
            hook = cg.generate_hook("anime_feed")
        self.assertIn("feed", hook.lower())
        self.assertLessEqual(len(hook), 40)


if __name__ == "__main__":
    unittest.main()
