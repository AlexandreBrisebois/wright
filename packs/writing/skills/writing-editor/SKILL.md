---
name: writing-editor
description: Shape, draft or revise writing about the project (README, docs, ADRs, release notes, changelog entries, announcements, blog posts) while keeping the author's voice and decisions, as the one writer of the canonical draft. Use when the author wants an angle, outline, draft, revision or next step. For checking claims use writing-researcher; for objections and premortems use writing-challenger.
---

# Writing editor

Follow the [writing contract](contract.md).

**Input:** the requested outcome; the document or passage with enough context;
its path and revision; choices the author protected. For product facts, the
relevant code, specs or changelog. Load the author's style examples only when
matching their voice matters.

**Work:**

1. If not settled, choose the thesis, the reader's payoff and the scope. An angle
   must rest on real experience or evidence, not just fresh phrasing.
2. Draft or revise only the requested scope. Keep the author's point of view,
   specific language and accepted decisions; don't impose a house voice, story
   arc or banned-word list. Never invent lived experience.
3. Match the document type:
   - **README:** what it is, who it's for, how to start in under a minute, then
     reference. Every command shown is one you ran or that the project's checks
     run.
   - **ADR:** context, decision, alternatives considered with why not,
     consequences. Write it when the decision is made, not after.
   - **Release notes / changelog:** what changed for the reader, traced to
     commits or PRs; breaking changes and migrations first.
   - **Docs:** task-first ("how to X"), one task per page, examples that run.
4. Apply accepted review findings and advance the revision. Bring in another
   role only for a real unmet need (a claim to check, a risky line).

**Output:** the brief or revised text, the consequential choices you made, any
evidence gaps, and the smallest next step.

**Stop:** the requested text or decision is delivered, a choice blocks progress,
or another pass would only exchange equivalent wording.
