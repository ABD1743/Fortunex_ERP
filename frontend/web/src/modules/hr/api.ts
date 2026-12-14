import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useApi } from "@/shared/api/apiContext";
import type { Page } from "@/shared/api/types";

export type SignInState = "NO_LOGIN" | "NO_PASSWORD" | "FIRST_PASSWORD" | "FIRST_PASSWORD_OVER" | "READY" | "DISABLED";

export interface Employee {
  id: string;
  employee_no: string;
  full_name: string;
  position: string;
  department: string;
  section: string;
  employment_status: string;
  joined_on: string | null;
  work_email: string;
  reports_to: string | null;
  sign_in: SignInState;
  last_seen_at: string | null;
  is_me: boolean;
}

export interface FirstPassword {
  sign_in_name: string;
  password: string;
  valid_until: string;
}

export interface EmployeeFilters {
  search: string;
  department: string;
  login: string;
}

const BASE = "/api/v1/hr";
export const EMPLOYEES_PER_PAGE = 50;

export function useEmployees(filters: EmployeeFilters, page: number) {
  const api = useApi();
  const params = new URLSearchParams({ page: String(page) });
  for (const [key, value] of Object.entries(filters)) if (value) params.set(key, String(value));
  const search = params.toString();
  return useQuery({
    queryKey: ["hr", "employees", search],
    queryFn: ({ signal }) => api.get<Page<Employee>>(`${BASE}/employees?${search}`, { signal }),
    placeholderData: keepPreviousData,
  });
}

export function useDepartments() {
  const api = useApi();
  return useQuery({
    queryKey: ["hr", "departments"],
    queryFn: ({ signal }) => api.get<{ departments: string[] }>(`${BASE}/departments`, { signal }),
  });
}

export function useIssueFirstPassword() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.send<FirstPassword>("POST", `${BASE}/employees/${id}/first-password`),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["hr", "employees"] }),
    gcTime: 0, // the password must not stay in the cache
  });
}
