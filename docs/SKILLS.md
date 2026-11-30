# AI Skills & Agent Tooling Used on Butler

Butler was designed and built with Claude Code. This file records which Claude **skills** (packaged
instruction sets) and agent workflows were used, what each does, and what it was used for here, so
a new developer or agent can reproduce the same workflow. Usage counts are from the Butler working
session transcripts (Aug 10–30, 2026).

None of these are runtime dependencies. The app does not call any skill; they shaped how the
specs, plans and code were produced.

## Skills used in the project

All `superpowers:*` skills come from the **Superpowers** Claude Code plugin
(`claude-plugins-official`, v6.2–6.3).

| Skill | What it does | How it was used on Butler | Times invoked |
|---|---|---|---|
| `superpowers:brainstorming` | Turns an idea into a design through one-at-a-time clarifying questions, comparing approaches, presenting the design in sections for approval, then writing a spec | Designed Phase 1 (discovery engine), then Phase 2 (application compilation), Phase 3 (response monitoring) and the five Phase 4 enhancement specs. Output: everything in `docs/superpowers/specs/` | 3 |
| `superpowers:writing-plans` | Converts an approved spec into a task-by-task TDD implementation plan (exact files, tests, code and commits per task) | Wrote the plans in `docs/superpowers/plans/`: discovery engine, auth & Google connection, fund-application Gathering | 4 |
| `superpowers:subagent-driven-development` | Executes a plan by dispatching a fresh implementer subagent per task, a reviewer per task, fix loops for Critical/Important findings, and a final whole-branch review. Progress is tracked in a ledger under `.superpowers/sdd/` | Built all of Phase 1 and the auth/Google foundation. About 31 general-purpose subagents were spawned. The owner asked for it to stay "efficient in terms of tokens and time", and for the final review to run on Sonnet instead of Opus | 2 |
| `superpowers:using-git-worktrees` | Sets up an isolated git worktree for feature work | Loaded as part of plan execution, but the owner declined worktrees ("Dont do worktrees", later "use branches not worktrees"), so work used ordinary feature branches | 2 |
| `superpowers:finishing-a-development-branch` | Verifies tests, then offers merge / PR / keep / discard options for a finished branch | Used to merge the auth/Google branch into `main` locally after tests passed (93 backend, 3 frontend) | 2 |
| `artifact-design` | Design guidance for polished, non-templated visual output | Loaded for the request to produce "an absolutely modern, smooth, lightweight" UI design guide, which became `DESIGN.md` and the theme in `frontend/src/index.css` | 1 |
| `beui` | Maps UI intent to the right animated React components from the beUI (`@beui`) shadcn registry, rather than inventing custom widgets | Installed in-repo at `.agents/skills/beui/` (pinned in `skills-lock.json`, source `starc007/ui-components`). Used for frontend components such as the dot-matrix loader. Its `evals.json` holds trigger tests for the skill itself | Installed; used via the beUI registry |

## Related agent workflows (not skills)

- **Subagents.** The `general-purpose` agent type, dispatched by subagent-driven development as
  implementers and reviewers.
- **Interactive questions.** Design decisions were gathered with one-question-at-a-time prompts
  during brainstorming (33 in the build session).
- **Task tracking.** Claude's built-in task list tracked plan tasks as they ran.
- **Frontend inspiration.** Reference component galleries (beautiful-ui, Aceternity UI, RareUI, beUI)
  were saved for styling work. Per the owner's notes: <https://beautiful-ui-five.vercel.app/>,
  <https://ui.aceternity.com/components>, <https://www.rareui.com/components>,
  <https://beui.dev/components/motion>.

## Where the artifacts live

| Artifact | Location |
|---|---|
| Specs from brainstorming | `docs/superpowers/specs/` |
| Plans from writing-plans | `docs/superpowers/plans/` |
| SDD progress ledger (temporary; deleted after each plan finished) | `.superpowers/sdd/` (git-ignored) |
| beUI skill and lock file | `.agents/skills/beui/`, `skills-lock.json` |
| Design system | `DESIGN.md`, `frontend/src/index.css` |

## Reproducing the workflow

1. Install the Superpowers plugin in Claude Code.
2. For a new feature: `superpowers:brainstorming` → spec in `docs/superpowers/specs/`.
3. `superpowers:writing-plans` → plan in `docs/superpowers/plans/`.
4. `superpowers:subagent-driven-development` to execute the plan on a feature branch (project
   preference: branches, not worktrees).
5. `superpowers:finishing-a-development-branch` to merge once tests pass.

Project conventions that apply throughout are in [CLAUDE.md](../CLAUDE.md).
