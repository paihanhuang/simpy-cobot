---
name: feedback_plan_first
description: User requires a complete plan with review agent critique before any implementation — never write code without approved plan
type: feedback
---

Never implement without an approved plan. Every plan must include: assumptions, design decisions, phase-based implementation, and QA plan.

**Why:** User wants to evaluate and approve the full approach before any code is written. Prevents wasted effort and ensures alignment on design before buildout.

**How to apply:**
1. Draft a complete plan (assumptions, design decisions, phases, QA).
2. Spawn an independent review agent with the plan and `.claude/review-agent.md` instructions.
3. Review agent critiques for scalability, maintainability, and rigor — operates in its own context.
4. Address all valid critiques and revise the plan. Re-review if changes are substantial.
5. Only after critiques are resolved, present the final plan to the user.
6. Wait for explicit user approval before writing any code.
