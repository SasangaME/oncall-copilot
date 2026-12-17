"""The model provider layer. Other modules use only chat_model()."""

from oncall_copilot.llm.factory import chat_model

__all__ = ["chat_model"]
