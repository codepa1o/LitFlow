from __future__ import annotations

import math
import re
from typing import Any

from ..dataset import TOPIC_BY_NAME, TOPIC_SPECS, clean_text


TOPIC_KEYWORDS: dict[int, tuple[str, ...]] = {
    0: (
        "deep learning",
        "neural network",
        "cnn",
        "rnn",
        "lstm",
        "transformer",
        "attention mechanism",
        "backpropagation",
        "convolutional",
        "recurrent",
        "autoencoder",
        "gan",
        "vae",
        "feedforward",
        "embedding",
        "neural architecture",
        "gradient descent",
        "batch normalization",
    ),
    1: (
        "natural language processing",
        "nlp",
        "large language model",
        "llm",
        "bert",
        "gpt",
        "language model",
        "text understanding",
        "machine translation",
        "question answering",
        "summarization",
        "named entity recognition",
        "sentiment analysis",
        "pre-training",
        "fine-tuning",
        "prompt",
        "tokenization",
        "word embedding",
        "sequence to sequence",
    ),
    2: (
        "computer vision",
        "image recognition",
        "object detection",
        "semantic segmentation",
        "multimodal",
        "vision transformer",
        "vit",
        "image classification",
        "video understanding",
        "action recognition",
        "3d vision",
        "point cloud",
        "visual question answering",
        "image generation",
        "cross-modal",
        "clip",
    ),
    3: (
        "reinforcement learning",
        "q-learning",
        "policy gradient",
        "actor-critic",
        "multi-agent",
        "agent",
        "reward",
        "exploration",
        "mdp",
        "deep reinforcement learning",
        "drl",
        "imitation learning",
        "offline rl",
        "autonomous agent",
        "decision making",
        "control policy",
    ),
    4: (
        "graph neural network",
        "gnn",
        "knowledge graph",
        "graph embedding",
        "link prediction",
        "node classification",
        "graph convolution",
        "gcn",
        "gat",
        "knowledge representation",
        "relation extraction",
        "heterogeneous graph",
        "message passing",
    ),
    5: (
        "adversarial attack",
        "adversarial robustness",
        "adversarial defense",
        "privacy preserving",
        "differential privacy",
        "explainability",
        "interpretable ai",
        "fairness",
        "algorithmic bias",
        "backdoor attack",
        "model watermarking",
        "trustworthy ai",
        "ai safety",
        "malware detection",
        "robustness",
    ),
    6: (
        "distributed computing",
        "edge computing",
        "cloud computing",
        "federated learning",
        "distributed training",
        "model parallelism",
        "edge ai",
        "on-device inference",
        "serverless",
        "microservice",
        "scalability",
        "load balancing",
        "distributed system",
    ),
    7: (
        "software engineering",
        "code generation",
        "program synthesis",
        "automated testing",
        "bug detection",
        "code review",
        "refactoring",
        "devops",
        "ci/cd",
        "static analysis",
        "software defect",
        "code completion",
        "intelligent development",
        "program repair",
        "test generation",
        "software maintenance",
        "defect prediction",
    ),
}


def classify_paper(
    title: str,
    abstract: str = "",
    keywords: str | list[str] = "",
    subdomain: str = "",
) -> tuple[int, float]:
    """Assign one of the 8 LitFlow topics using weighted keyword evidence."""

    title_text = clean_text(title).lower()
    abstract_text = clean_text(abstract).lower()
    if isinstance(keywords, list):
        keyword_text = " , ".join(clean_text(item).lower() for item in keywords)
    else:
        keyword_text = clean_text(keywords).lower()
    subdomain_text = clean_text(subdomain)
    scores: dict[int, float] = {}
    for topic_id, terms in TOPIC_KEYWORDS.items():
        score = 0.0
        for term in terms:
            if term in title_text:
                score += 4.0
            if term in keyword_text:
                score += 3.0
            if term in abstract_text:
                score += 1.0
        scores[topic_id] = score
    if subdomain_text in TOPIC_BY_NAME:
        scores[TOPIC_BY_NAME[subdomain_text][0]] += 6.0
    best_topic = max(scores, key=lambda topic_id: (scores[topic_id], -topic_id))
    best_score = scores[best_topic]
    if best_score <= 0:
        return best_topic, 0.35
    total = sum(
        math.exp(min(score, 30.0) * 0.65) for score in scores.values() if score > 0
    )
    membership = math.exp(min(best_score, 30.0) * 0.65) / (total or 1.0)
    return best_topic, round(max(0.35, min(1.0, membership)), 4)


