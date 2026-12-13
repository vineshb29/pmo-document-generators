import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.core.llm_client import _build_chat_completion_kwargs, _normalize_azure_endpoint, _normalize_azure_base_url, _ensure_client, chat


class BuildChatCompletionKwargsTests(unittest.TestCase):
    def test_v1_base_url_normalization(self):
        expected = "https://example.services.ai.azure.com/openai/v1/"
        for value in ("https://example.services.ai.azure.com", expected,
                      "https://example.services.ai.azure.com/openai"):
            self.assertEqual(_normalize_azure_base_url(value), expected)
        for value in ("http://example.test", "https://example.test/?secret=example"):
            with self.assertRaises(RuntimeError):
                _normalize_azure_base_url(value)

    def test_base_url_selects_v1_client_without_version_parameter(self):
        with patch("app.core.llm_client._client", None), \
                patch.multiple("app.core.llm_client.settings", AZURE_OPENAI_BASE_URL="https://example.test",
                               AZURE_OPENAI_ENDPOINT="https://legacy.openai.azure.com", AZURE_OPENAI_API_KEY="test"), \
                patch("app.core.llm_client.OpenAI") as v1, patch("app.core.llm_client.AzureOpenAI") as legacy:
            _ensure_client()
            self.assertEqual(v1.call_args.kwargs["base_url"], "https://example.test/openai/v1/")
            self.assertNotIn("api_version", v1.call_args.kwargs)
            legacy.assert_not_called()

    def test_endpoint_only_retains_legacy_azure_client(self):
        with patch("app.core.llm_client._client", None), \
                patch.multiple("app.core.llm_client.settings", AZURE_OPENAI_BASE_URL=None,
                               AZURE_OPENAI_ENDPOINT="https://legacy.openai.azure.com", AZURE_OPENAI_API_KEY="test"), \
                patch("app.core.llm_client.OpenAI") as v1, patch("app.core.llm_client.AzureOpenAI") as legacy:
            _ensure_client()
            self.assertIn("api_version", legacy.call_args.kwargs)
            v1.assert_not_called()

    def test_structured_refusal_and_truncation_are_rejected(self):
        for finish_reason, refusal in [("length", None), ("stop", "refused")]:
            with self.subTest(finish_reason=finish_reason, refusal=refusal):
                client = Mock()
                client.chat.completions.create.return_value = SimpleNamespace(choices=[
                    SimpleNamespace(finish_reason=finish_reason,
                                    message=SimpleNamespace(content="{}", refusal=refusal))])
                with patch("app.core.llm_client._ensure_client", return_value=client):
                    with self.assertRaisesRegex(RuntimeError, "refused or incomplete"):
                        chat.__wrapped__("Extract JSON", "form", response_schema={"type": "object"})

    def test_sow_structured_schema_takes_precedence_over_json_mode(self):
        schema = {"type": "object", "properties": {}, "additionalProperties": False}
        kwargs = _build_chat_completion_kwargs(model="test", messages=[], temperature=0,
                                               max_tokens=100, json_mode=True, response_schema=schema)
        self.assertEqual(kwargs["response_format"], {"type": "json_schema", "json_schema": {
            "name": "sow_scope", "strict": True, "schema": schema}})

    def test_normalizes_openai_path_endpoint_to_resource_root(self):
        endpoint = _normalize_azure_endpoint(
            "https://example-resource.openai.azure.com/openai/"
        )

        self.assertEqual(endpoint, "https://example-resource.openai.azure.com")

    def test_omits_temperature_for_gpt_5_reasoning_deployments(self):
        kwargs = _build_chat_completion_kwargs(
            model="gpt-5.4",
            messages=[{"role": "user", "content": "hello"}],
            temperature=0.7,
            max_tokens=100,
            json_mode=False,
        )

        self.assertNotIn("temperature", kwargs)
        self.assertNotIn("max_tokens", kwargs)
        self.assertEqual(kwargs["model"], "gpt-5.4")
        self.assertEqual(kwargs["max_completion_tokens"], 100)

    def test_unversioned_and_mini_gpt5_use_completion_token_limit(self):
        for model in ("gpt-5", "gpt-5-mini", "gpt-5-nano", "gpt-6-luna", "o3"):
            with self.subTest(model=model):
                kwargs = _build_chat_completion_kwargs(model=model, messages=[], temperature=0,
                                                       max_tokens=12000, json_mode=False)
                self.assertEqual(kwargs["max_completion_tokens"], 12000)
                self.assertNotIn("max_tokens", kwargs)
                self.assertNotIn("temperature", kwargs)

    def test_keeps_temperature_for_gpt_5_chat_deployments(self):
        kwargs = _build_chat_completion_kwargs(
            model="gpt-5-chat",
            messages=[{"role": "user", "content": "hello"}],
            temperature=0.7,
            max_tokens=100,
            json_mode=False,
        )

        self.assertEqual(kwargs["temperature"], 0.7)


if __name__ == "__main__":
    unittest.main()
