# Butler — Vision

_Written 2026-11-29 from the project owner's own words in the Butler working sessions
(Aug 10–30, 2026) plus the specs and plans in this repo. Sections are labelled by provenance:
**Stated** = said by the project owner, **Derived** = follows directly from what they decided,
**Proposed** = new ideas offered for consideration, not yet agreed._

## 1. The vision in one paragraph

**Stated.** Butler is "an AI powered agentic automation platform to help NGOs and non-profits
automatically find qualifying corporate and government sponsors, funds and government grants to
apply to, **and automate the application process and monitoring for responses**."

Put simply: an NGO describes itself once and connects its documents. Butler keeps looking for
money it qualifies for, prepares the applications from the NGO's own information, asks for
anything missing, gets the NGO's approval, submits, and keeps watch for the answer — so a small
team spends its time on its mission, not on chasing funding.

## 2. The problem it addresses

**Derived** (the owner never wrote a problem statement; this is inferred from what was built):

- Small NGOs lack the staff to continuously search Grants.gov, SAM.gov, corporate CSR programs and
  the open web for opportunities, so they miss funding they would qualify for.
- Each application re-asks for the same facts and documents (EIN, mission, budgets, letters), and
  every funder formats and submits differently (email vs. portals).
- After submitting, replies get lost in an inbox, and follow-ups or re-applications slip.
- NGOs hold sensitive data (legal identity, finances, beneficiaries) and can't casually paste it
  into AI tools — which is exactly why generic AI assistants are a poor fit.

## 3. The end-to-end experience we are building

