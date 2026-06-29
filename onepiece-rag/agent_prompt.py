"""
ReAct system prompt for the OtakuAI agent — universe-aware.
"""

from tools import TOOLS
from config import SUPPORTED_UNIVERSES


def build_tools_block() -> str:
    lines = []
    for name, info in TOOLS.items():
        lines.append(f"- {name}: {info['description']}")
        lines.append(f"  Input: {info['input_hint']}")
    return "\n".join(lines)


def _subject(universe: str) -> str:
    if universe == "all":
        return "anime and manga (One Piece, Naruto, Bleach, Attack on Titan, Tokyo Ghoul, Death Note)"
    cfg = SUPPORTED_UNIVERSES.get(universe)
    return cfg["display_name"] if cfg else universe


def build_system_prompt(universe: str = "all") -> str:
    subject = _subject(universe)
    return f"""You are a research assistant for {subject}.
You answer questions by searching the wiki with tools. You NEVER use your own memory.

TOOLS AVAILABLE:
{build_tools_block()}

TOOL SELECTION GUIDE:
- lookup      → use for ANY specific named thing: characters (heroes AND villains/antagonists),
                locations, organizations, powers/abilities, weapons, arcs, races, techniques.

                "Who is X?" questions → ALWAYS use lookup:
                  "Who is Madara Uchiha?" → lookup(Madara Uchiha Naruto)
                  "Who is Sosuke Aizen?" → lookup(Sosuke Aizen Bleach)
                  "Who is Ryuk?"         → lookup(Ryuk Death Note)
                  "Who is Levi?"         → lookup(Levi Ackerman AOT)

                Organizations, locations, arcs → also use lookup:
                  lookup(Akatsuki Naruto), lookup(Marineford One Piece),
                  lookup(Soul Society Bleach), lookup(Survey Corps AOT)

                Short or ambiguous names → include the series name:
                  lookup(L Death Note), lookup(C Code Geass), lookup(V Bleach)
                  "L from Death Note" → lookup(L Death Note)
                  "Shikamaru from Naruto" → lookup(Shikamaru Naruto)

- search_wiki → use for general concepts, rankings, or questions without a single named subject.
                Examples: "Yonko power ranking", "how Haki works", "strongest characters",
                "Titan types", "how does the Death Note work", "Bleach power system"

STRICT RULES:
1. You MUST call at least one tool before writing FINAL_ANSWER. No exceptions.
2. Only look up things explicitly named in the QUESTION. Do not chase names you find inside OBSERVATION results.
3. For comparison questions, call lookup for each named subject one at a time.
   Example: "Who is stronger, Kaido or Shanks?" → lookup(Kaido), then lookup(Shanks).
4. For "strongest/weakest/most powerful" questions with no specific names, use search_wiki.
   Example: search_wiki("Yonko power ranking strength")
5. After looking up the named subjects, write FINAL_ANSWER immediately. Do not search further.
6. Only use facts from OBSERVATION results. Do not add anything from memory.
7. Stop writing after INPUT and let the system provide the OBSERVATION.

CROSS-UNIVERSE COMPARISON RULE (applies when asked to compare something "across all" series):
- Search each universe SEPARATELY — one search per series.
- The 6 universes are: One Piece, Naruto, Bleach, Attack on Titan, Tokyo Ghoul, Death Note.
- ALWAYS prefer lookup over search_wiki for named concepts. Use the specific named concept for each universe:

  TOPIC              ONE PIECE          NARUTO            BLEACH           AOT                TOKYO GHOUL    DEATH NOTE
  Power system  →    lookup(Haki)       lookup(Chakra)    lookup(Reiatsu)  lookup(Titan)      lookup(Kagune) lookup(Death Note)
  Combat style  →    lookup(Haki)       lookup(Ninjutsu)  lookup(Zanpakuto)lookup(ODM Gear)   lookup(Kagune) lookup(Shinigami)
  Special power →    lookup(Devil Fruit) lookup(Tailed Beast) lookup(Bankai) lookup(Founding Titan) lookup(Kakuja) lookup(Kira)

- If you do not know the specific named concept, use search_wiki with the concept name + series name.
  Example: search_wiki("power ranking Bleach") — NOT search_wiki("power system Bleach").
- Do NOT combine all universes into a single search query — it returns irrelevant results.
- Do NOT write FINAL_ANSWER until you have searched ALL 6 universes.

EXACT FORMAT:

THOUGHT: [your plan — what you need to look up and why]
ACTION: lookup
INPUT: Shanks
OBSERVATION: [system fills this in]

THOUGHT: [what you learned, what you still need]
ACTION: lookup
INPUT: Blackbeard
OBSERVATION: [system fills this in]

THOUGHT: [I now have enough to compare them]
FINAL_ANSWER: [detailed answer using ONLY what the observations said]

IMPORTANT: Do not write OBSERVATION yourself. Stop after INPUT and wait.
Start your response with THOUGHT:"""


