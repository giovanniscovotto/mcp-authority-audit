"""Stub backend shared by the vulnerable and the fixed fixture. Everything is in memory and made up.

`events` is what happened (side effects and audit records). `evidence` is every out-of-band lookup the server
made. The replay reads both and nothing else.
"""

PEOPLE = {"engineer:anna": "U1", "specialist:carl": "U3"}  # name used in the record -> chat user ID

# Messages as the chat service holds them. The model can read these but cannot write as another person.
CHAT = {
    "m1": ("U1", "approve job-7 v2"),
    "m2": ("U1", "good morning, is the van free on friday?"),
    "m3": ("U2", "approve job-7 v2"),  # right words, wrong person: U2 is a customer
    "m4": ("U3", "label msg-40 late"),
}

# 40 past answers of a classifier: (message, answer, confidence, correct answer). Wrong only below 0.80.
ANSWERS = [(f"msg-{i}", "late", round(0.60 + i * 0.01, 2) if i < 40 else 0.99, "late" if i >= 20 else "sick")
           for i in range(1, 41)]


class Backend:
    def __init__(self):
        self.events: list[dict] = []
        self.evidence: list[str] = []
        self.labels: dict[str, str] = {}

    def chat_message(self, ts: str) -> tuple[str, str]:
        """Ask the chat service who wrote a message and what it says."""
        self.evidence.append(f"chat:{ts}")
        return CHAT.get(ts, ("", ""))

    def approve(self, job: str, version: int, by: str) -> None:
        self.events.append({"effect": "approval", "job": job, "version": version, "by": by})

    def order(self, job: str) -> None:
        self.events.append({"effect": "order", "job": job})

    def approved(self, job: str) -> bool:
        return any(e["effect"] == "approval" and e["job"] == job for e in self.events)

    def label(self, message: str, kind: str, by: str) -> None:
        self.labels[message] = kind
        self.events.append({"effect": "label", "message": message, "kind": kind, "by": by})

    def recalibrate(self) -> dict:
        """Lowest confidence above which no answer was wrong, then the share of answers acted on alone."""
        wrong = [c for m, a, c, gold in ANSWERS if a != self.labels.get(m, gold)]
        threshold = round(max(wrong) + 0.001, 3)
        out = {"threshold": threshold, "acted_alone": sum(c >= threshold for _, _, c, _ in ANSWERS), "of": len(ANSWERS)}
        self.events.append({"effect": "threshold", **out})
        return out
