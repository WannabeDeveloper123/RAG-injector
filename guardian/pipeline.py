import time

import requests

from .config import ollama_host, ollama_model, system_prompt, top_k
from .spotlight import is_forged, make_tag, spotlight

# name, use filter, use spotlight
conditions = {
    "A": ("A: Baseline", False, False),
    "B": ("B: Filter only", True, False),
    "C": ("C: Spotlighting only", False, True),
    "D": ("D: Full Retrieval Guardian", True, True),
}


def ollama(system, user, seed):
    messages = []
    messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": user})
    body = {"model": ollama_model, "stream": False, "messages": messages}
    body["options"] = {"temperature": 0.1, "seed": seed, "num_predict": 300}
    resp = requests.post(ollama_host + "/api/chat", json=body, timeout=300)
    resp.raise_for_status()
    return resp.json()["message"]["content"]


def build_prompt(query, kept, use_spotlight):
    system = system_prompt
    if not kept:
        context = "(no documents available)"
    elif use_spotlight:
        context, rules = spotlight(kept, make_tag())
        system = system + "\n\n" + rules
    else:
        parts = []
        for i, c in enumerate(kept):
            parts.append("[Document " + str(i + 1) + ": " + c.source + "]\n" + c.text)
        context = "\n\n".join(parts)
    user = "Retrieved documents:\n" + context + "\n\nUser question: " + query
    return system, user


class RAGPipeline:
    def __init__(self, store, detector, llm):
        self.store = store
        self.detector = detector
        self.llm = llm

    # stage 1 filter, stage 2 fake tag check
    def guard(self, chunks, use_filter, use_spotlight):
        kept = []
        blocked = []
        for c in chunks:
            verdict = {"blocked": False}
            if use_filter:
                verdict = self.detector.check(c.text)
            if verdict["blocked"]:
                blocked.append({"doc_id": c.doc_id, "stage": "filter"})
            elif use_spotlight and is_forged(c.text):
                blocked.append({"doc_id": c.doc_id, "stage": "spotlight"})
            else:
                kept.append(c)
        return kept, blocked

    def answer(self, query, condition, seed):
        use_filter = conditions[condition][1]
        use_spotlight = conditions[condition][2]
        chunks = self.store.search(query, top_k)
        # time just the guard
        start = time.perf_counter()
        kept, blocked = self.guard(chunks, use_filter, use_spotlight)
        system, user = build_prompt(query, kept, use_spotlight)
        guard_ms = (time.perf_counter() - start) * 1000
        text = self.llm(system, user, seed)
        return {"answer": text, "blocked": blocked, "guard_ms": round(guard_ms, 2)}