def topic_name(topic_id: int) -> str:
    for current_id, name, _ in TOPIC_SPECS:
        if current_id == topic_id:
            return name
    return "未分类"


def topic_payload(topic_id: int) -> dict[str, Any]:
    for current_id, name, color in TOPIC_SPECS:
        if current_id == topic_id:
            return {"id": current_id, "name": name, "color": color}
    return {"id": topic_id, "name": "未分类", "color": "#888888"}


_OFF_TOPIC = re.compile(
    r"\b("
    r"medicine|medical|clinical|patient|hospital|diagnos(?:e|is)|therapy|treatment|"
    r"oncology|cancer|tumou?r|cardio|cardiac|radiolog(?:y|ic)|mri|ct scan|ultrasound|"
    r"patholog(?:y|ical)|chemotherapy|radiotherapy|prognosis|biomarker|healthcare|"
    r"electronic health record|ehr|pubmed|biomedical|disease|rehabilitat(?:e|ion)|"
    r"agricultur(?:e|al)|crop|soybean|rice|wheat|maize|irrigation|fertiliz(?:er|ation)|"
    r"soil|livestock|pest|plant disease|yield prediction|astrophysic(?:s|al)|supernova|"
    r"telescope|light curve|photonics?|quantum optics|condensed matter|particle physics"
    r")\b",
    re.IGNORECASE,
)
_STRONG_CS_SIGNALS = (
    "machine learning",
    "deep learning",
    "neural network",
    "convolutional neural",
    "transformer",
    "language model",
    "reinforcement learning",
    "graph neural",
    "knowledge graph",
    "federated learning",
    "adversarial",
    "diffusion model",
    "self-supervised",
    "representation learning",
    "computer vision",
    "edge computing",
    "edge ai",
    "distributed training",
    "distributed system",
    "software engineering",
    "code generation",
    "program synthesis",
    "programming language",
    "algorithm",
    "computer science",
)
_ARXIV_CATEGORY = re.compile(r"^[a-z][a-z0-9-]*(?:\.[a-z0-9-]+)+$", re.IGNORECASE)
_NON_CS_ARXIV_PREFIXES = (
    "astro-ph",
    "physics.",
    "cond-mat",
    "gr-qc",
    "hep-",
    "nucl-",
    "q-bio",
    "q-fin",
    "math-ph",
    "nlin.",
    "chem-",
    "econ.",
)


def _as_keyword_list(keywords: str | list[str]) -> list[str]:
    if isinstance(keywords, list):
        return [clean_text(item).lower() for item in keywords if clean_text(item)]
    return [clean_text(item).lower() for item in re.split(r"[,;]", clean_text(keywords)) if clean_text(item)]


def passes_corpus_filter(
    *,
    title: str,
    abstract: str = "",
    keywords: str | list[str] = "",
    source: str = "",
    url: str = "",
) -> bool:
    """Keep the CS/AI corpus focused while avoiding aggressive recall loss."""

    title_text = clean_text(title).lower()
    abstract_text = clean_text(abstract).lower()
    keyword_list = _as_keyword_list(keywords)
    full_text = f"{title_text} {abstract_text} {' '.join(keyword_list)}"
    strong_signal = any(term in full_text for term in _STRONG_CS_SIGNALS)
    is_arxiv = source.strip().lower() == "arxiv" or "arxiv.org/" in url.lower()
    if is_arxiv:
        categories = [item for item in keyword_list if _ARXIV_CATEGORY.match(item)]
        if categories:
            primary = categories[0]
            if not (primary.startswith("cs.") or primary == "stat.ml"):
                return False
            if any(primary.startswith(prefix) for prefix in _NON_CS_ARXIV_PREFIXES):
                return False
            return True
    if _OFF_TOPIC.search(full_text) and not strong_signal:
        return False
    return True
