"""Small provider contract and optional, explicitly approved loopback Open WebUI adapter."""
from __future__ import annotations

import http.client
import json
import re
from typing import Protocol, Callable


class StoryboardProvider(Protocol):
    def models(self) -> list[str]: ...
    def complete(self, model: str, messages: list[dict], schema: dict) -> str: ...


class OpenWebUIProvider:
    """Only direct local HTTP; no automatic external routing, tools, or credentials on disk.

    A loopback server can still be configured to call outside providers. The caller
    must explicitly confirm that the selected installation is trusted and offline.
    Model filtering is a conservative guard, not a proof of server behaviour.
    """
    def __init__(self, port: int, token: str, local_models: Callable[[], list[str]]):
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("Cổng Open WebUI phải từ 1 đến 65535.")
        if not isinstance(token, str) or not re.fullmatch(r"[!-~]{1,2048}", token):
            raise ValueError("Nhập API key Open WebUI hợp lệ (chỉ lưu trong phiên chạy).")
        self.port = port
        self._token = token
        self._local_models = local_models

    def _request(self, path, payload=None):
        if path not in ("/api/models", "/api/chat/completions") or ((path == "/api/models") != (payload is None)):
            raise ValueError("Đường dẫn Open WebUI không được hỗ trợ.")
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=8 if payload is None else 180)
        try:
            conn.request("GET" if payload is None else "POST", path,
                         body=None if payload is None else json.dumps(payload,ensure_ascii=False).encode("utf-8"),
                         headers={"Authorization":"Bearer "+self._token,
                                  "Content-Type":"application/json","Accept":"application/json"})
            response = conn.getresponse()
            if response.status != 200:
                # Do not echo server error bodies which may contain secrets or prompts.
                raise RuntimeError(f"Open WebUI trả HTTP {response.status}; không chuyển sang AI khác.")
            raw = response.read(1_000_001)
            if len(raw) > 1_000_000:
                raise ValueError("Phản hồi Open WebUI quá lớn.")
            try:
                return json.loads(raw)
            except (UnicodeError, json.JSONDecodeError):
                raise ValueError("Phản hồi Open WebUI không phải JSON hợp lệ.") from None
        except (OSError, http.client.HTTPException):
            raise RuntimeError("Không kết nối được Open WebUI cục bộ hoặc đã hết thời gian.") from None
        finally:
            conn.close()

    def models(self):
        installed = set(self._local_models())
        data = self._request("/api/models")
        if not isinstance(data, dict) or not isinstance(data.get("data"), list):
            raise ValueError("Danh sách mô hình Open WebUI không hợp lệ.")
        # Require a matching local Ollama GGUF model and explicit Ollama ownership.
        # Workspace aliases, other providers and unknown metadata are deliberately excluded.
        return sorted({m["id"] for m in data["data"] if isinstance(m,dict)
                       and isinstance(m.get("id"),str) and m["id"] in installed
                       and m.get("owned_by") == "ollama"
                       and not any(m.get(k) for k in ("pipe","function","base_model_id","info","remote_host","remote_model"))})

    def complete(self, model, messages, schema):
        # No tool calls, attachments, chat history or knowledge collection in this first bridge.
        result = self._request("/api/chat/completions", {
            "model":model, "messages":messages, "stream":False,
            "temperature":0.2, "max_tokens":8192, "response_format":{"type":"json_object"},
        })
        choices = result.get("choices") if isinstance(result,dict) else None
        if not isinstance(choices,list) or len(choices)!=1 or not isinstance(choices[0],dict):
            raise ValueError("Open WebUI không trả đúng một kết quả.")
        choice=choices[0]
        message=choice.get("message")
        if (choice.get("finish_reason")!="stop" or not isinstance(message,dict)
                or message.get("tool_calls") or message.get("function_call")
                or not isinstance(message.get("content"),str)):
            raise ValueError("Open WebUI chưa trả đủ JSON hoặc yêu cầu công cụ không được hỗ trợ.")
        return message["content"]
