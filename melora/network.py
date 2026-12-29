"""Shared HTTP checks for provider requests and file transfers."""

HEADERS = {"User-Agent": "Melora/1.0 (personal music library)"}


class ProviderError(ValueError):
    """Messages safe for display, without URLs or credentials."""


class Throttled(ProviderError):
    def __init__(self, seconds, message="Источник ограничил частоту запросов"):
        super().__init__(message)
        self.seconds = seconds


def check_response(response):
    if response.status_code == 429:
        delay = response.headers.get("Retry-After", "")
        raise Throttled(max(1, int(delay)) if delay.isdecimal() else 60)
    if response.status_code != 200:
        raise ProviderError(f"Источник вернул HTTP {response.status_code}")
