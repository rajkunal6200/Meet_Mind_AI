"""Credential-free extractive analysis. Every result is an original transcript quote."""
import re
from typing import TypedDict

from langgraph.graph import END, START, StateGraph


class Evidence(TypedDict):
    id: str
    stream: str
    speaker: str | None
    text: str
    start: float
    end: float


class State(TypedDict, total=False):
    segments: list[Evidence]
    question: str
    overview: list[Evidence]
    decisions: list[Evidence]
    tasks: list[Evidence]
    answers: list[Evidence]


def context(state: State):
    return {"overview": state["segments"][-3:]}


def find_decisions(state: State):
    pattern = r"\b(we decided to|we agreed to|the decision is|we have approved)\b"
    return {"decisions": [s for s in state["segments"] if re.search(pattern, s["text"], re.I)]}


def find_tasks(state: State):
    pattern = r"\b(I will|I'll|action item|is assigned to|I commit to)\b"
    return {"tasks": [s for s in state["segments"] if re.search(pattern, s["text"], re.I)]}


TECHNOLOGY_TERMS: dict[str, tuple[str, ...]] = {
    "React": ("react", "reactjs"),
    "TypeScript": ("typescript",),
    "Python": ("python",),
    "FastAPI": ("fastapi",),
    "PostgreSQL": ("postgresql", "postgres",),
    "Redis": ("redis",),
    "Docker": ("docker",),
    "AWS": ("aws", "amazon web services"),
    "API": ("api", "apis"),
    "Whisper / speech recognition": ("whisper", "speech-to-text", "transcription"),
    "OpenAI": ("openai", "gpt-4", "gpt-5"),
    "Gemini": ("gemini",),
    "Security": ("security", "cybersecurity", "infosec"),
    "Zoom": ("zoom",),
    "Google Meet": ("google meet",),
    "Microsoft Teams": ("microsoft teams",),
}

TECHNOLOGY_EXPLANATIONS = {
    "React": "User interface library for interactive web screens.",
    "TypeScript": "JavaScript with types to catch interface and data errors earlier.",
    "Python": "General purpose language often used for backend and AI services.",
    "FastAPI": "Python framework for building HTTP and WebSocket APIs.",
    "PostgreSQL": "Relational database for durable structured records.",
    "Redis": "In-memory data store often used for cache, queues, or short-lived state.",
    "Docker": "Packages an application and its runtime into repeatable containers.",
    "AWS": "Cloud platform for running applications and infrastructure.",
    "API": "A defined interface that lets software services exchange data.",
    "Whisper / speech recognition": "Turns spoken audio into text.",
    "OpenAI": "AI model provider for language and reasoning tasks.",
    "Gemini": "AI model provider for language and reasoning tasks.",
    "Security": "Practices and tools for protecting systems, accounts, and data.",
    "Zoom": "Video meeting platform.",
    "Google Meet": "Video meeting platform.",
    "Microsoft Teams": "Video meeting and collaboration platform.",
}

BUSINESS_TERMS: dict[str, tuple[str, ...]] = {
    "Customers": ("customer", "customers", "client", "clients", "ग्राहक"),
    "Revenue and pricing": ("revenue", "pricing", "price", "subscription", "income", "राजस्व", "कीमत"),
    "Market and growth": ("market", "growth", "competitor", "competition", "बाज़ार", "growth"),
    "Product roadmap": ("roadmap", "launch", "milestone", "release", "लॉन्च"),
    "Sales and conversion": ("sales", "conversion", "pipeline", "lead", "बिक्री"),
    "Retention and support": (
        "retention", "churn", "onboarding", "customer support", "technical support",
        "support team", "customer success", "रोक", "सहायता",
    ),
    "Costs and budget": ("cost", "budget", "expense", "margin", "लागत", "बजट"),
    "Risk and compliance": (
        "risk", "compliance", "privacy", "data protection", "regulatory", "जोखिम", "गोपनीयता",
    ),
}


def find_stack_insights(segments: list[Evidence]) -> dict[str, list[dict]]:
    """Group transcript evidence into explainable technology and business concepts."""
    technical: dict[str, list[Evidence]] = {}
    business: dict[str, list[Evidence]] = {}
    for row in segments:
        text = row["text"]
        lowered = text.casefold()
        for topic, variants in TECHNOLOGY_TERMS.items():
            if any(re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", lowered) for term in variants):
                technical.setdefault(topic, []).append(row)
        for topic, variants in BUSINESS_TERMS.items():
            if any(re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", lowered) for term in variants):
                business.setdefault(topic, []).append(row)

    def entries(groups: dict[str, list[Evidence]], explanations: dict[str, str]) -> list[dict]:
        output = []
        for topic, sources in groups.items():
            unique = {source["id"]: source for source in sources}
            rationale = next((source for source in reversed(list(unique.values()))
                              if re.search(r"\b(because|so that|in order to|chosen for|use it for|क्योंकि|के लिए|ताकि)\b",
                                           source["text"], re.I)), None)
            output.append({
                "topic": topic,
                "explanation": explanations.get(topic, "Business topic mentioned in the discussion."),
                "reason": rationale["text"] if rationale else "No reason was stated explicitly in the matching transcript lines.",
                "sources": list(unique.values())[-5:],
            })
        return output

    return {
        "technology": entries(technical, TECHNOLOGY_EXPLANATIONS),
        "business": entries(business, {}),
    }


def qa(state: State):
    query = state.get("question", "").lower()
    if re.search(r"\b(decisions?|decided|approved)\b", query):
        return {"answers": state["decisions"]}
    if re.search(r"\b(tasks?|assigned|action items?)\b", query):
        return {"answers": state["tasks"]}
    stopwords = set("what when where which with from this that about they meeting discussed did said who was the and".split())
    terms = set(re.findall(r"\w+", query)) - stopwords
    scored = [(len(terms.intersection(re.findall(r"\w+", row["text"].lower()))), row)
              for row in state["segments"]]
    return {"answers": [row for score, row in sorted(scored, key=lambda pair: -pair[0]) if score][:5]}


graph = StateGraph(State)
for node in (context, find_decisions, find_tasks, qa):
    graph.add_node(node.__name__, node)
graph.add_edge(START, "context")
graph.add_edge("context", "find_decisions")
graph.add_edge("context", "find_tasks")
graph.add_edge(["find_decisions", "find_tasks"], "qa")
graph.add_edge("qa", END)
analysis = graph.compile()
