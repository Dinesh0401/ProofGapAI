"""Standard-library client for operator-configured connected assurance.

The agent can report its claims, never register evidence sources. Network or
protocol errors raise an explicit exception rather than inventing a verdict.
"""
from collections.abc import Mapping
from math import isfinite
from http.client import HTTPException
import json
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


class ProofGapError(RuntimeError):
    """Transport, HTTP or assurance protocol failure (not an assessment)."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _valid_name(value):
    return (isinstance(value, str) and 0 < len(value) <= 128
            and value.strip() == value)


class ProofGapClient:
    """Submit claims to an instance configured by a trusted operator."""

    def __init__(self, base_url: str, token: str, timeout: float = 30):
        try:
            url = urlsplit(base_url)
            host = url.hostname
            _ = url.port
        except (ValueError, AttributeError, TypeError):
            raise ValueError("Invalid ProofGap base URL") from None
        if (not isinstance(base_url, str) or not host or
                any(c.isspace() or ord(c) < 32 for c in base_url) or
                url.username is not None or url.password is not None or
                url.path not in ("", "/") or url.query or url.fragment or
                (url.scheme != "https" and
                 not (url.scheme == "http" and host in ("localhost", "127.0.0.1", "::1")))):
            raise ValueError("Use an HTTPS origin, or HTTP on loopback only")
        if not isinstance(token, str) or len(token) < 32 or not all(33 <= ord(c) <= 126 for c in token):
            raise ValueError("A valid configured agent token is required")
        if type(timeout) not in (int, float) or not isfinite(timeout) or timeout <= 0:
            raise ValueError("Timeout must be finite and positive")
        self._url = f"{url.scheme}://{url.netloc}"
        self._token = token
        self._timeout = timeout

    def _request(self, path, body=None):
        payload = json.dumps(body).encode("utf-8") if body is not None else None
        request = Request(self._url + path, data=payload, headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": "Bearer " + self._token,
        })
        try:
            # Avoid forwarding credentials through redirects or ambient proxies.
            with build_opener(ProxyHandler({}), _NoRedirect()).open(
                    request, timeout=self._timeout) as response:
                raw = response.read(1_048_577)
            if len(raw) > 1_048_576:
                raise ProofGapError("Oversized assurance response")
            result = json.loads(raw)
        except HTTPError as error:
            error.close()
            raise ProofGapError(f"Assurance server returned HTTP {error.code}") from None
        except (OSError, ValueError, HTTPException):
            raise ProofGapError("Assurance transport or JSON response failed") from None
        if not isinstance(result, dict):
            raise ProofGapError("Invalid assurance response")
        return result

    def capabilities(self):
        """Discover configured task ID and condition names, without source secrets."""
        result = self._request("/agent/capabilities")
        names = result.get("conditions")
        if (not _valid_name(result.get("task_id")) or not isinstance(names, list)
                or not 1 <= len(names) <= 32 or not all(_valid_name(name) for name in names)
                or len(set(names)) != len(names)):
            raise ProofGapError("Invalid capability response")
        return {"task_id": result["task_id"], "conditions": names}

    def assure(self, task_id: str, claims: Mapping[str, bool], *, budget: int | None = None):
        """Return the server's assessment of the complete structured claim set."""
        if (not _valid_name(task_id) or not isinstance(claims, Mapping)
                or not 1 <= len(claims) <= 32 or
                not all(_valid_name(k) and type(v) is bool for k, v in claims.items())):
            raise ValueError("Expected task ID and 1–32 named boolean claims")
        if budget is not None and (type(budget) is not int or not 0 <= budget <= 32):
            raise ValueError("Budget must be 0–32 checks or None")
        expected = dict(claims)
        body = {
            "task_id": task_id,
            "claims": [{"condition": k, "satisfied": v} for k, v in expected.items()],
        }
        if budget is not None:
            body["budget"] = budget
        result = self._request("/agent/assure", body)
        assessment = result.get("assessment")
        returned = result.get("claims")
        if (result.get("task_id") != task_id or not isinstance(returned, dict)
                or returned != expected or not all(type(v) is bool for v in returned.values())
                or not isinstance(assessment, dict)
                or assessment.get("decision") not in ("VERIFIED", "DISPROVED", "UNKNOWN")):
            raise ProofGapError("Assurance response does not match the submitted claims")
        return result


def invoke_and_assure(runnable, inputs, client: ProofGapClient, task_id: str, extract_claims, *, budget: int | None = None):
    """Wrap a synchronous runnable with a developer-defined structured extractor."""
    output = runnable.invoke(inputs)
    return {
        "output": output,
        "verification": client.assure(task_id, extract_claims(output), budget=budget),
    }
