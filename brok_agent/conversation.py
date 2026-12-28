"""The message history: images are dropped when old, long tool results shrink, and old turns become notes."""
from __future__ import annotations

import base64
from pathlib import Path

from .prompts import load


def image_part(data: bytes) -> dict:
    kind = "png" if data[:4] == b"\x89PNG" else "jpeg"
    return {"type": "image_url", "image_url": {"url": f"data:image/{kind};base64,{base64.b64encode(data).decode()}"}}


def image_message(text: str, images: list[bytes], labels: list[str] | None = None) -> dict:
    """Pictures, then the text. With labels each picture follows its own name, so that the model cannot mix them up."""
    parts = [image_part(i) for i in images]
    if labels:
        parts = [part for label, picture in zip(labels, parts) for part in ({"type": "text", "text": label}, picture)]
    return {"role": "user", "content": [*parts, {"type": "text", "text": text}]}


def has_image(message: dict) -> bool:
    return isinstance(message.get("content"), list) and any(p["type"] == "image_url" for p in message["content"])


def without_images(message: dict) -> dict:
    text = " ".join(p["text"] for p in message["content"] if p["type"] == "text")
    return {**message, "content": f"{text} [ảnh cũ đã bỏ khỏi hội thoại; tin vào dữ kiện đã ghi trong note, chỉ mở lại khi thiếu dữ kiện]"}


def image_tokens(part: dict) -> int:
    """About one token per 1,024 pixels, as measured on the gateway; the size of a PNG is in its first bytes."""
    data = part["image_url"]["url"].partition(",")[2]
    head = base64.b64decode(data[:32])
    if head[:4] != b"\x89PNG" or len(head) < 24:
        return 4000 if len(data) > 250_000 else 1500
    return int.from_bytes(head[16:20]) * int.from_bytes(head[20:24]) // 1024 + 100


def size(messages: list[dict]) -> int:
    """Rough token count: about 3 characters of mixed Vietnamese and code per token."""
    total = 0
    for m in messages:
        content = m.get("content")
        if isinstance(content, list):
            total += sum(image_tokens(p) if p["type"] == "image_url" else len(p["text"]) // 3 for p in content)
        else:
            total += len(content or "") // 3
        total += sum(len(c["function"]["arguments"]) // 3 + 20 for c in m.get("tool_calls", []))
    return total


class Conversation:
    def __init__(self, system: str, first: dict, *, keep_turns: int, keep_images: int):
        self.head = [{"role": "system", "content": system}, first]
        self.turns: list[list[dict]] = []       # an assistant message with everything that answers it
        self.notes = ""
        self.keep_turns, self.keep_images = keep_turns, keep_images

    def add_reply(self, message: dict) -> None:
        self.turns.append([message])

    def add(self, message: dict) -> None:
        if self.turns:
            self.turns[-1].append(message)
        else:
            self.turns.append([message])
        self.prune_images()

    def messages(self) -> list[dict]:
        head = list(self.head)
        if self.notes:
            head.append({"role": "user", "content": f"Ghi chú về các bước đã làm (thay cho phần hội thoại đã rút gọn):\n{self.notes}"})
        return head + [m for turn in self.turns for m in turn]

    def prune_images(self) -> None:
        """Keep the newest messages that carry images, plus the first screenshot while it is still recent."""
        holders = [(turn, i) for turn in self.turns for i, m in enumerate(turn) if has_image(m)]
        for turn, i in holders[:-self.keep_images]:
            turn[i] = without_images(turn[i])
        if len(self.turns) > 2 and has_image(self.head[1]):
            self.head[1] = without_images(self.head[1])

    def forget_repeats(self, same) -> None:
        """Leave only the newest of the turns whose single call is `same` (a test on its arguments, as text). A row of equal turns in
        the history makes the model write the same once more, however clearly it is told not to."""
        calls = [turn[0].get("tool_calls") or [] for turn in self.turns]
        found = [n for n, made in enumerate(calls) if len(made) == 1 and same(made[0]["function"]["arguments"])]
        self.turns = [turn for n, turn in enumerate(self.turns) if n not in found[:-1]]

    def holds(self, text: str) -> bool:
        """True when a tool result with this very text is still there in full."""
        return any(m["role"] == "tool" and str(m["content"]).startswith(text) for turn in self.turns for m in turn)

    def shrink(self, limit: int = 700) -> None:
        """Cheap step: shorten tool results outside the newest turns."""
        for turn in self.turns[:-self.keep_turns]:
            for i, m in enumerate(turn):
                if m["role"] == "tool" and len(m["content"]) > limit:
                    turn[i] = {**m, "content": m["content"][:limit] + "\n...[đã rút gọn; đọc lại nếu cần]"}

    async def compact(self, summarise, limit: int, *, force: bool = False) -> None:
        """`summarise(text)` returns a summary. Used only when shortening alone does not make enough room."""
        limit = max(limit, size(self.head) + 9_000)     # the task and the first look always stay, so there must be room beside them
        now = size(self.messages())
        if not force and now < limit:
            if now >= limit * 0.7:      # long prompts use up the tokens of the minute, so old results are cut well before the limit
                self.shrink(1500)
            return
        self.shrink()
        if not force and size(self.messages()) < limit * 0.8:
            return
        keep = max(2, self.keep_turns // 2) if force else self.keep_turns
        old, recent = self.turns[:-keep], self.turns[-keep:]
        if old and (force or sum(size(turn) for turn in old) > 3_000):      # one short turn at a time is not worth a call
            text = "\n".join(render(m) for turn in old for m in turn)
            self.notes = await summarise(load("summary").format(notes=self.notes or "(chưa có)", history=text[:120_000]))
            self.turns = recent
        if force:
            for turn in self.turns:
                for i, m in enumerate(turn):
                    if m["role"] == "tool" and len(m["content"]) > 3000:
                        turn[i] = {**m, "content": m["content"][:3000] + "\n...[đã rút gọn]"}
                    elif has_image(m) and turn is not self.turns[-1]:
                        turn[i] = without_images(m)


def render(message: dict) -> str:
    content = message.get("content") or ""
    if isinstance(content, list):
        content = " ".join(p.get("text", "[ảnh]") for p in content)
    calls = "".join(f"\n  gọi {c['function']['name']}({c['function']['arguments'][:1500]})" for c in message.get("tool_calls", []))
    return f"[{message['role']}] {content}{calls}"


def read_and_delete(path: Path) -> bytes:
    data = path.read_bytes()
    path.unlink(missing_ok=True)
    return data
