"""Chat history types and limits. Kept free of AI library imports so the API
layer can validate requests without loading them."""

from dataclasses import dataclass
from typing import Literal

MAX_CHAT_HISTORY_MESSAGES = 6
MAX_CHAT_HISTORY_MESSAGE_LENGTH = 4000


@dataclass(frozen=True, slots=True)
class ChatHistoryMessage:
    role: Literal["user", "assistant"]
    content: str
