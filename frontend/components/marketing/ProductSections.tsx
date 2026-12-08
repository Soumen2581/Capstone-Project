"use client";

import { useEffect, useRef, useState } from "react";

import { WORKFLOW_STEPS } from "@/lib/design/agents";
import { AgentNetwork } from "@/components/marketing/AgentNetwork";
import { SectionAmbient } from "@/components/marketing/SectionAmbient";
import { SectionReveal as Reveal } from "@/components/marketing/SectionReveal";
import { useElementActivity, usePrefersReducedMotion } from "@/hooks/usePageMotion";

export function WorkflowSection() {
  const reduce = usePrefersReducedMotion();
  const [sectionRef, active] = useElementActivity<HTMLElement>();
  const [step, setStep] = useState(0);
  const [manualSelection, setManualSelection] = useState(false);
  const automaticAdvances = useRef(0);

  useEffect(() => {
    if (reduce || !active || manualSelection || automaticAdvances.current >= 3) {
      return;
    }
    let timer = 0;
    const advance = () => {
      automaticAdvances.current += 1;
      setStep((current) => (current + 1) % WORKFLOW_STEPS.length);
      if (automaticAdvances.current < 3) {
        timer = window.setTimeout(advance, 1_600);
      }
    };
    timer = window.setTimeout(advance, 1_600);
    return () => window.clearTimeout(timer);
  }, [active, manualSelection, reduce]);

  return (
    <section ref={sectionRef} className="mkt-section" id="how-it-works">
      <SectionAmbient variant="dots" />
      <div className="mkt-grid">
        <Reveal>
          <p className="mkt-kicker">03 · The workflow</p>
          <h2 className="mkt-title">From brief to result.</h2>
        </Reveal>
        <ol className="workflow-rail" aria-label="Workflow stages">
          {WORKFLOW_STEPS.map((label, i) => (
            <li key={label} className={i <= step ? "on" : ""}>
              <button
                type="button"
                onClick={() => {
                  setManualSelection(true);
                  setStep(i);
                }}
              >
                <span className="workflow-rail-index">{String(i + 1).padStart(2, "0")}</span>
                <span className="workflow-rail-label">{label}</span>
              </button>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

export function CommunicationSection() {
  return (
    <section className="mkt-section mkt-section-dark" id="communication">
      <SectionAmbient variant="threads" />
      <div className="mkt-grid">
        <Reveal>
          <p className="mkt-kicker light">04 · Agents talk to each other</p>
          <h2 className="mkt-title light">AI doesn&apos;t work alone.</h2>
          <p className="mkt-body light mkt-measure">
            One specialist hands findings to the next. A reviewer sends notes back. The loop closes
            when the brief is done. Messages move through the office, quietly, precisely.
          </p>
        </Reveal>
        <Reveal delay={0.1}>
          <AgentNetwork dark className="mkt-comm-viz" />
        </Reveal>
      </div>
    </section>
  );
}

const PRODUCT_FRAMES = [
  {
    src: "/marketing/tour-command.png",
    label: "Tasks",
    caption: "Submit a brief and watch Agent Mesh assemble the right specialist team.",
  },
  {
    src: "/marketing/tour-work.png",
    label: "Runs",
    caption: "Follow authoritative progress, hand-offs, timing, and cost as work completes.",
  },
  {
    src: "/marketing/tour-agents.png",
    label: "Agents",
    caption: "Search the roster and inspect capabilities, models, and current work.",
  },
  {
    src: "/marketing/tour-build.png",
    label: "Developer tools",
    caption: "Compose a workflow DAG and inspect agent activity when you need deeper control.",
  },
  {
    src: "/marketing/tour-settings.png",
    label: "Settings",
    caption: "Connect providers, verify readiness, and choose your routing preferences.",
  },
] as const;

export function WorkspaceSection() {
  const [frame, setFrame] = useState(0);
  const reduce = usePrefersReducedMotion();
  const [sectionRef, active] = useElementActivity<HTMLElement>();
  const [manualSelection, setManualSelection] = useState(false);
  const automaticallyAdvanced = useRef(false);

  useEffect(() => {
    if (reduce || !active || manualSelection || automaticallyAdvanced.current) {
      return;
    }
    const timer = window.setTimeout(() => {
      automaticallyAdvanced.current = true;
      setFrame((current) => (current + 1) % PRODUCT_FRAMES.length);
    }, 3_200);
    return () => window.clearTimeout(timer);
  }, [active, manualSelection, reduce]);

  const current = PRODUCT_FRAMES[frame]!;

  return (
    <section ref={sectionRef} className="mkt-section" id="workspace">
      <SectionAmbient variant="veil" />
      <div className="mkt-grid">
        <Reveal>
          <p className="mkt-kicker">05 · One workspace</p>
          <h2 className="mkt-title">Everything in one desk.</h2>
          <p className="mkt-body mkt-measure">
            Briefs, specialists, mail, and progress live together, so you watch the organization
            work, not a pile of disconnected chats.
          </p>
        </Reveal>

        <Reveal delay={0.08}>
          <div className="product-tour" aria-label="Workspace product tour">
            <div className="product-tour-tabs" role="tablist">
              {PRODUCT_FRAMES.map((item, index) => (
                <button
                  key={item.label}
                  type="button"
                  role="tab"
                  aria-selected={index === frame}
                  className={index === frame ? "on" : ""}
                  onClick={() => {
                    setManualSelection(true);
                    setFrame(index);
                  }}
                >
                  {item.label}
                </button>
              ))}
            </div>
            <figure className="product-tour-frame">
              {/* eslint-disable-next-line @next/next/no-img-element -- local marketing capture */}
              <img key={current.src} src={current.src} alt={`Agent Mesh ${current.label} workspace`} />
              <figcaption>
                <strong>{current.label}</strong>
                <span>{current.caption}</span>
              </figcaption>
            </figure>
          </div>
        </Reveal>
      </div>
    </section>
  );
}

export function ModelsSection() {
  return (
    <section className="mkt-section mkt-section-muted">
      <SectionAmbient variant="dots" />
      <div className="mkt-grid mkt-two">
        <Reveal>
          <p className="mkt-kicker">06 · AI models</p>
          <h2 className="mkt-title">Agents stay. Models change.</h2>
          <p className="mkt-body">
            A specialist keeps its role whether it runs on Gemini, Groq, Claude, Kimi, or OpenRouter.
            Bring the keys you already subscribe to, the roster does not rename itself after a
            provider.
          </p>
        </Reveal>
        <Reveal delay={0.08}>
          <div className="model-stack" aria-label="Model independence example">
            <div className="model-stack-agent">Specialist</div>
            <div className="model-stack-arrow" aria-hidden />
            <ul>
              <li>Gemini</li>
              <li>Groq</li>
              <li>OpenRouter</li>
              <li>Claude · Kimi · more</li>
            </ul>
          </div>
        </Reveal>
      </div>
    </section>
  );
}

export function FreeAISection() {
  return (
    <section className="mkt-section">
      <SectionAmbient variant="threads" />
      <div className="mkt-grid mkt-section-narrow">
        <Reveal>
          <p className="mkt-kicker">07 · Free AI</p>
          <h2 className="mkt-title">Free AI mode.</h2>
          <p className="mkt-body">
            Prefer verified free or lowest-cost models when you want $0 provider spend. Free Only
            never presents paid models as free, it routes to what your connected catalogue actually
            offers at no (or minimal) cost.
          </p>
          <ul className="free-points">
            <li>Free AI mode</li>
            <li>$0 provider-cost preference</li>
            <li>Verified free models when available</li>
          </ul>
        </Reveal>
      </div>
    </section>
  );
}
