/**
 * The active company (selling entity) for this browser tab. A tiny external store so the API
 * client can read it outside React and components can subscribe with useSyncExternalStore.
 */
const STORAGE_KEY = "fx.activeCompanyId";
type Listener = () => void;
const listeners = new Set<Listener>();

export const activeCompanyStore = {
  get(): string | undefined {
    return sessionStorage.getItem(STORAGE_KEY) ?? undefined;
  },
  set(companyId: string | undefined): void {
    if (companyId) sessionStorage.setItem(STORAGE_KEY, companyId);
    else sessionStorage.removeItem(STORAGE_KEY);
    listeners.forEach((listener) => listener());
  },
  subscribe(listener: Listener): () => void {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },
};
