"""Client LLM duy nhất của DCIS (Bước 4). Mặc định Ollama chạy trên máy — dữ liệu không rời máy.

Biến môi trường:
- `DCIS_LLM_MODEL` (mặc định `qwen3:4b-instruct`), `OLLAMA_URL` (mặc định `http://localhost:11434`),
  `DCIS_LLM_TIMEOUT` giây (mặc định 120), `DCIS_LLM=off` để tắt hẳn LLM (chỉ chạy phần tất định).

Vai trò của LLM bị giới hạn có chủ đích: hiểu ý định, phát hiện tình huống nguy hiểm mà từ khoá bỏ sót, diễn đạt câu
trả lời. LLM **không** cung cấp con số, đơn vị hay kết quả dự đoán — những thứ đó đến từ bộ trích xuất tất định và mô hình
đã huấn luyện. Lỗi LLM (máy chưa chạy Ollama, hết thời gian, JSON hỏng) không làm hỏng lượt trả lời: engine rơi về luồng
tất định và ghi vào trace.
"""
from __future__ import annotations

import json
import os
from collections.abc import Iterator
from typing import Protocol

import httpx

DEFAULT_MODEL = 'qwen3:4b-instruct'
DEFAULT_URL = 'http://localhost:11434'


class LLMError(RuntimeError):
    pass


class LLM(Protocol):
    name: str

    def ready(self) -> bool: ...

    def json(self, system: str, user: str, schema: dict) -> dict:
        """Trả object khớp JSON Schema `schema` (structured output). Ném LLMError khi lỗi."""
        ...

    def stream(self, system: str, messages: list[dict]) -> Iterator[str]:
        """Sinh văn bản từng mẩu. Ném LLMError khi lỗi."""
        ...


class OllamaLLM:
    def __init__(self, model: str | None = None, base_url: str | None = None, timeout: float | None = None):
        self.model = model or os.getenv('DCIS_LLM_MODEL', DEFAULT_MODEL)
        self.base_url = (base_url or os.getenv('OLLAMA_URL', DEFAULT_URL)).rstrip('/')
        self.timeout = timeout or float(os.getenv('DCIS_LLM_TIMEOUT', '120'))
        self.name = f'ollama/{self.model}'
        self.options = {'temperature': 0, 'num_ctx': 8192}

    def ready(self) -> bool:
        try:
            r = httpx.get(f'{self.base_url}/api/tags', timeout=3)
            return r.status_code == 200 and any(m.get('name') == self.model for m in r.json().get('models', []))
        except (httpx.HTTPError, ValueError):
            return False

    def json(self, system: str, user: str, schema: dict) -> dict:
        body = {'model': self.model, 'stream': False, 'format': schema, 'options': self.options, 'think': False,
                'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]}
        try:
            r = httpx.post(f'{self.base_url}/api/chat', json=body, timeout=self.timeout)
            r.raise_for_status()
            return json.loads(r.json()['message']['content'])
        except (httpx.HTTPError, KeyError, ValueError) as e:
            raise LLMError(f'{self.name}: {type(e).__name__}: {e}') from e

    def stream(self, system: str, messages: list[dict]) -> Iterator[str]:
        body = {'model': self.model, 'stream': True, 'options': {**self.options, 'temperature': 0.3}, 'think': False,
                'messages': [{'role': 'system', 'content': system}, *messages]}
        try:
            with httpx.stream('POST', f'{self.base_url}/api/chat', json=body, timeout=self.timeout) as r:
                r.raise_for_status()
                for line in r.iter_lines():
                    if not line:
                        continue
                    chunk = json.loads(line)
                    if chunk.get('error'):
                        raise LLMError(chunk['error'])
                    text = chunk.get('message', {}).get('content', '')
                    if text:
                        yield text
                    if chunk.get('done'):
                        return
        except (httpx.HTTPError, ValueError) as e:
            raise LLMError(f'{self.name}: {type(e).__name__}: {e}') from e


class NoLLM:
    """Khi `DCIS_LLM=off`: mọi lời gọi đều lỗi → engine chạy luồng tất định."""
    name = 'off'

    def ready(self) -> bool:
        return False

    def json(self, system: str, user: str, schema: dict) -> dict:
        raise LLMError('LLM đã tắt (DCIS_LLM=off)')

    def stream(self, system: str, messages: list[dict]) -> Iterator[str]:
        raise LLMError('LLM đã tắt (DCIS_LLM=off)')


class ScriptedLLM:
    """LLM giả cho test: `json` trả lần lượt các dict trong `replies` (hoặc gọi hàm `replies(user)`),
    `stream` trả `text`. Ghi lại mọi lời gọi để test kiểm prompt."""
    name = 'scripted'

    def __init__(self, replies=None, text: str = 'Giải thích chung.', fail: bool = False):
        self.replies, self.text, self.fail = replies, text, fail
        self.calls: list[tuple[str, str]] = []

    def ready(self) -> bool:
        return not self.fail

    def json(self, system: str, user: str, schema: dict) -> dict:
        self.calls.append(('json', user))
        if self.fail:
            raise LLMError('scripted failure')
        if callable(self.replies):
            return self.replies(user)
        if isinstance(self.replies, list):
            return self.replies.pop(0)
        return self.replies or {}

    def stream(self, system: str, messages: list[dict]) -> Iterator[str]:
        self.calls.append(('stream', messages[-1]['content']))
        if self.fail:
            raise LLMError('scripted failure')
        yield self.text


def get_llm() -> LLM:
    return NoLLM() if os.getenv('DCIS_LLM', '').lower() == 'off' else OllamaLLM()
