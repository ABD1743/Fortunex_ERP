import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useApi } from "@/shared/api/apiContext";
import type { Page } from "@/shared/api/types";

import type {
  Country,
  Currency,
  ExchangeRate,
  FactoryProfile,
  PartyDetail,
  PartyRole,
  PartyStatus,
  PartySummary,
  Season,
  SimilarParty,
  SupplierProfile,
} from "./types";

export const BASE = "/api/v1/masters";

export const masterKeys = {
  all: ["masters"] as const,
  countries: ["masters", "countries"] as const,
  currencies: (active: boolean) => ["masters", "currencies", active] as const,
  rates: (currency: string, page: number) => ["masters", "rates", currency, page] as const,
  parties: (filters: PartyFilters, page: number) => ["masters", "parties", filters, page] as const,
  party: (id: string) => ["masters", "party", id] as const,
  similar: (name: string, exclude: string) => ["masters", "similar", name, exclude] as const,
  seasons: (filters: SeasonFilters, page: number) => ["masters", "seasons", filters, page] as const,
};

export interface PartyFilters {
  role: PartyRole | "";
  status: PartyStatus | "";
  search: string;
}

export interface SeasonFilters {
  year: string;
  search: string;
}

function query(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

// --- reference data ---------------------------------------------------------------------------------
export function useCountries() {
  const api = useApi();
  return useQuery({
    queryKey: masterKeys.countries,
    queryFn: ({ signal }) => api.get<Country[]>(`${BASE}/countries`, { signal }),
    staleTime: 60 * 60_000,
  });
}

export function useCurrencies(activeOnly = false) {
  const api = useApi();
  return useQuery({
    queryKey: masterKeys.currencies(activeOnly),
    queryFn: ({ signal }) => api.get<Currency[]>(`${BASE}/currencies${activeOnly ? "?active=true" : ""}`, { signal }),
    staleTime: 10 * 60_000,
  });
}

export function useUpdateCurrency() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ code, ...body }: { code: string; row_version: number; is_active?: boolean; name?: string; symbol?: string }) =>
      api.send<Currency>("PATCH", `${BASE}/currencies/${encodeURIComponent(code)}`, body),
    onSuccess: () => client.invalidateQueries({ queryKey: ["masters", "currencies"] }),
  });
}

export function useExchangeRates(currency: string, page: number) {
  const api = useApi();
  return useQuery({
    queryKey: masterKeys.rates(currency, page),
    queryFn: ({ signal }) =>
      api.get<Page<ExchangeRate>>(`${BASE}/exchange-rates${query({ currency, page })}`, { signal }),
    placeholderData: keepPreviousData,
  });
}

export interface RateInput {
  from_currency: string;
  to_currency: string;
  rate_date: string;
  rate_type: string;
  rate: string;
  source: string;
}

export function useAddRate() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: RateInput) => api.send<ExchangeRate>("POST", `${BASE}/exchange-rates`, body),
    onSuccess: () => client.invalidateQueries({ queryKey: ["masters", "rates"] }),
  });
}

export function useDeleteRate() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.send<void>("DELETE", `${BASE}/exchange-rates/${encodeURIComponent(id)}`),
    onSuccess: () => client.invalidateQueries({ queryKey: ["masters", "rates"] }),
  });
}

