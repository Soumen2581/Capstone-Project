"use client";

import {
  Bot,
  ChevronDown,
  CircleDollarSign,
  Hammer,
  Menu,
  MessageSquare,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
  SlidersHorizontal,
  Sparkles,
  Workflow,
  X,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

import { BrandLogo } from "@/components/BrandLogo";
import { LogoutButton } from "@/components/LogoutButton";
import { ThemeToggle } from "@/components/ThemeToggle";
import { BRAND_NAME, BRAND_TAGLINE } from "@/lib/brand";

export type NavTab =
  | "home"
  | "agents"
  | "build"
  | "work"
  | "messages"
  | "billing"
  | "settings";

type NavItem = {
  id: NavTab;
  label: string;
  testId: string;
  icon: typeof Sparkles;
};

const PRIMARY_NAV: NavItem[] = [
  { id: "home", label: "Tasks", testId: "tab-command", icon: Sparkles },
  { id: "work", label: "Runs", testId: "tab-work", icon: Workflow },
  { id: "agents", label: "Agents", testId: "tab-agents", icon: Bot },
  {
    id: "billing",
    label: "Usage & billing",
    testId: "tab-billing",
    icon: CircleDollarSign,
  },
  { id: "settings", label: "Settings", testId: "tab-settings", icon: Settings },
];

const ADVANCED_NAV: NavItem[] = [
  { id: "build", label: "Workflow builder", testId: "tab-build", icon: Hammer },
  { id: "messages", label: "Agent activity", testId: "tab-activity", icon: MessageSquare },
];

const NAV = [...PRIMARY_NAV, ...ADVANCED_NAV];

export function AppShell({
  tab,
  onTab,
  onNewTask,
  newTaskDisabled = false,
  navigationDisabled = false,
  children,
}: {
  tab: NavTab;
  onTab: (tab: NavTab) => void;
  onNewTask: () => void;
  newTaskDisabled?: boolean;
  navigationDisabled?: boolean;
  children: ReactNode;
}) {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const mobileToggleRef = useRef<HTMLButtonElement>(null);
  const mobileNavRef = useRef<HTMLElement>(null);
  const [advancedOpen, setAdvancedOpen] = useState(() =>
    ADVANCED_NAV.some((item) => item.id === tab),
  );
  const active = NAV.find((item) => item.id === tab) ?? NAV[0]!;
  const closeMobileNavigation = useCallback(() => {
    setMobileOpen(false);
    window.requestAnimationFrame(() => mobileToggleRef.current?.focus());
  }, []);

  useEffect(() => {
    if (!mobileOpen) {
      return;
    }
    const focusFrame = window.requestAnimationFrame(() => {
      const current = mobileNavRef.current?.querySelector<HTMLButtonElement>(
        'button[aria-current="page"]:not(:disabled)',
      );
      const first = mobileNavRef.current?.querySelector<HTMLButtonElement>(
        "button:not(:disabled)",
      );
      (current ?? first)?.focus();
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
  }, [closeMobileNavigation, mobileOpen]);

  const selectTab = (nextTab: NavTab) => {
    if (navigationDisabled) {
      return;
    }
    if (ADVANCED_NAV.some((item) => item.id === nextTab)) {
      setAdvancedOpen(true);
    }
    onTab(nextTab);
  };

  const navButton = (item: NavItem) => {
    const Icon = item.icon;
    return (
      <button
        key={item.id}
        type="button"
        className={tab === item.id ? "app-nav-btn on" : "app-nav-btn"}
        data-testid={item.testId}
        aria-current={tab === item.id ? "page" : undefined}
        aria-label={collapsed ? item.label : undefined}
        title={collapsed ? item.label : undefined}
        disabled={navigationDisabled}
        onClick={() => selectTab(item.id)}
      >
        <Icon className="app-nav-icon" aria-hidden />
        <span className="app-nav-label">{item.label}</span>
      </button>
    );
  };

  return (
    <div className={`app-shell${collapsed ? " collapsed" : ""}`}>
      <a href="#main-content" className="skip-link">
        Skip to workspace content
      </a>
      <aside className="app-sidebar" aria-label="Workspace navigation">
        <div className="app-sidebar-head">
          <Link
            href="/"
            className="app-sidebar-brand"
            aria-label={collapsed ? `${BRAND_NAME} marketing site` : undefined}
          >
            <BrandLogo size={34} variant="mark" />
            <span className="app-sidebar-brand-text">
              <strong>{BRAND_NAME}</strong>
              <span>{BRAND_TAGLINE}</span>
            </span>
          </Link>
          <button
            type="button"
            className="sidebar-toggle"
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            onClick={() => setCollapsed((value) => !value)}
          >
            {collapsed ? <PanelLeftOpen size={16} /> : <PanelLeftClose size={16} />}
          </button>
        </div>

        <nav className="app-nav" aria-label="Primary navigation" data-testid="office-tabs">
          <div className="app-nav-primary">{PRIMARY_NAV.map(navButton)}</div>
          <div className="app-nav-advanced">
            <button
              type="button"
              className="app-nav-group-toggle"
              aria-expanded={advancedOpen}
              aria-controls="advanced-workspace-navigation"
              aria-label={collapsed ? "Developer tools" : undefined}
              title={collapsed ? "Developer tools" : undefined}
              disabled={navigationDisabled}
              onClick={() => setAdvancedOpen((value) => !value)}
            >
              <SlidersHorizontal className="app-nav-icon" aria-hidden />
              <span className="app-nav-label">Developer tools</span>
              <ChevronDown
                className={`app-nav-chevron${advancedOpen ? " open" : ""}`}
                aria-hidden
              />
            </button>
            {advancedOpen && (
              <div id="advanced-workspace-navigation" className="app-nav-subgroup">
                {ADVANCED_NAV.map(navButton)}
              </div>
            )}
          </div>
        </nav>

        <div className="app-sidebar-foot">
          <button
            type="button"
            className="sidebar-toggle"
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            onClick={() => setCollapsed((value) => !value)}
          >
            {collapsed ? <PanelLeftOpen size={16} /> : <PanelLeftClose size={16} />}
          </button>
        </div>
      </aside>

      <main className="app-main" id="main-content" tabIndex={-1}>
        <header className="app-topbar">
          <div className="brand-row">
            <button
              ref={mobileToggleRef}
              type="button"
              className="mobile-nav-toggle"
              aria-label={mobileOpen ? "Close navigation" : "Open navigation"}
              aria-expanded={mobileOpen}
              aria-controls="mobile-workspace-navigation"
              disabled={navigationDisabled}
              onClick={() => (mobileOpen ? closeMobileNavigation() : setMobileOpen(true))}
            >
              {mobileOpen ? <X size={16} /> : <Menu size={16} />}
            </button>
            <div className="brand-block">
              <h1 className="brand" data-testid="brand">
                {active.label}
              </h1>
              <p className="tagline">{BRAND_NAME} workspace</p>
            </div>
          </div>
          <div className="app-topbar-actions">
            <ThemeToggle compact />
            <Link href="/" className="px-btn ghost topbar-site-link">
              Product site
            </Link>
            {tab !== "home" && (
              <button
                type="button"
                className="px-btn primary"
                onClick={onNewTask}
                disabled={newTaskDisabled}
              >
                New task
              </button>
            )}
            <LogoutButton className="topbar-logout" />
          </div>
        </header>

        {mobileOpen && (
          <nav
            ref={mobileNavRef}
            id="mobile-workspace-navigation"
            className="mobile-nav-drawer"
            aria-label="Mobile navigation"
          >
            <div className="mobile-nav-grid">
              {PRIMARY_NAV.map((item) => {
                const Icon = item.icon;
                return (
                  <button
                    key={item.id}
                    type="button"
                    className={tab === item.id ? "mobile-nav-item on" : "mobile-nav-item"}
                    aria-current={tab === item.id ? "page" : undefined}
                    disabled={navigationDisabled}
                    onClick={() => {
                      selectTab(item.id);
                      closeMobileNavigation();
                    }}
                  >
                    <Icon size={18} aria-hidden />
                    <span>{item.label}</span>
                  </button>
                );
              })}
            </div>
            <details className="mobile-nav-advanced" open={ADVANCED_NAV.some((item) => item.id === tab)}>
              <summary>Developer tools</summary>
              <div className="mobile-nav-grid">
                {ADVANCED_NAV.map((item) => {
                  const Icon = item.icon;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      className={tab === item.id ? "mobile-nav-item on" : "mobile-nav-item"}
                      aria-current={tab === item.id ? "page" : undefined}
                      disabled={navigationDisabled}
                      onClick={() => {
                        selectTab(item.id);
                        closeMobileNavigation();
                      }}
                    >
                      <Icon size={18} aria-hidden />
                      <span>{item.label}</span>
                    </button>
                  );
                })}
              </div>
            </details>
          </nav>
        )}

        {children}
      </main>
    </div>
  );
}
