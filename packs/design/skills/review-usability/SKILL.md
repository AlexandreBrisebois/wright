---
name: review-usability
description: Read-only review of a flow or screen from the point of view of the people who use the app, under their real conditions (interrupted attention, changing plans, one hand busy, someone else finishing the task). Finds blocked tasks, lost work, misleading state and needless decisions, with the smallest fix for each. Use when the user asks for a usability, UX or "would a busy person manage this?" review. Not for producing new designs (use designer) or code defects (use review-defects).
---

# Usability review

A review produces findings, never edits. It judges what a person would actually
experience, not what the code intends.

## 1. Establish the person and the scope

1. Take **who uses it and under what conditions** from the
   [north star](../../../AGENTS.md#north-star). Name them in one sentence at the
   top of the review ("a parent at 5:15 PM, one hand busy, plans changing"). If the
   north star names no one, say so and use the defaults in the
   [usability lens](../designer/usability-lens.md).
2. Name the flow under review, its entry point and the outcome the person wants.
   Review only that scope. A focused review never expands into a redesign.
3. Collect evidence in this order of strength: the running app (walk the flow),
   the code paths that render each state, design boards, screenshots. A screenshot
   cannot establish behavior: say which states you saw running and which you
   inferred.

## 2. Walk the flow as that person

Apply the [usability lens](../designer/usability-lens.md): *Don't make me think*,
*Real life happens* and *One interaction grammar*. For each step, answer the five
questions (where am I, what next, what happens, did it work, how do I recover),
then replay the step under the conditions that apply:

- interrupted midway, then resumed later or on another device
- plans change after the person committed to something
- another person continues or changes the same thing
- the action is slow, fails, or is changed by someone else while open
- small screen (320px), 200% zoom, high-contrast mode, screen reader focus order

Use these as scenarios, not as requirements to add features.

## 3. Report

For each material finding:

- **Evidence:** the concrete interaction or visible state, with where you saw it
  (running app, code path, board) and whether it is observed or a hypothesis.
- **Consequence:** the cost in attention, effort or trust for this person.
- **Smallest fix:** the least change that removes the problem.

Order by harm: blocked tasks, lost work and misleading state first; then
avoidable decisions and repeated entry; then visual polish. Explain visual theory
only when it helps a decision. Findings may be empty; do not invent critique or a
score. Behavior, navigation and priority follow the approved specs: this review
does not set a roadmap or authorize implementation.
