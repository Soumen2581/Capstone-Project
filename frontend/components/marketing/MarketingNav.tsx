"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { Menu, X } from "lucide-react";

import { BrandWordmark } from "@/components/BrandLogo";
import { ThemeToggle } from "@/components/ThemeToggle";
import { useWorkspaceAuthed } from "@/lib/useWorkspaceAuth";

const LINKS = [
  { href: "#agents", label: "Agents" },
  { href: "#how-it-works", label: "How it works" },
  { href: "#workspace", label: "Workspace" },
];

export function MarketingNav() {
  const [scrolled, setScrolled] = useState(false);
  const [open, setOpen] = useState(false);
  const menuButtonRef = useRef<HTMLButtonElement>(null);
  const mobileNavRef = useRef<HTMLElement>(null);
  const authed = useWorkspaceAuthed();

  const closeMobileNavigation = useCallback((restoreFocus = true) => {
    setOpen(false);
    if (restoreFocus) {
      window.requestAnimationFrame(() => menuButtonRef.current?.focus());
    }
  }, []);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 24);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  useEffect(() => {
    if (!open) {
      return;
    }
    const focusFrame = window.requestAnimationFrame(() => {
      mobileNavRef.current?.querySelector<HTMLElement>("a[href], button:not(:disabled)")?.focus();
    });
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        closeMobileNavigation();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.cancelAnimationFrame(focusFrame);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [closeMobileNavigation, open]);

  return (
    <header className={`mkt-nav ${scrolled ? "mkt-nav-scrolled" : ""}`}>
      <div className="mkt-nav-inner">
        <BrandWordmark href="#top" size={40} className="mkt-logo" />
        <nav className="mkt-nav-links" aria-label="Primary">
          {LINKS.map((link) => (
            <a key={link.href} href={link.href}>
              {link.label}
            </a>
          ))}
        </nav>
        <div className="mkt-nav-actions">
          <ThemeToggle compact className="mkt-theme-toggle" />
          {authed ? (
            <Link href="/office" className="mkt-btn mkt-btn-primary">
              Open workspace
            </Link>
          ) : (
            <>
              <Link href="/login" className="mkt-btn mkt-btn-ghost">
                Log in
              </Link>
              <Link href="/signup" className="mkt-btn mkt-btn-primary">
                Sign up
              </Link>
            </>
          )}
          <button
            ref={menuButtonRef}
            type="button"
            className="mkt-nav-menu"
            aria-label={open ? "Close menu" : "Open menu"}
            aria-expanded={open}
            aria-controls="mobile-marketing-navigation"
            onClick={() => (open ? closeMobileNavigation() : setOpen(true))}
          >
            {open ? <X size={20} aria-hidden /> : <Menu size={20} aria-hidden />}
          </button>
        </div>
      </div>
      {open && (
        <nav
          ref={mobileNavRef}
          id="mobile-marketing-navigation"
          className="mkt-nav-drawer"
          aria-label="Mobile navigation"
        >
          {LINKS.map((link) => (
            <a key={link.href} href={link.href} onClick={() => setOpen(false)}>
              {link.label}
            </a>
          ))}
          <ThemeToggle />
          {authed ? (
            <Link href="/office" className="mkt-btn mkt-btn-primary" onClick={() => setOpen(false)}>
              Open workspace
            </Link>
          ) : (
            <>
              <Link href="/login" className="mkt-btn mkt-btn-ghost" onClick={() => setOpen(false)}>
                Log in
              </Link>
              <Link href="/signup" className="mkt-btn mkt-btn-primary" onClick={() => setOpen(false)}>
                Sign up
              </Link>
            </>
          )}
        </nav>
      )}
    </header>
  );
}
