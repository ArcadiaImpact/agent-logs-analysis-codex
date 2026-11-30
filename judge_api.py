"""One judge call as one request to the Claude Messages API, with Python's standard library only.

Until 2026-11-27 every judge call started a `claude -p` program (170 to 190 MB each, one API request, then exit). A call
is now an HTTP request from a thread: no program to start, nothing to install, and no dependence on the Claude Code
version on the machine.

  answer, usage = judge_api.call(system, schema, prompt, model, effort, timeout, key)

The request: the system prompt as a cached block (the questions on one task share it), the question as the user
message, the answer returned through a StructuredOutput tool that takes the judge's JSON schema (see answer_mode),
effort from study_config.json. No sampling settings and no thinking setting: the judge models think adaptively by
default and effort is the only control.

Errors:
  Busy things (429, 529, 5xx, a dropped connection) are waited out and tried again inside the call.
  Limit      the account cannot pay or is over its spend cap, or stayed rate-limited through every wait: the run stops.
  BadKey     the key was not accepted: the run stops.
  ApiError   anything else (a refused request, a declined or cut-off answer, a timeout): an ordinary failed call.

The key goes in the x-api-key header and nowhere else. The address can be changed for tests, to this machine only.
"""
import json
import os
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2026-10-21"
MAX_TOKENS = 16000                 # the answers are short; thinking counts toward this too
WAITS = (2, 5, 15, 30, 60, 60)     # seconds before each new try of a busy request, when the API names no wait
LONGEST_WAIT = 120


class ApiError(RuntimeError):
    """This call failed; another call may work. usage: the token counts, when the API answered and was paid."""
    usage = None


class Limit(RuntimeError):
    """The account is out of credit, over its spend cap, or rate-limited for longer than the waits."""


class BadKey(RuntimeError):
    """The API did not accept the key."""


def api_url():
    """The Messages API address. CCUSAGE_API_URL changes it for tests, and only to this machine: any other address
    is refused, so a stray setting cannot send the key somewhere else."""
    url = os.environ.get("CCUSAGE_API_URL")
    if not url:
        return API_URL
    host = urllib.parse.urlparse(url).hostname
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ApiError("CCUSAGE_API_URL may only point at this machine (127.0.0.1 or localhost); it is for tests")
    return url


# How the answer is asked for. "tool": as `claude -p` asked until 2026-11-27 (captured from its request that day): one
# line saying what the model is, then the judge's system prompt, and a StructuredOutput tool whose input is the answer.
# "format": the API's own JSON output (output_config.format), nothing added. On 10 tasks judged both ways "format"
# moved more answers than a second `claude -p` run did. CCUSAGE_JUDGE_ANSWER picks one.
AGENT_LINE = "You are a Claude agent, built on Anthropic's Claude Agent SDK."
TOOL_NAME = "StructuredOutput"
CACHED = {"type": "ephemeral"}


def answer_mode():
    return "format" if os.environ.get("CCUSAGE_JUDGE_ANSWER") == "format" else "tool"


def request_body(system, schema, prompt, model, effort):
    if answer_mode() == "format":
        return {"model": model, "max_tokens": MAX_TOKENS,
                "system": [{"type": "text", "text": system, "cache_control": CACHED}],
                "messages": [{"role": "user", "content": prompt}],
                "output_config": {"effort": effort, "format": {"type": "json_schema", "schema": schema}}}
    return {"model": model, "max_tokens": MAX_TOKENS,
            "system": [{"type": "text", "text": AGENT_LINE, "cache_control": CACHED}, {"type": "text", "text": system, "cache_control": CACHED}],
            "tools": [{"name": TOOL_NAME, "description": "return the final response as structured JSON", "input_schema": schema}],
            "messages": [{"role": "user", "content": [{"type": "text", "text": prompt, "cache_control": CACHED}]}],
            "output_config": {"effort": effort}}


def _error(status, raw):
    """(type, message, code) from an error response body."""
    try:
        e = json.loads(raw).get("error") or {}
    except (ValueError, AttributeError):
        return None, raw[:300], None
    return e.get("type"), str(e.get("message") or "")[:300], (e.get("details") or {}).get("error_code")


