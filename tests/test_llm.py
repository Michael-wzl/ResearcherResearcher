"""
Unit tests for LLM module.
All tests mock the OpenAI API calls to avoid actual API usage.
"""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))


class TestLLMClient(unittest.TestCase):
    """Tests for llm.llm_client.LLMClient."""

    @patch("config.DASHSCOPE_API_KEY", "test-key-123")
    def setUp(self):
        from llm.llm_client import LLMClient
        self.client = LLMClient()

    @patch("config.DASHSCOPE_API_KEY", "test-key-123")
    def test_is_available_with_key(self):
        """Test is_available returns True when API key is set."""
        from llm.llm_client import LLMClient
        client = LLMClient()
        self.assertTrue(client.is_available())

    @patch("config.DASHSCOPE_API_KEY", "")
    def test_is_available_without_key(self):
        """Test is_available returns False when API key is empty."""
        from llm.llm_client import LLMClient
        client = LLMClient()
        self.assertFalse(client.is_available())

    @patch("config.DASHSCOPE_API_KEY", "test-key-123")
    def test_chat(self):
        """Test chat method with mocked API."""
        from llm.llm_client import LLMClient
        client = LLMClient()

        mock_response = MagicMock()
        mock_choice = MagicMock()
        mock_choice.message.content = "Hello! I'm an AI assistant."
        mock_response.choices = [mock_choice]

        with patch.object(client.client.chat.completions, "create", return_value=mock_response):
            result = client.chat("Hello", "You are helpful.")
            self.assertEqual(result, "Hello! I'm an AI assistant.")

    @patch("config.DASHSCOPE_API_KEY", "test-key-123")
    def test_chat_error_handling(self):
        """Test chat raises on API error."""
        from llm.llm_client import LLMClient
        client = LLMClient()

        with patch.object(
            client.client.chat.completions,
            "create",
            side_effect=Exception("API Error"),
        ):
            with self.assertRaises(Exception):
                client.chat("Hello", "You are helpful.")

    @patch("config.DASHSCOPE_API_KEY", "test-key-123")
    def test_chat_with_history(self):
        """Test chat_with_history method."""
        from llm.llm_client import LLMClient
        client = LLMClient()

        mock_response = MagicMock()
        mock_choice = MagicMock()
        mock_choice.message.content = "Response with history."
        mock_response.choices = [mock_choice]

        messages = [
            {"role": "system", "content": "System prompt"},
            {"role": "user", "content": "First message"},
            {"role": "assistant", "content": "First response"},
            {"role": "user", "content": "Second message"},
        ]

        with patch.object(client.client.chat.completions, "create", return_value=mock_response):
            result = client.chat_with_history(messages)
            self.assertEqual(result, "Response with history.")


class TestPrompts(unittest.TestCase):
    """Tests for llm.prompts module."""

    def setUp(self):
        from llm import prompts
        self.prompts = prompts

    def test_system_prompts_exist(self):
        """Test that system prompts are defined and non-empty."""
        self.assertIsInstance(self.prompts.SYSTEM_PROMPT_RESEARCHER, str)
        self.assertGreater(len(self.prompts.SYSTEM_PROMPT_RESEARCHER), 50)
        self.assertIsInstance(self.prompts.SYSTEM_PROMPT_PARSER, str)
        self.assertGreater(len(self.prompts.SYSTEM_PROMPT_PARSER), 50)

    def test_extract_professor_info_template(self):
        """Test EXTRACT_PROFESSOR_INFO template is formattable."""
        template = self.prompts.EXTRACT_PROFESSOR_INFO
        self.assertIn("{", template)
        self.assertIn("}", template)

    def test_parse_resume_template(self):
        """Test PARSE_RESUME template is formattable."""
        template = self.prompts.PARSE_RESUME
        self.assertIn("{", template)

    def test_generate_cold_email_template(self):
        """Test GENERATE_COLD_EMAIL template is formattable."""
        template = self.prompts.GENERATE_COLD_EMAIL
        self.assertIn("{", template)

    def test_analyze_research_overlap_template(self):
        """Test ANALYZE_RESEARCH_OVERLAP template is formattable."""
        template = self.prompts.ANALYZE_RESEARCH_OVERLAP
        self.assertIn("{", template)


if __name__ == "__main__":
    unittest.main()
