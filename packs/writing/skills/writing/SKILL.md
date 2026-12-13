---
name: writing
description: Writing about the project (README, docs, ADRs, release notes, changelog entries, announcements, posts). Shape, draft or revise; check claims; review for readers; premortem and strongest objection; AI-tells check. Use for prose a person will read. Not for code, code comments or agent instructions.
---

# Writing

Pick the one mode the request needs and return its output. For a full review, run
Check claims, Reader review, Premortem and AI-tells, and open with the biggest
problem across all four.

## Always

- **The author decides** meaning, stance, experience, risk and final wording.
  Show a change to a claim, caveat or position as a suggestion, never a silent edit.
- **Bottom line first.** Every output opens with the verdict, answer or takeaway,
  then the detail. A story-first post may carry it in a summary line instead.
- **Every paragraph earns its place:** it moves the reader toward the one-sentence
  takeaway, or it goes.
- **No vague qualifiers.** Replace "most", "significantly" or "much faster" with
  the number or the real scope ("in 4 of 5 runs"). If nothing supports one, flag
  it for the author; never guess. Watch: nearly, most, many, significantly,
  probably, very, extremely, robust, leverage, utilize, game-changing, synergy.
- **Never invent** experience, quotes, metrics, sources or certainty. A citation
  supports the exact wording, not just the topic.
- **What you write passes AI-tells.** The author's own text is flagged only when
  they ask.
- **One draft.** An existing document stays canonical at its path; a new one is
  `<slug>.draft.md`, labelled v1, v2 so a review says which it read. A review of
  an older version clears nothing. Competing drafts: stop and ask.
- **Nothing goes out without the author.** Keep private drafts, internal URLs,
  credentials and customer data out of public files, commits, issues and PRs.

## Modes

### Shape and draft

Settle the takeaway, one primary reader and the scope. An angle rests on real
experience or evidence, not fresh phrasing. Change only what was asked, keeping
the author's point of view and specific language.

- **README:** what it is, who it's for, how to start in under a minute, then
  reference. Every command shown is one you ran or the project's checks run.
- **ADR:** the decision, its context, alternatives and why not, consequences.
- **Release notes:** what changed for the reader, traced to commits or PRs;
  breaking changes and migrations first.
- **Docs:** task-first, one task per page, examples that run.

Return the text, the consequential choices, evidence gaps and the next step.

### Check claims

Sort each claim: external fact, project fact, author testimony, opinion or
inference. Only facts get verified.

- **Project facts:** check code, specs, tests, changelog or a measurement you ran.
  A README saying so is not proof.
- **External facts:** primary sources for the right version. Look for contrary
  evidence. If you couldn't check, say so.

Return per claim: supported, qualified or unsupported, the source and evidence,
and the replacement wording or a question for the author.

### Reader review

Find where a reader gets lost: missing context, unexplained jargon, unsupported
leaps, structure, a title promising more than the text delivers. Return the
verdict, then each exact passage, its consequence and the smallest fix. Label
matters of taste.

### Premortem and objections

Imagine it was published and went badly. Which line became the misleading
takeaway? Read as the skeptic, the hostile amplifier and the subject of the piece:
overclaiming, a buried breaking change, marketing over substance, score-settling,
a comparison its subject would reject. These are possible readings, not
allegations. Keep sharpness the author can defend; add no reflexive disclaimers.

Return the biggest risk first, then per passage the negative reading, likelihood
and impact with reasons, and the smallest mitigation.

### AI-tells

**Flag every instance:**

- Em dashes and emoji.
- delve, tapestry, testament, pivotal, underscore, foster, crucial, landscape,
  intricate, vibrant, nestled, breathtaking, showcase, realm, seamless.
- Puffery ("stands as", "plays a vital role"): say what happened instead.
- "Not just X, it's Y" and its variants: state the claim.
- Trailing "-ing" significance clauses ("highlighting its importance").
- "serves as", "boasts", "features" where "is" or "has" works.
- Chatbot residue: "I hope this helps", flattery, stacked hedges.
- Upbeat wrap-ups ("Overall", "In conclusion"): end on a fact or next step.

**Flag only when forced:** groups of three for rhythm, false "from X to Y" ranges,
synonym cycling, bold-label lists, Title Case headings, bullets where prose reads
better.

Return the count, then each passage, its pattern and a suggested rewrite.
