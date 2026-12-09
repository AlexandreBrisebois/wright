# Writing contract

Shared by `writing-editor`, `writing-researcher` and `writing-challenger`.

## Authority and scope

The author decides wording and how much editorial risk to accept. The project's
north star and approved specs decide what is true about the product. Name the
outcome, the audience and the stopping point; ask only the question that would
change the work. Stop when the outcome is met, when a decision or evidence gap
needs the author, or when another pass would only swap equivalent wording.

## One canonical draft

- Only the editor changes the draft. Reviewers propose changes separately and
  never edit the body.
- An existing document stays canonical at its path (README.md, docs/…, the
  release notes file). A new draft is `<slug>.draft.md` until the author places it.
- If two competing drafts exist and the canonical one is unclear, stop editing
  and ask.

## Reviews are tied to a revision

Every review names the revision it read: the git blob or commit, or an explicit
`r1`, `r2` the editor advances on every body edit. Outcomes:

- `ready`: the stated scope is satisfied on that exact revision.
- `revise`: concrete changes are proposed.
- `blocked`: missing evidence, access or a decision.
- `not-needed`: deliberately skipped, with a reason. Not a pass.

Only `ready` on the current revision is clearance. Any body edit makes earlier
reviews stale. A file existing is never clearance.

## Evidence

- Separate external facts, project facts (code, specs, changelog, measurements),
  the author's recollections, opinions and inferences.
- Never invent experience, quotes, metrics, benchmarks, sources or certainty.
  A citation must support the exact wording, not just the topic.
- Claims about the product must match the code and the approved specs; claims
  about a release must match its commits, PRs or changelog. "Faster" needs a
  measurement; otherwise say what changed, not how much better it is.
- If a tool or source was unavailable, say so. Never imply a check ran.

## Privacy and publishing

Keep private drafts, personal context, credentials, internal URLs and customer
data out of public files, fixtures, commits, issues and PRs. Reading private
material is not permission to publish it. Ready never authorizes publishing,
sending, uploading, merging or deploying: those need the author's normal
authorization.
