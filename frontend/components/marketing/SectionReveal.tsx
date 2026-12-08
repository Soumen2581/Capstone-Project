"use client";

import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
} from "react";

import styles from "./SectionReveal.module.css";

type RevealPhase = "ready" | "primed" | "visible";
type RevealStyle = CSSProperties & {
  "--reveal-delay": string;
  "--reveal-distance": string;
  "--reveal-duration": string;
};

const useIsomorphicLayoutEffect = typeof window === "undefined" ? useEffect : useLayoutEffect;

/**
 * A progressively enhanced reveal. Content is visible in the server render and
 * when JavaScript or motion is unavailable; capable browsers get one observer
 * and a CSS transition instead of a full animation runtime.
 */
export function MarketingReveal({
  children,
  className,
  delay = 0,
  distance = 36,
  duration = 0.85,
  threshold = 0.18,
  trigger = "scroll",
}: {
  children: ReactNode;
  className?: string;
  delay?: number;
  distance?: number;
  duration?: number;
  threshold?: number;
  trigger?: "mount" | "scroll";
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [phase, setPhase] = useState<RevealPhase>("ready");

  useIsomorphicLayoutEffect(() => {
    const element = ref.current;
    if (!element || window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      return;
    }

    let firstFrame = 0;
    let secondFrame = 0;
    let observer: IntersectionObserver | undefined;
    setPhase("primed");

    const reveal = () => {
      firstFrame = window.requestAnimationFrame(() => {
        secondFrame = window.requestAnimationFrame(() => setPhase("visible"));
      });
    };

    if (trigger === "mount" || typeof IntersectionObserver === "undefined") {
      reveal();
    } else {
      const boundedThreshold = Math.min(Math.max(threshold, 0), 0.95);
      observer = new IntersectionObserver(
        ([entry]) => {
          if (entry?.isIntersecting) {
            observer?.disconnect();
            reveal();
          }
        },
        {
          threshold: 0.01,
          rootMargin: `0px 0px -${boundedThreshold * 100}% 0px`,
        },
      );
      observer.observe(element);
    }

    return () => {
      observer?.disconnect();
      window.cancelAnimationFrame(firstFrame);
      window.cancelAnimationFrame(secondFrame);
    };
  }, [threshold, trigger]);

  const revealStyle: RevealStyle = {
    "--reveal-delay": `${Math.max(delay, 0)}s`,
    "--reveal-distance": `${distance}px`,
    "--reveal-duration": `${Math.max(duration, 0)}s`,
  };
  const phaseClass = phase === "primed" ? styles.primed : phase === "visible" ? styles.visible : "";

  return (
    <div
      ref={ref}
      className={[styles.reveal, phaseClass, className].filter(Boolean).join(" ")}
      style={revealStyle}
    >
      {children}
    </div>
  );
}

/** Shared landing reveal: rise + fade as the section enters view. */
export function SectionReveal({
  children,
  delay = 0,
  distance = 36,
}: {
  children: ReactNode;
  delay?: number;
  distance?: number;
}) {
  return (
    <MarketingReveal
      trigger="scroll"
      distance={distance}
      duration={0.85}
      delay={delay}
      threshold={0.18}
    >
      {children}
    </MarketingReveal>
  );
}
