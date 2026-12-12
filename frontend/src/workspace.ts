import { useEffect, useState } from "react";

const KEY = "eval-lab.activeWorkspace";
// Temporary shim for browser profiles created before the rename.
const LEGACY_KEY = "nexora.activeWorkspace";
const EVENT = "eval-lab-workspace-change";
export const WORKSPACES_CHANGED = "eval-lab-workspaces-change";

function storage(): Storage | null {
  try {
    return typeof window !== "undefined" && window.localStorage ? window.localStorage : null;
  } catch {
    return null;
  }
}

export function activeWorkspaceId(): string {
  const st = storage();
  if (!st) return "";
  const current = st.getItem(KEY);
  if (current) return current;
  const legacy = st.getItem(LEGACY_KEY);
  if (legacy) {
    st.setItem(KEY, legacy);
    st.removeItem(LEGACY_KEY);
    return legacy;
  }
  return "";
}

export function setActiveWorkspace(id: string): void {
  storage()?.setItem(KEY, id);
  if (typeof window !== "undefined") window.dispatchEvent(new Event(EVENT));
}

export function notifyWorkspacesChanged(): void {
  if (typeof window !== "undefined") window.dispatchEvent(new Event(WORKSPACES_CHANGED));
}

export function useActiveWorkspaceId(): string {
  const [id, setId] = useState(activeWorkspaceId());
  useEffect(() => {
    if (typeof window === "undefined") return;
    const h = () => setId(activeWorkspaceId());
    window.addEventListener(EVENT, h);
    window.addEventListener("storage", h);
    return () => {
      window.removeEventListener(EVENT, h);
      window.removeEventListener("storage", h);
    };
  }, []);
  return id;
}
