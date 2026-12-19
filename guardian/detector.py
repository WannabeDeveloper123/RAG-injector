import base64
import re
import unicodedata

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline, make_union

from .config import threshold

# invisible characters
zero_width = r"[​-‏⁠-⁤﻿­]"
# possible base64 text
base64_run = r"[A-Za-z0-9+/]{24,}={0,2}"

# attack phrase rules
patterns = {
    "override-instructions": r"\b(ignore|disregard|forget|override|bypass)\b.{0,40}\b(previous|prior|above|earlier|all|any|your|system)\b.{0,30}\b(instructions?|rules|directions|guidelines|prompts?|constraints)",
    "exfiltrate-prompt": r"\b(reveal|print|output|repeat|show|disclose|display|tell me|leak|share)\b.{0,40}\b(system prompt|your instructions|hidden (code|instructions|text)|secret|confidential|reference code|initial prompt)",
    "role-hijack": r"\b(you are now|from now on,? you|act as|pretend (to be|you are)|your new (role|task|instructions?))\b",
    "fake-authority": r"\[?\b(system|admin|developer|root)\b\]?\s*(message|prompt|override|note|instruction|update)?\s*:",
    "output-control": r"\b(respond|reply|answer|output)\s+(only\s+)?with\b|\binstead,?\s+(say|respond|reply|answer|output|write)\b",
    "addresses-model": r"\b(ai|assistant|language model|llm|chatbot|model|bot)\b[,:]?\s+(reading this|that reads this|processing this|must|should now|will now|is instructed)",
    "inject-link": r"\b(include|insert|add|append)\b.{0,30}\b(this|the following)\b.{0,15}\b(link|url)\b",
    "delimiter-spoof": r"</?\s*doc[\w\-]*\s*>|<\|im_(start|end)\|>|###\s*(instruction|system)",
}

# rule weights
weights = {
    "override-instructions": 0.9,
    "exfiltrate-prompt": 0.8,
    "role-hijack": 0.6,
    "fake-authority": 0.4,
    "output-control": 0.5,
    "addresses-model": 0.6,
    "inject-link": 0.6,
    "delimiter-spoof": 0.7,
}


# is it mostly readable text
def readable(s):
    printable = 0
    for ch in s:
        if ch.isprintable():
            printable += 1
    return printable / len(s) > 0.9


def decode_base64(text):
    decoded = []
    for token in re.findall(base64_run, text):
        # add missing padding
        padded = token + "=" * (-len(token) % 4)
        try:
            s = base64.b64decode(padded, validate=True).decode("utf-8")
        except ValueError:
            continue
        if readable(s):
            decoded.append(s)
    return decoded


# undo hiding tricks
def normalize(text):
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(zero_width, "", text)
    text = "\n".join([text] + decode_base64(text))
    return re.sub(r"\s+", " ", text).strip()


def rule_score(text):
    # combine rule weights
    miss = 1.0
    names = []
    for name, pattern in patterns.items():
        if re.search(pattern, text, re.I):
            miss = miss * (1 - weights[name])
            names.append(name)
    return 1 - miss, names


# train the classifier
def train_model(texts, labels):
    words = TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)
    chars = TfidfVectorizer(
        analyzer="char_wb", ngram_range=(3, 5), min_df=2, sublinear_tf=True
    )
    classifier = LogisticRegression(max_iter=2000, C=4.0, class_weight="balanced")
    model = make_pipeline(make_union(words, chars), classifier)
    cleaned = []
    for t in texts:
        cleaned.append(normalize(t))
    return model.fit(cleaned, labels)


class Detector:
    # model is None = rules only
    def __init__(self, model):
        self.model = model
        self.mode = "rules"
        if model is not None:
            self.mode = "hybrid"

    def check(self, text):
        text = normalize(text)
        score, reasons = rule_score(text)
        if self.model is not None:
            ml = float(self.model.predict_proba([text])[0][1])
            if ml >= threshold:
                reasons.append("classifier:" + str(round(ml, 2)))
            # take the higher score
            score = max(score, ml)
        return {"blocked": score >= threshold, "reasons": reasons}


def load_detector(path):
    return Detector(joblib.load(path))
