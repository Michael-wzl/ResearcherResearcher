"""
LLM client for interacting with Alibaba DashScope (Qwen) models.
Uses the OpenAI-compatible API provided by DashScope.
"""

import logging
import os
from typing import Optional

from openai import OpenAI

import config

logger = logging.getLogger(__name__)
import time

# Avoid using an HTTP proxy for the DashScope endpoint when possible.
# Some proxies (or transparent network middleboxes) will terminate the
# CONNECT/TLS handshake prematurely which causes httpx/httpcore to raise
# SSL: UNEXPECTED_EOF_WHILE_READING. Setting NO_PROXY for the specific
# host prevents httpx from using an env proxy for that domain.
os.environ.setdefault("NO_PROXY", "dashscope.aliyuncs.com")
os.environ.setdefault("no_proxy", "dashscope.aliyuncs.com")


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
        # DashScope typically needs 30-90s to generate responses.
        # Allow override via env var LLM_TIMEOUT (seconds).
        self.timeout = float(os.getenv("LLM_TIMEOUT", "90"))

        if not self.api_key:
            logger.warning(
                "DASHSCOPE_API_KEY not set. LLM features will be unavailable."
            )
            self.client = None
        else:
            # Temporarily clear proxy-related env vars to avoid httpx trying to
            # use a system SOCKS proxy (which requires extra optional deps).
            # We restore previous values after initializing the client.
            proxy_env_keys = [
                "ALL_PROXY", "all_proxy", "HTTP_PROXY", "http_proxy",
                "HTTPS_PROXY", "https_proxy",
            ]
            saved = {k: os.environ.pop(k, None) for k in proxy_env_keys}
            try:
                self.client = OpenAI(
                    api_key=self.api_key,
                    base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
                    timeout=self.timeout,
                    max_retries=2,
                )
            finally:
                # restore any proxy env vars that existed
                for k, v in saved.items():
                    if v is not None:
                        os.environ[k] = v
            logger.info(
                f"LLM client initialized: model={self.model}, "
                f"base_url=dashscope.aliyuncs.com/compatible-mode/v1, "
                f"timeout={self.timeout}s"
            )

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
            # Log request meta (do not include API keys or full prompt to avoid leaking secrets)
            try:
                base_url = getattr(self.client, 'base_url', None) or getattr(self.client, 'api_base', None)
            except Exception:
                base_url = None
            logger.info(
                "LLM request: model=%s, endpoint=%s, prompt_len=%d, system_prompt=%s, temperature=%s, max_tokens=%s",
                self.model,
                (str(base_url).rstrip('/') + '/chat/completions') if base_url else '/chat/completions',
                len(prompt) if prompt is not None else 0,
                (system_prompt[:120] + '...') if system_prompt else None,
                temperature or self.temperature,
                max_tokens or self.max_tokens,
            )
            start = time.time()
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=temperature or self.temperature,
                max_tokens=max_tokens or self.max_tokens,
            )
            duration = time.time() - start
            result = response.choices[0].message.content or ""
            # response.usage may be None depending on provider
            tokens_used = None
            try:
                tokens_used = response.usage.total_tokens if response.usage else None
            except Exception:
                tokens_used = None
            logger.info(
                "LLM response: model=%s, duration=%.2fs, chars=%d, tokens=%s",
                self.model,
                duration,
                len(result),
                tokens_used or 'N/A',
            )
            logger.debug("LLM response snippet: %s", (result[:400] + '...') if len(result) > 400 else result)
            return result.strip()

        except Exception as e:
            # Include exception details and class to help debugging network issues
            logger.error("LLM API call failed (%s): %s", type(e).__name__, e, exc_info=True)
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
            # Log request meta
            try:
                base_url = getattr(self.client, 'base_url', None) or getattr(self.client, 'api_base', None)
            except Exception:
                base_url = None
            logger.info(
                "LLM multi-turn request: model=%s, endpoint=%s, messages=%d, temperature=%s, max_tokens=%s",
                self.model,
                (str(base_url).rstrip('/') + '/chat/completions') if base_url else '/chat/completions',
                len(messages),
                temperature or self.temperature,
                max_tokens or self.max_tokens,
            )
            start = time.time()
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=temperature or self.temperature,
                max_tokens=max_tokens or self.max_tokens,
            )
            duration = time.time() - start
            result = response.choices[0].message.content or ""
            try:
                tokens_used = response.usage.total_tokens if response.usage else None
            except Exception:
                tokens_used = None
            logger.info(
                "LLM multi-turn response: model=%s, duration=%.2fs, chars=%d, tokens=%s",
                self.model,
                duration,
                len(result),
                tokens_used or 'N/A',
            )
            logger.debug("LLM multi-turn response snippet: %s", (result[:400] + '...') if len(result) > 400 else result)
            return result.strip()

        except Exception as e:
            logger.error("LLM API call failed (%s): %s", type(e).__name__, e, exc_info=True)
            raise

    def is_available(self) -> bool:
        """Check if the LLM client is properly initialized."""
        return self.client is not None
