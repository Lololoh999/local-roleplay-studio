"""Backward-compatible alias for the BooruNL tagger client.

The original Qwen tagger has been replaced by BooruNL. New code should import
from ``tagger_api`` directly. The old names are re-exported here so existing
imports do not break.
"""

from tagger_api import (
    BooruNLClient,
    TaggerAPIError,
    TaggerClient,
    TaggerError,
    TaggerResponseError,
    TaggerTimeoutError,
    TaggerUnavailableError,
    clean_danbooru_tags,
    clean_tags,
)

QwenClient = BooruNLClient
QwenError = TaggerError
QwenUnavailableError = TaggerUnavailableError
QwenTimeoutError = TaggerTimeoutError
QwenAPIError = TaggerAPIError
QwenResponseError = TaggerResponseError

__all__ = [
    "BooruNLClient",
    "TaggerClient",
    "TaggerError",
    "TaggerUnavailableError",
    "TaggerTimeoutError",
    "TaggerAPIError",
    "TaggerResponseError",
    "clean_danbooru_tags",
    "clean_tags",
    "QwenClient",
    "QwenError",
    "QwenUnavailableError",
    "QwenTimeoutError",
    "QwenAPIError",
    "QwenResponseError",
]
