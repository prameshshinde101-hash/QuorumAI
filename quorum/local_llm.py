"""Opt-in checkpoint reviewers using a local OpenAI-compatible chat server.

Each request contains only one reviewer's anonymous checkpoint flags. The
caller must run a trusted local model server with upstream forwarding disabled.
"""

import http.client
import ipaddress
import json
import math
import re


_BASE = re.compile(
    r"http://(localhost|[0-9]{1,3}(?:\.[0-9]{1,3}){3})(?::([0-9]{1,5}))?(?:/v1)?/?",
    re.ASCII | re.IGNORECASE,
)
_PARTS = ("weights-0", "weights-1", "optimizer", "step")
_MAX_RESPONSE = 256 * 1024


def _messages(reports: list[dict]) -> list[dict]:
    # Preserve every flag, in report then part order. Only the model combines
    # them. A flat vocabulary keeps the task tractable for sub-billion models.
    values = []
    for report in reports:
        if not isinstance(report, dict) or any(
            type(report.get(part, False)) is not bool for part in _PARTS
        ):
            raise ValueError("Each report must map checkpoint parts to boolean flags.")
        values.extend("good" if report.get(part) else "bad" for part in _PARTS)
    prompt = "Are all these values good? Reply YES or NO.\n" + " ".join(values)
    return [{"role": "user", "content": prompt}]


def _verdict(response: object) -> bool | None:
    if not isinstance(response, dict):
        return None
    choices = response.get("choices")
    if not isinstance(choices, list) or len(choices) != 1:
        return None
    choice = choices[0]
    if not isinstance(choice, dict) or choice.get("finish_reason", "stop") != "stop":
        return None
    message = choice.get("message")
    if not isinstance(message, dict) or message.get("refusal") or message.get("tool_calls"):
        return None
    content = message.get("content")
    if not isinstance(content, str) or not content.isascii():
        return None
    return {"YES": True, "NO": False}.get(content.strip().upper())


class LocalReviewers:
    """Review each agent independently. Unclear answers are missing observations."""

    def __init__(self, base_url: str, model: str, timeout: float = 30):
        match = _BASE.fullmatch(base_url) if isinstance(base_url, str) else None
        if not match:
            raise ValueError("Expected a loopback URL like http://127.0.0.1:8080/v1.")
        host, port = match.groups()
        # Substitute a numeric address even for localhost. No hostname resolution.
        self.host = "127.0.0.1" if host.lower() == "localhost" else host
        self.port = int(port or 80)
        if not ipaddress.IPv4Address(self.host).is_loopback or not 1 <= self.port <= 65535:
            raise ValueError("Use an IPv4 loopback host and valid port.")
        if not isinstance(model, str) or not model.strip():
            raise ValueError("Supply the model name served locally.")
        if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("Timeout must be positive and finite.")
        self.model = model.strip()
        self.timeout = timeout

    def review(self, records: list[list[dict]]) -> list[bool | None]:
        """One isolated call per nonempty set of reports, in input order."""
        return [_verdict(self.chat(_messages(reports))) if reports else None for reports in records]

    def chat(self, messages: list[dict], *, tools: list[dict] | None = None) -> object:
        """Bounded local transport shared by the dashboard and tool-call demo."""
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
            "max_tokens": 64 if tools else 8,
            "stream": False,
        }
        if tools:
            payload["tools"] = tools
        body = json.dumps(payload).encode()
        # HTTPConnection makes a direct connection and never follows redirects.
        connection = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout)
        try:
            connection.request(
                "POST",
                "/v1/chat/completions",
                body=body,
                headers={"Content-Type": "application/json"},
            )
            response = connection.getresponse()
            if response.status != 200:
                raise RuntimeError(
                    f"Local model returned HTTP {response.status}. "
                    "Check the model name and /v1/chat/completions support."
                )
            raw = response.read(_MAX_RESPONSE + 1)
            if len(raw) > _MAX_RESPONSE:
                raise RuntimeError("Local model response exceeded 256 KiB.")
            return json.loads(raw)
        except (OSError, http.client.HTTPException) as exc:
            raise RuntimeError(
                f"Local model request failed at {self.host}:{self.port}. "
                "Check that your local chat server is running and the timeout is sufficient."
            ) from exc
        except (ValueError, RecursionError) as exc:
            raise RuntimeError("Local model did not return valid chat JSON.") from exc
        finally:
            connection.close()