def _answer(d):
    stop = d.get("stop_reason")
    if stop == "refusal":
        raise ApiError(f"the model declined to answer ({(d.get('stop_details') or {}).get('category') or 'no category'})")
    if stop == "max_tokens":
        raise ApiError("the answer was cut off at the token limit")
    for b in d.get("content") or []:
        if b.get("type") == "tool_use" and b.get("name") == TOOL_NAME:
            if not isinstance(b.get("input"), dict) or not b["input"]:
                raise ApiError(f"the answer was empty ({stop})")
            return b["input"]
    text = "".join(b.get("text") or "" for b in d.get("content") or [] if b.get("type") == "text")
    if answer_mode() == "tool":
        raise ApiError(f"the model answered in text, not through the answer tool ({stop}): {text[:200]}")
    try:
        out = json.loads(text)
    except ValueError:
        raise ApiError(f"the answer was not JSON ({stop}): {text[:200]}") from None
    if not isinstance(out, dict) or not out:
        raise ApiError(f"the answer was empty ({stop})")
    return out


NUDGE = f"Call the {TOOL_NAME} tool now with your final answer."


def _add(a, b):
    """Token counts of two requests, added."""
    return {k: (a.get(k) or 0) + (b.get(k) or 0) if isinstance(a.get(k, 0), (int, float)) and isinstance(b.get(k, 0), (int, float))
            else (b.get(k) if k in b else a.get(k)) for k in set(a) | set(b)}


def call(system, schema, prompt, model, effort, timeout, key, on_busy=None, sleep=time.sleep):
    """One judge call. Returns (answer, usage): the answer as the schema describes it, and the API's token counts.
    on_busy(status) is called each time the API says it is busy (429, 529, 5xx; None for a dropped connection).
    A model that answers in text where the answer tool was expected is asked once more, in the same conversation, to
    call the tool (seen once in 52 calls, 2026-11-27). An ApiError about an answer carries .usage: the call was paid for."""
    if not key:
        raise BadKey("no API key")
    body = request_body(system, schema, prompt, model, effort)
    d = _post(body, timeout, key, on_busy, sleep)
    usage = d.get("usage") or {}
    try:
        if "tools" in body and d.get("stop_reason") == "end_turn" and not any(b.get("type") == "tool_use" for b in d.get("content") or []):
            body = dict(body, messages=body["messages"] + [{"role": "assistant", "content": d["content"]}, {"role": "user", "content": NUDGE}])
            d = _post(body, timeout, key, on_busy, sleep)
            usage = _add(usage, d.get("usage") or {})
        return _answer(d), usage
    except ApiError as e:
        e.usage = usage
        raise


def _post(body, timeout, key, on_busy, sleep):
    """Send one request and return the API's reply, waiting out the times it is busy."""
    data = json.dumps(body).encode()
    headers = {"x-api-key": key, "anthropic-version": API_VERSION, "content-type": "application/json",
               "user-agent": "agent-logs-analysis"}
    url = api_url()
    last = ""
    for attempt in range(len(WAITS) + 1):
        wait = WAITS[min(attempt, len(WAITS) - 1)]
        status = None
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers, method="POST"), timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as e:
            status = e.code
            kind, msg, code = _error(status, e.read().decode("utf-8", errors="replace"))
            last = f"{status} {kind or ''}: {msg}"
            after = e.headers.get("retry-after") if e.headers else None
            if status in (401, 403):
                raise BadKey(f"the API did not accept the key ({last})") from None
            if status == 402 or code == "enforced_spend_limit_reached" or "credit balance is too low" in msg.lower():
                raise Limit(f"the account cannot pay for this call ({last})") from None
            if status == 429 or status >= 500:
                try:
                    wait = min(LONGEST_WAIT, float(after)) if after else wait
                except ValueError:
                    pass
            else:
                raise ApiError(f"the API refused the request ({last})") from None
        except socket.timeout:
            raise ApiError(f"no answer within {timeout} seconds") from None
        except (urllib.error.URLError, ConnectionError, OSError) as e:   # the connection failed or was dropped
            if isinstance(getattr(e, "reason", None), socket.timeout):
                raise ApiError(f"no answer within {timeout} seconds") from None
            last = f"connection failed: {str(getattr(e, 'reason', e))[:200]}"
        except ValueError:
            last = "the API's reply was not JSON"
        if on_busy:
            on_busy(status)
        if attempt < len(WAITS):
            sleep(wait)
    if last.startswith("429"):
        raise Limit(f"the API stayed rate-limited through {len(WAITS)} waits ({last})")
    raise ApiError(f"the API stayed unavailable through {len(WAITS)} waits ({last})")
