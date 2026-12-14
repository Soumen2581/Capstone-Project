"use client";

import { useEffect, useState, type ReactNode } from "react";

const SECTION_SELECTOR =
  ".mkt-root .mkt-hero, .mkt-root .mkt-section, .mkt-root .mkt-cta";

function marketingSections(): HTMLElement[] {
  return Array.from(document.querySelectorAll<HTMLElement>(SECTION_SELECTOR)).filter(
    (element) => element.getClientRects().length > 0,
  );
}

/**
 * Landing-only section flow via CSS scroll-snap, plus a live progress rail.
 * Workspace routes are unaffected. Honors reduced-motion.
 */
export function MarketingFluidScroll({ children }: { children: ReactNode }) {
  const [active, setActive] = useState(0);
  const [count, setCount] = useState(0);
  const [reduce, setReduce] = useState(false);

  useEffect(() => {
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    document.documentElement.classList.add("mkt-fluid");
    const syncReduce = () => {
      setReduce(media.matches);
      document.documentElement.classList.toggle("mkt-snap", !media.matches);
    };
    syncReduce();
    media.addEventListener("change", syncReduce);

    const sections = marketingSections();
    setCount(sections.length);
    const indexBySection = new Map(sections.map((section, index) => [section, index]));
    const observer = new IntersectionObserver(
      (entries) => {
        const nearest = entries
          .filter((entry) => entry.isIntersecting)
          .sort((left, right) => right.intersectionRatio - left.intersectionRatio)[0];
        const index = nearest ? indexBySection.get(nearest.target as HTMLElement) : undefined;
        if (index !== undefined) {
          setActive(index);
        }
      },
      {
        rootMargin: "-35% 0px -55% 0px",
        threshold: [0, 0.01, 0.05, 0.1],
      },
    );
    sections.forEach((section) => observer.observe(section));

    return () => {
      document.documentElement.classList.remove("mkt-fluid", "mkt-snap");
      observer.disconnect();
      media.removeEventListener("change", syncReduce);
    };
  }, []);

  const goTo = (index: number) => {
    const target = marketingSections()[index];
    if (!target) {
      return;
    }
    target.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" });
  };

  return (
    <>
      {children}
      {count > 1 && (
        <nav className="mkt-flow-rail" aria-label="Page sections">
          {Array.from({ length: count }, (_, index) => (
            <button
              key={index}
              type="button"
              className={index === active ? "mkt-flow-dot on" : "mkt-flow-dot"}
              aria-label={`Go to section ${index + 1}`}
              aria-current={index === active ? "true" : undefined}
              onClick={() => goTo(index)}
            />
          ))}
        </nav>
      )}
    </>
  );
}
