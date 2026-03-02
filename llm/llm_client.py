"""
LLM client for interacting with Alibaba DashScope (Qwen) models.
Uses the OpenAI-compatible API provided by DashScope.
"""

import logging
from typing import Optional

from openai import OpenAI

import config

logger = logging.getLogger(__name__)


class LLMClient:
    """
    Client for LLM interactions using Alibaba DashScope (Qwen) models.
    Uses the OpenAI-compatible endpoint provided by DashScope.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        max_tokens: int = 0,
        temperature: float = 0.0,
    ):
        """
        Initialize the LLM client.

        Args:
            api_key: DashScope API key. Defaults to config.
            model: Model name. Defaults to config.LLM_MODEL.
            max_tokens: Max tokens for response. Defaults to config.
            temperature: Sampling temperature. Defaults to config.
        """
        self.api_key = api_key or config.DASHSCOPE_API_KEY
        self.model = model or config.LLM_MODEL
        self.max_tokens = max_tokens or config.LLM_MAX_TOKENS
        self.temperature = temperature or config.LLM_TEMPERATURE

        if not self.api_key:
            logger.warning(
                "DASHSCOPE_API_KEY not set. LLM features will be unavailable."
            )
            self.client = None
        else:
            self.client = OpenAI(
                api_key=self.api_key,
                base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
            )
            logger.info(f"LLM client initialized with model: {self.model}")

    def chat(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        """
        Send a chat message to the LLM and get a response.

        Args:
            prompt: The user's prompt / question.
            system_prompt: Optional system prompt for context.
            temperature: Override default temperature.
            max_tokens: Override default max tokens.

        Returns:
            The LLM's response text.

        Raises:
            RuntimeError: If the LLM client is not initialized.
        """
        if not self.client:
            raise RuntimeError(
                "LLM client not initialized. Please set DASHSCOPE_API_KEY."
            )

        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=temperature or self.temperature,
                max_tokens=max_tokens or self.max_tokens,
            )
            result = response.choices[0].message.content or ""
            logger.debug(
                f"LLM response received: {len(result)} chars, "
                f"tokens used: {response.usage.total_tokens if response.usage else 'N/A'}"
            )
            return result.strip()

        except Exception as e:
            logger.error(f"LLM API call failed: {e}")
            raise

    def chat_with_history(
        self,
        messages: list[dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        """
        Send a multi-turn conversation to the LLM.

        Args:
            messages: List of message dicts with 'role' and 'content'.
            temperature: Override default temperature.
            max_tokens: Override default max tokens.

        Returns:
            The LLM's response text.
        """
        if not self.client:
            raise RuntimeError(
                "LLM client not initialized. Please set DASHSCOPE_API_KEY."
            )

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=temperature or self.temperature,
                max_tokens=max_tokens or self.max_tokens,
            )
            result = response.choices[0].message.content or ""
            return result.strip()

        except Exception as e:
            logger.error(f"LLM API call failed: {e}")
            raise

    def is_available(self) -> bool:
        """Check if the LLM client is properly initialized."""
        return self.client is not None
