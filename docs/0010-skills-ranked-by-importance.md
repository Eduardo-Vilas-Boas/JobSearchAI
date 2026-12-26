# 0010 — Hard and soft skills ranked by importance, no evidence quotes

Revises 0008, topic 1 (the fields extracted) and 0009, topic 4 (evidence highlighted on the
job page).

## 1. Which fields are extracted

**Intention:** describe each role by the skills it asks for and how much each one matters,
rather than by a fixed required / nice-to-have split.

**Spec changes:**
- Seven fields instead of nine. Removed: leadership (technical lead, team manager), minimum
  years of experience, required skills and nice-to-have skills. Added: hard skills
  (technologies, tools, methods, domain knowledge) and soft skills (personal and
  interpersonal qualities, e.g. communication, ownership).
- Both skill lists are ordered most important first. The model and the annotator follow the
  same rule, written in both field descriptions: required skills come before those that are
  only an advantage; among those, the ones the posting stresses most (named in the title or
  summary, repeated, more years asked) come first, the rest in the posting's order.
- On the annotation page, reordering a skill list counts as a correction, so the field shows
  its previous value.

**Findings:**
- One posting, a helpdesk engineer, extracted live with Haiku. Anthropic accepted the new
  schema. The model returned 12 hard skills and 5 soft skills, in an order that looks
  plausible, but some "hard skills" are tasks rather than skills ("Laptop enrollment",
  "Email distribution lists"), and "Documentation" was listed as a soft skill. One posting
  says nothing about accuracy.

**Decisions:**
- The fields to remove and add are the user's call.
- The scoring still treats each skill list as a set (F1), so the order isn't measured yet.

**Open questions:**
- How to score the order: a rank-aware measure, or a second number next to F1.
- Soft skills have no standard names ("Ownership", "Accountability", "Takes initiative"), so
  exact matching will mark many near-synonyms wrong. Skill aliases were ruled out in 0008.
- How fine-grained a hard skill should be ("JumpCloud" and "JumpCloud Workflows").

## 2. No evidence quotes

**Spec changes:**
- The model no longer quotes the words behind each field, and annotations no longer hold
  quotes. The job page shows the posting's text without highlights.

**Decisions:**
- The user's call.
- Changing the schema changes the prompt version, so the background worker extracts every
  posting not annotated again. No annotations existed yet, so none had to be converted.