// --- parties ---------------------------------------------------------------------------------------
export function useParties(filters: PartyFilters, page: number, enabled = true) {
  const api = useApi();
  return useQuery({
    queryKey: masterKeys.parties(filters, page),
    queryFn: ({ signal }) =>
      api.get<Page<PartySummary>>(
        `${BASE}/parties${query({ role: filters.role, status: filters.status, search: filters.search.trim(), page })}`,
        { signal },
      ),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useParty(id: string) {
  const api = useApi();
  return useQuery({
    queryKey: masterKeys.party(id),
    queryFn: ({ signal }) => api.get<PartyDetail>(`${BASE}/parties/${encodeURIComponent(id)}`, { signal }),
  });
}

/** Possible duplicates of a name being typed (debounced by the caller). */
export function useSimilarParties(name: string, exclude = "") {
  const api = useApi();
  const clean = name.trim();
  return useQuery({
    queryKey: masterKeys.similar(clean, exclude),
    queryFn: ({ signal }) =>
      api.get<SimilarParty[]>(`${BASE}/parties/similar${query({ name: clean, exclude })}`, { signal }),
    enabled: clean.length >= 3,
    staleTime: 30_000,
  });
}

export interface PartyInput {
  code: string;
  name: string;
  roles: PartyRole[];
  country_code: string;
  short_name: string;
  business_scope: "INTERNATIONAL" | "DOMESTIC";
  tax_ids: Record<string, string>;
  default_currency: string | null;
  parent_party_id: string | null;
  is_related_party: boolean;
  website: string;
  notes: string;
  company_ids?: string[];
  confirm_not_duplicate?: boolean;
}

function useInvalidateParties() {
  const client = useQueryClient();
  return (party?: PartyDetail) => {
    if (party) client.setQueryData(masterKeys.party(party.id), party);
    void client.invalidateQueries({ queryKey: ["masters", "parties"] });
  };
}

export function useCreateParty() {
  const api = useApi();
  const done = useInvalidateParties();
  return useMutation({
    mutationFn: (body: PartyInput) => api.send<PartyDetail>("POST", `${BASE}/parties`, body),
    onSuccess: done,
  });
}

export function useUpdateParty(id: string) {
  const api = useApi();
  const done = useInvalidateParties();
  return useMutation({
    mutationFn: (body: Partial<PartyInput> & { row_version: number }) =>
      api.send<PartyDetail>("PATCH", `${BASE}/parties/${encodeURIComponent(id)}`, body),
    onSuccess: done,
  });
}

/** POST actions on a party that answer with the party: submit, status, merge. */
export function usePartyAction(id: string, action: "submit" | "status" | "merge") {
  const api = useApi();
  const done = useInvalidateParties();
  return useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      api.send<PartyDetail>("POST", `${BASE}/parties/${encodeURIComponent(id)}/${action}`, body),
    onSuccess: done,
  });
}

/** Address book, contacts and certificates: add, change, remove; the party is reloaded after. */
export function usePartyChild<T>(partyId: string, collection: "addresses" | "contacts" | "certifications") {
  const api = useApi();
  const client = useQueryClient();
  const base = `${BASE}/parties/${encodeURIComponent(partyId)}/${collection}`;
  return useMutation({
    mutationFn: ({
      id,
      remove,
      body,
    }: {
      id?: string;
      remove?: boolean;
      body?: Record<string, unknown>;
    }): Promise<T | undefined> => {
      if (remove && id) return api.send<undefined>("DELETE", `${base}/${encodeURIComponent(id)}`);
      if (id) return api.send<T>("PATCH", `${base}/${encodeURIComponent(id)}`, body);
      return api.send<T>("POST", base, body);
    },
    onSuccess: () => client.invalidateQueries({ queryKey: masterKeys.party(partyId) }),
  });
}

export function useSaveProfile(partyId: string, kind: "factory-profile" | "supplier-profile") {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      api.send<FactoryProfile | SupplierProfile>("PUT", `${BASE}/parties/${encodeURIComponent(partyId)}/${kind}`, body),
    onSuccess: () => client.invalidateQueries({ queryKey: masterKeys.party(partyId) }),
  });
}


// --- seasons ---------------------------------------------------------------------------------------
export function useSeasons(filters: SeasonFilters, page: number) {
  const api = useApi();
  return useQuery({
    queryKey: masterKeys.seasons(filters, page),
    queryFn: ({ signal }) =>
      api.get<Page<Season>>(`${BASE}/seasons${query({ year: filters.year, search: filters.search.trim(), page })}`, {
        signal,
      }),
    placeholderData: keepPreviousData,
  });
}

export interface SeasonInput {
  code: string;
  name: string;
  season_type: string;
  year: number;
  buyer_id: string | null;
  start_date: string | null;
  end_date: string | null;
  sequence: number;
  is_active: boolean;
  row_version?: number;
}

export function useSaveSeason(id: string | null) {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: SeasonInput) =>
      id
        ? api.send<Season>("PATCH", `${BASE}/seasons/${encodeURIComponent(id)}`, body)
        : api.send<Season>("POST", `${BASE}/seasons`, body),
    onSuccess: () => client.invalidateQueries({ queryKey: ["masters", "seasons"] }),
  });
}
