import { Link } from "react-router-dom";

const STEPS = [
  {
    n: "01",
    title: "Tell us about your NGO",
    body: "Mission, cause area, state, budget, and org type — a five-minute form, encrypted where it counts.",
  },
  {
    n: "02",
    title: "We search, every day",
    body: "Government feeds like Grants.gov and SAM.gov, plus AI web research — clustered with similar organizations so we search efficiently, not redundantly.",
  },
  {
    n: "03",
    title: "Get ranked matches",
    body: "Each opportunity comes with a fit score and a plain-English rationale, ready to review and apply.",
  },
];

export default function LandingPage() {
  return (
    <div className="landing">
      <section className="landing__hero">
        <p className="page__eyebrow">Phase 1 · Discovery</p>
        <h1 className="landing__headline">
          Find the grants and sponsors already looking for organizations like yours.
        </h1>
        <p className="landing__subhead">
          Butler clusters your NGO with similar organizations, searches government feeds and the
          open web daily, and ranks matches with an AI rationale — so you spend less time hunting
          and more time applying.
        </p>
        <div className="landing__cta-row">
          <Link to="/onboarding" className="btn btn-primary">Get started</Link>
          <a href="#how-it-works" className="landing__link">See how it works ↓</a>
        </div>
      </section>

      <section id="how-it-works" className="landing__steps">
        {STEPS.map((step) => (
          <div className="step-card" key={step.n}>
            <span className="step-card__num">{step.n}</span>
            <h3 className="step-card__title">{step.title}</h3>
            <p className="step-card__body">{step.body}</p>
          </div>
        ))}
      </section>

      <section className="trust-band">
        <h2 className="trust-band__title">Your identity stays yours.</h2>
        <p className="trust-band__body">
          Legal name and address are encrypted at rest. Your EIN is one-way hashed — never stored
          in a form that could be reversed. None of it ever reaches a search engine or an AI
          model; only your mission and cause area do.
        </p>
      </section>

      <section className="cta-band">
        <h2 className="cta-band__title">Ready to see your matches?</h2>
        <Link to="/onboarding" className="btn btn-primary">Get started — it's free</Link>
      </section>
    </div>
  );
}
