# One Piece Agent — Learning Plan

## What We're Building
A ReAct agent that answers complex One Piece questions
by deciding which tools to use, when, and how many times.

## Why From Scratch
- Understand every line of code
- Know why agents loop or get stuck
- Debug when it breaks
- LangChain becomes trivial after this

---

## Phase 1 — Tools (Day 1)
The simplest part. Functions the agent can call.

Tools:
- search_wiki(query)       searches your RAG pipeline
- get_character(name)      character info
- get_arc(name)            arc summary
- get_devil_fruit(name)    devil fruit info

Goal: 4 working tools that wrap your existing _retrieve()

---

## Phase 2 — ReAct Loop (Day 1-2)
The brain of the agent.

Loop:
1. LLM thinks about what to do
2. LLM picks a tool
3. Tool executes
4. Result fed back to LLM
5. Repeat until LLM says FINAL_ANSWER

Concepts learned:
- How LLM decides which tool to call
- How to parse LLM output reliably
- How to feed tool results back to LLM
- How to detect when agent is done

---

## Phase 3 — Prompt Engineering (Day 2)
The most important part of any agent.

ReAct format the LLM follows:

  THOUGHT: I need to find info about Shanks
  ACTION: get_character
  INPUT: Shanks
  OBSERVATION: [results]

  THOUGHT: Now I need Blackbeard
  ACTION: get_character
  INPUT: Blackbeard

  FINAL_ANSWER: Comparing the two...

Concepts learned:
- Why prompt format matters
- How to make LLM follow structure reliably
- How to handle LLM going off-format

---

## Phase 4 — Safety and Limits (Day 2-3)
Production concerns.

- Max steps limit — prevent infinite loops
- Tool call validation — prevent hallucinated tools
- Timeout handling
- Fallback when agent gets confused

---

## Phase 5 — FastAPI Integration (Day 3)
Add agent as new endpoint.

Endpoints:
- POST /agent         full agent run
- POST /agent/stream  stream thoughts + answer live

Goal: Expose agent reasoning steps so you can
see the agent thinking in real time.

---

## Phase 6 — Ionic UI Update (Day 3-4)
Show agent reasoning in the app.

Flow visible to user:
  User: "Compare Yonko fighting styles"
  Thinking...
  Searching: Shanks fighting style
  Searching: Blackbeard powers
  Searching: Luffy Gear 5
  Searching: Buggy abilities
  Analyzing results...
  Answer: [detailed comparison]

---

## Test Questions — Complexity Ladder

Simple — 1 tool call:
- What is Gear 5?
- Who is Shanks?

Medium — 2 to 3 tool calls:
- Compare Zoro and Sanji fighting styles
- What happened in Marineford and why did it matter?

Hard — 4 or more tool calls:
- Compare all 4 Yonko fighting styles
- How did Luffy's Devil Fruit evolve across the series?
- What is the connection between Rocks Pirates and current Yonko?

---

## Files We'll Create

onepiece-rag/
- agent.py          ReAct agent core loop
- tools.py          Tool definitions
- agent_prompt.py   System prompt
- server.py         Add /agent endpoints (existing file)

---

## What You'll Understand After This

- How every production AI agent works under the hood
- Why ChatGPT plugins work the way they do
- How to build agents for ANY domain
- How to debug agent failures
- Foundation for multi-agent systems

---

## Next After Agents

- Multi-agent systems (agents calling other agents)
- Memory systems (agent remembers past conversations)
- Planning agents (think before acting)
- Fine-tuning agents on your data