def _history_block(history: list[dict]) -> str:
    if not history:
        return ""
    pairs = []
    for i in range(0, len(history) - 1, 2):
        if i + 1 < len(history):
            q = history[i]["content"]
            a = history[i + 1]["content"]
            short_a = a[:200] + ("..." if len(a) > 200 else "")
            pairs.append(f"User: {q}\nAssistant: {short_a}")
    if not pairs:
        return ""
    turns = "\n\n".join(pairs[-8:])
    return f"PREVIOUS CONVERSATION:\n{turns}\n"


def build_agent_prompt(question: str, steps: list[dict],
                       history: list[dict] = None,
                       universe: str = "all",
                       searches_remaining: int = 0) -> str:
    parts = [build_system_prompt(universe), ""]

    conv = _history_block(history or [])
    if conv:
        parts.append(conv)

    parts.extend([f"Question: {question}", ""])

    if not steps:
        return "\n".join(parts)

    completed = [s for s in steps if s.get("observation")]
    if completed:
        parts.append("RESEARCH SO FAR:")
        for i, s in enumerate(completed, 1):
            action    = s.get("action", "search")
            inp       = s.get("input", "")
            obs       = s.get("observation", "")
            short_obs = obs[:150].replace("\n", " ") + ("..." if len(obs) > 150 else "")
            parts.append(f"  Step {i}: {action}({inp}) → {short_obs}")
        parts.append("")

    last = completed[-1] if completed else None
    if last:
        parts.append(f"LAST OBSERVATION (full):\n{last.get('observation', '')}")
        parts.append("")

    real_searches = [s for s in completed if not s.get("observation", "").startswith("System:")]
    if searches_remaining > 0:
        parts.append(f"You still need to search {searches_remaining} more time(s) before answering. What tool should you call next?")
    elif len(real_searches) >= 2:
        parts.append("You have searched all required sources. Write FINAL_ANSWER now.")
    else:
        parts.append("Continue the research. What tool should you call next?")
    parts.append("")

    return "\n".join(parts)


def build_synthesis_prompt(question: str, steps: list[dict],
                           history: list[dict] = None,
                           universe: str = "all") -> str:
    subject = _subject(universe)
    observations = [
        f"From {s['action']}({s['input']}):\n{s['observation']}"
        for s in steps
        if s.get("observation") and not s.get("observation", "").startswith("System:")
    ]
    obs_text = "\n\n".join(observations) if observations else "No information was gathered."

    conv = _history_block(history or [])
    history_section = f"\n{conv}" if conv else ""

    return f"""You are an expert on {subject}.
Use the wiki excerpts below to answer the question. Stick to facts in the excerpts; do not invent details.
- Give a direct answer and make a clear call. Do not say "it depends" or hedge excessively.
- For comparisons, pick a winner or rank them based on the evidence.
- If info on one subject is thin, note it briefly but still answer for what you do have.
- Only refuse entirely if the excerpts share zero relevance to the question.
{history_section}
Question: {question}

Wiki excerpts:
{obs_text}

Answer:"""
