"use client";

import {
  createContext,
  createElement,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";

import { isSupabaseConfigured } from "@/lib/supabase/config";

const SESSION_STORAGE_KEY = "agent-mesh-session";
const WORKSPACE_AUTH_KEY = "agent-mesh-workspace-auth";

const WorkspaceAuthContext = createContext(false);

function hasLocalWorkspaceAuth(): boolean {
  return Boolean(
    window.sessionStorage.getItem(SESSION_STORAGE_KEY) ||
      window.localStorage.getItem(WORKSPACE_AUTH_KEY) === "1",
  );
}

/**
 * Resolves marketing authentication once, regardless of how many calls to
 * `useWorkspaceAuthed` appear in the navigation, hero, CTA, and footer.
 */
export function WorkspaceAuthProvider({ children }: { children: ReactNode }) {
  const [authed, setAuthed] = useState(false);

  useEffect(() => {
    if (!isSupabaseConfigured()) {
      const sync = () => setAuthed(hasLocalWorkspaceAuth());
      sync();
      // Keep other open tabs in step when someone logs in or out.
      window.addEventListener("storage", sync);
      return () => window.removeEventListener("storage", sync);
    }

    let disposed = false;
    let unsubscribe: (() => void) | undefined;

    // Supabase is a separate client chunk and is only loaded for configured
    // deployments. Local-development marketing visits do not pay its cost.
    void import("@/lib/supabase/client")
      .then(({ getSupabaseBrowserClient }) => {
        if (disposed) {
          return;
        }
        const supabase = getSupabaseBrowserClient();
        if (!supabase) {
          return;
        }

        void supabase.auth.getSession().then(({ data }) => {
          if (!disposed) {
            setAuthed(Boolean(data.session));
          }
        });
        const { data } = supabase.auth.onAuthStateChange((_event, session) => {
          if (!disposed) {
            setAuthed(Boolean(session));
          }
        });
        unsubscribe = () => data.subscription.unsubscribe();
      })
      .catch(() => {
        if (!disposed) {
          setAuthed(false);
        }
      });

    return () => {
      disposed = true;
      unsubscribe?.();
    };
  }, []);

  return createElement(WorkspaceAuthContext.Provider, { value: authed }, children);
}

/**
 * True once the visitor has a Supabase session, or the development fallback has
 * granted local workspace access. This controls marketing navigation only; protected
 * pages are authorized by the Next proxy and FastAPI JWT verification.
 */
export function useWorkspaceAuthed(): boolean {
  return useContext(WorkspaceAuthContext);
}