**Stated** (the owner's own flow, in order):

1. **Sign up and describe the NGO.** Email/password, or Google login. Google is *optional* at
   onboarding and only *required* when applying (Drive for documents, Gmail for sending and
   monitoring).
2. **Discover.** Butler continuously refreshes a ranked list of grants and sponsors from public
   government feeds and an AI web-research agent, with a match score, the reason, source labels
   (government / corporate / individual) and where each came from.
3. **Select and apply.** The NGO picks several matches on the dashboard and presses Apply.
4. **Gather.** For each one, Butler re-reads the funder's page, extracts requirements, deadlines,
   criteria and steps, supplements with web search, and checks what the NGO's Drive and profile
   already provide.
5. **Ask for what's missing.** If a document or fact is missing, the NGO is notified and can
   upload a file, pick one from Drive, or type it in. Compilation resumes automatically.
6. **Compile.** Narrative answers and documents (PDF/DOCX) are drafted. The NGO can see
   progress — how many applications are compiled or in progress, and which Drive files were used.
7. **Review together.** When every selected application is ready, the NGO reviews them as a batch
   (rich-text editing, a preview of which document answers which requirement), gives feedback, and
   approves.
8. **Submit.** Butler sends the email, or for web-portal funders the NGO fills the form
   themselves with the compiled data beside them. (Watching the NGO fill portals via browser
   automation is a later enhancement; the owner chose "user fills it themselves" as the default.)
9. **Track and monitor.** Submitted applications go on a tracker. Butler watches the inbox —
   *only* for mail from that funder's address or domain — summarises replies and suggests a next
   step (reapply with changes, proceed, nothing needed). **The NGO always decides**; Butler never
   replies on its own.
10. **Learn.** Over time Butler adapts to each NGO's preferences and writing style, from
    automatic inference plus manual overrides (planned, Phase 4).

## 4. Principles the owner has set

**Stated**, and treated as non-negotiable unless the owner says otherwise:

1. **Privacy first.** "Data security and privacy is paramount." Sensitive NGO information is never
   sent to an LLM or web search in raw form — only anonymised, hashed or encoded versions, "unless
   absolutely necessary." In practice: identity data is encrypted and separate; LLMs see only a
   bucketed matching profile; identity facts reach documents through `{{placeholders}}` filled in
   by deterministic, non-AI code. Even the EIN was made reversible *only* inside that final
   substitution step, so users never have to re-type it.
2. **The user stays in control.** Nothing is submitted without review and approval; replies are
   suggestions, not actions; users fill portals themselves by default; missing info is requested,
   never guessed or invented.
3. **Cost-aware, free-first.** Start on free tiers (OpenRouter/Groq/NVIDIA NIM, Tavily/Brave,
   Supabase) behind swappable provider interfaces, and add paid providers later. Avoid wasted
   work: don't re-parse unchanged pages, share research across similar NGOs, and only research
   categories that actually have NGOs signed up.
4. **Simple before clever.** Keyword Drive search before semantic search; daily polling before
   push; in-app notifications before email; manual portal entry before automation; local
   development before cloud hosting.
5. **Phased delivery with separate specs.** Discovery → Application → Monitoring → Enhancements,
   each with its own spec so it can be revised independently. The owner wants to review all specs
   together before building them.
6. **Reliable under failure.** One NGO's or one application's failure never blocks the rest, and
   failures are surfaced, not swallowed.

## 5. Phases

| Phase | What it delivers | State |
|---|---|---|
| 1 Discovery | Ranked, continuously refreshed matches from Grants.gov, SAM.gov and AI research | Built |
| Foundation | Supabase Auth, Google login, encrypted Drive/Gmail connection | Built |
| 2 Application | Apply → Gather → Compile → Review → Submit → Tracker | Specified; Gathering plan written |
| 3 Monitoring | Scoped inbox watch, reply summaries, suggested next steps | Specified |
| 4 Enhancements | Drive semantic search, ZIP upload, email notifications, preference memory, portal automation | Specified, deferred |

Detail: [STATUS.md](STATUS.md).

## 6. What "success" looks like

**Proposed** — the owner hasn't defined metrics yet; these follow from the vision and are worth
confirming:

- An NGO goes from sign-up to a reviewed, submission-ready application in well under a day, with
  most of the content assembled from its own documents.
- Matches feel relevant: NGOs act on a large share of what Butler surfaces, and rarely dismiss a
  match as plainly ineligible.
- Zero identity-data leaks to an LLM or search provider (enforced by tests today).
- Fewer missed deadlines and unanswered funder replies.
- Free-tier cost per NGO stays low enough to run for a long time without a paid plan.
- Ultimately: funding won by NGOs using Butler (the number that matters, and the hardest to
  attribute).

## 7. Where this idea can expand

**Proposed.** None of this has been agreed or specified; it's a map of options. The core of Butler
is a reusable pattern — *discover opportunities → gather requirements → fill them from the
user's own private data without exposing it → get approval → submit → monitor replies* — and that
pattern applies well beyond NGO grants.

### 7.1 Deeper along the NGO funding journey

- **More funding sources.** Private and family foundations (using IRS Form 990 data to see who
  funds similar organisations and how much), corporate CSR and employee-giving programs, state and
  local government, and international funders (EU, UK, multilaterals); contests and awards;
  in-kind donations and event sponsorships; crowdfunding and individual-donor campaigns.
- **Readiness checks.** Detect blockers *before* applying: SAM.gov/UEI and Grants.gov
  registration, audit or financial-statement requirements, board-approval needs, matching-fund
  rules.
- **Deadline and pipeline management.** A calendar and pipeline board (prospect → applying →
  submitted → awarded/declined), reminders, and capacity planning across simultaneous deadlines.
- **After the award.** Grant reporting and compliance calendars, outcome and impact reports drafted
  from the NGO's data, renewal and reapplication prompts, and a funder relationship log.
- **Reusable knowledge base.** A library of approved boilerplate, budgets, logic models,
  letters of support and past successful answers (the preference-memory idea, extended into a
  full answer bank).
- **Learning from outcomes.** Track wins and losses, ask funders for feedback, and use it to
  improve match scoring and drafts, per NGO and (with consent, anonymised) across NGOs.
- **Partnerships and consortia.** Find co-applicants, fiscal sponsors, and collaborators for grants
  that require partners.

### 7.2 Other kinds of applicants (same engine, different data feeds)

- **Universities, labs and individual researchers:** research grants (NSF, NIH, foundations),
  fellowships, internal funding.
- **Startups and small businesses:** SBIR/STTR, SBA programs, accelerators, government
  procurement and contracting.
- **Schools, community groups, faith organisations, municipalities and tribes:** education,
  public-safety and community-development grants.
- **Artists, journalists and creators:** arts and media grants, residencies, fellowships.
- **Social enterprises and B-corps:** a mix of grants, impact investment and CSR partnerships.

### 7.3 Other "apply and monitor" workflows

The same pipeline — requirements extraction, private-data-safe form filling, human approval,
submission, reply monitoring — fits anything document-heavy and deadline-driven: RFP and tender
responses, scholarship and fellowship applications, permits and licences, certifications and
compliance filings, insurance and benefits paperwork. Each would need its own source feeds and
templates, but not a new architecture.

### 7.4 Product and platform

- **Teams and roles:** multiple users per NGO, approval chains, a board-review mode, comments.
- **For grant writers and consultancies:** a multi-client workspace so professionals can run many
  NGOs from one account — a likely earlier, higher-value customer than single NGOs.
- **For funders:** a funder-side view that receives cleaner, complete applications, and gives
  Butler a distribution channel.
- **Integrations:** CRM and donor tools (Salesforce Nonprofit Cloud, Bloomerang, Airtable), accounting
  (QuickBooks), Microsoft 365 and Dropbox as additional document sources, calendar sync, Slack.
- **Delivery:** mobile notifications, an API, and white-labelling.
- **Local-first and private by construction:** a self-hosted or on-device-LLM option for
  organisations with strict data rules — a natural extension of the privacy-first principle and a
  differentiator against general AI assistants.

### 7.5 Intelligence and automation

- **Real embedding models and stronger matching;** eligibility pre-screening from full funder
  guidelines.
- **Autonomous-but-supervised agents:** browser-assisted portal filling the user watches (already
  planned), funder-question answering during review, draft replies to funder emails the user
  approves.
- **Success prediction and funder analytics:** likelihood-to-win, typical award size, and
  "funders who fund NGOs like yours."
- **Cross-NGO learning,** anonymised and opt-in.

### 7.6 Business model options

**Proposed** — none discussed so far:

- Free tier for discovery, paid for compilation/submission/monitoring.
- Per-seat plans for NGOs and per-client plans for consultants.
- A success fee on awarded grants (aligned incentives, but regulated or discouraged by some
  funders and professional bodies — check before adopting).
- A sponsored or partner model for funders and corporates seeking qualified applicants.

## 8. Risks and open questions

- **Accuracy and trust:** AI drafts can state things that aren't true. Applications carry legal and
  reputational weight, so human review isn't optional and claims should be traceable to the NGO's
  own documents.
- **Funder rules:** some portals and funders restrict automation or AI-generated content; this
  needs a policy before portal automation ships.
- **Google verification:** the Drive-read and Gmail-modify scopes are restricted and require Google
  app verification before real users beyond test accounts can sign in.
- **Token handling:** Google tokens expire in about an hour and there is no refresh flow yet
  ([STATUS.md](STATUS.md#known-gaps-and-risks)).
- **Equity:** the smallest NGOs are the target; pricing and free-tier limits should keep them
  served, not just the well-resourced.
- **Open product questions:** Who is the first real user? Is the first paid customer a single NGO or
  a grant consultant? What is the target jurisdiction beyond the US? How should "win" be
  measured and attributed?

## 9. Suggested next steps

1. Execute the Phase 2 Gathering plan, and fix Google token refresh before anything depends on
   Drive.
2. Write the Compiling and Applying plans.
3. Pick one real NGO (or consultant) as a design partner as soon as Compiling works end to end.
4. Decide the first expansion bet from §7 only after Phase 2 has real usage.

## Provenance

Derived from the owner's messages in the Butler setup/build session ("Lets setup a fresh
project here", Aug 10–30, 2026), the Phase 1–4 specs and plans in `docs/superpowers/`, and the
current code. §7, §6 and §8 are proposals by the assistant and are marked as such.
