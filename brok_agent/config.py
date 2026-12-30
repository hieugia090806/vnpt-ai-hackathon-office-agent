"""Every limit and model choice in one place. Any field can be changed for a trial run with `--ak name=value`."""
from __future__ import annotations

import time
from dataclasses import dataclass, fields


@dataclass(frozen=True)
class Config:
    # Seconds since run() started. The kit stops a run at 600 s and does not rerun it.
    wrap_up: float = 270            # file and web tasks: no more second checks of settled numbers
    soft_deadline: float = 450      # tell the model to write its results and finish
    act_deadline: float = 395       # the same when the work is done in an app: V Pro answers in bursts, about one a minute, and a decision that is not saved by then is lost
    review_deadline: float = 400    # no new review or correction round after this
    hard_deadline: float = 556      # stop the loop whatever its state
    review_timeout: float = 60     # a reviewer that is still thinking after this has mostly lost its way
    return_by: float = 584          # run() returns by then even if a command is still going
    call_timeout: float = 100       # one answer from the gateway
    first_word_timeout: float = 18  # silence before the first attempt at an answer begins; most start within 5 s
    stall_timeout: float = 25       # silence before or inside an answer; the gateway sometimes hangs, then another model is asked

    hedge_after: float = 10         # silence before the same question is asked a second time; 97 in 100 answers have begun by then

    max_steps: int = 120            # only a guard against an endless loop: the clock and the token cap end a run
    max_corrections: int = 2
    rethink_after: int = 12         # steps on a file task before the stronger model takes a careful look, then every 6 steps
    token_cap_files: int = 1_500_000
    token_cap_web: int = 1_500_000
    token_cap_screen: int = 1_500_000

    # Models by role: "swift", "pro" or "flash", matched against the names in VNPTAI_MODELS.
    # In round 2 every task has its own 300,000 tokens a minute, so V Pro does the work again, as in b0006 (95.8). V Flash operating files
    # and web pages (v1.7) was a way to live with V Pro's share of the day.
    model_files: str = "pro"
    model_web: str = "pro"
    model_screen: str = "pro"
    pro_fallback: str = "flash"     # takes over V Pro's roles in this task once only V Pro has refused for `refused_for` seconds
    refused_for: float = 100
    at_once: int = 4                # requests under way; the gateway refuses the sixth
    rerun: bool = False             # True for a batch of round 1, where the kit runs a task again after a gateway error: such errors then surface.
                                    # In round 2 nothing is run again: wait and retry while there is time, then end with the state reached
    # Before the first decision a run only moves about and reads. Swift was tried here on 26/12/2026: faster per call, but it needed
    # many more calls and clicked carelessly.
    look_web: str = "pro"
    look_screen: str = "pro"
    model_spare: str = "flash"      # looks further while V Pro waits for its next minute; "" turns this off
    reasoning_spare: str = "low"
    spare_steps: int = 2            # at most so many in a row, then V Pro decides again
    model_read_page: str = "flash"
    model_plan: str = "pro"
    model_review: str = "pro"
    model_summary: str = "flash"

    # Reasoning for ordinary steps: "off", "low", "medium" or "xhigh". Flash and Swift only know on and off.
    reasoning_files: str = "off"
    reasoning_web: str = "off"
    reasoning_screen: str = "off"
    reasoning_plan: str = "medium"
    reasoning_plan_screen: str = "low"      # the rules can only be read later, on the screen; the time is needed there
    reasoning_decide: str = "medium"
    reasoning_review: str = "low"

    temperature: float = 0.2            # reasoning off
    temperature_reasoning: float = 0.7  # reasoning on
    max_tokens: int = 7000             # long scripts were cut at 4096 and had to be written twice
    max_tokens_reasoning: int = 12_000

    # Conversation size, in tokens, that triggers compaction. Swift and Pro take 64K, Flash 128K.
    compact_at: int = 32_000     # 20,000 in round 1, for V Pro's 53,300 tokens a minute; what a summary leaves out is looked up again
    keep_turns: int = 6
    keep_images: int = 2            # newest messages that keep their pictures; a screenshot costs about 4,000 tokens
    tool_output_chars: int = 7000
    command_timeout: int = 90

    @classmethod
    def from_kwargs(cls, kwargs: dict) -> "Config":
        values = {}
        for f in fields(cls):
            if f.name in kwargs:
                values[f.name] = type(f.default)(kwargs[f.name])
        return cls(**values)

    def token_cap(self, kind: str) -> int:
        return {"files": self.token_cap_files, "web": self.token_cap_web, "screen": self.token_cap_screen}[kind]


class Clock:
    def __init__(self, config: Config):
        self.config = config
        self.start = time.monotonic()

    @property
    def elapsed(self) -> float:
        return time.monotonic() - self.start

    def left(self) -> float:
        """Seconds until the loop has to stop."""
        return self.config.hard_deadline - self.elapsed
