import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { fetcher } from '@/service/http'

/**
 * Hand-written client for the portal / application-review APIs.
 *
 * These endpoints are developed in parallel with the backend and are not in
 * the orval-generated client (`@/service/api`) yet, so requests go through the
 * existing ofetch wrapper (`fetcher`, which attaches the auth token and
 * redirects to login on 401) instead of editing generated code. Once the
 * backend OpenAPI spec includes them, this file can be replaced by the
 * generated hooks.
 */

export type ApplicationStatus = 'pending' | 'approved' | 'rejected'

export interface PortalApplication {
  id: number
  name: string
  contact: string
  note?: string | null
  status: ApplicationStatus | string
  apply_ip?: string | null
  /** GeoCN offline location for apply_ip, e.g. 河南省 郑州市 金水区 · 联通; null if unknown/non-mainland. */
  apply_ip_location?: string | null
  created_at?: string | number | null
}

export interface ApplicationsResponse {
  items: PortalApplication[]
  total: number
}

export interface ApproveApplicationPayload {
  device_limit?: number
  expire_days?: number
  /** Per-person traffic cap in GB shared across devices; 0 = unlimited, omitted = default (100). */
  data_limit_gb?: number
}

export interface ApproveApplicationResult {
  portal_url?: string | null
  subscription_url?: string | null
  query_code?: string | null
}

export interface PortalDevice {
  id: number
  label?: string | null
  status: string
  username?: string | null
  used_traffic?: number | null
  online_at?: string | number | null
  user_id?: number
  last_sub_ip?: string | null
  last_sub_ip_location?: string | null
  hwids?: { hwid: string; device_os?: string | null; device_model?: string | null; last_used_at?: string | null }[]
  /** Presumed devices clustered server-side from fetch client+city+ISP (no real HWID from stock clients). */
  inferred_devices?: {
    client?: string | null
    location?: string | null
    isp?: string | null
    ips: string[]
    ip_count: number
    fetch_count: number
    first_seen?: string | null
    last_seen?: string | null
    online: boolean
  }[]
  online_ips?: string[]
  online_ip_locations?: { ip: string; location?: string | null }[]
  last_sub_user_agent?: string | null
  last_sub_client?: string | null
  last_sub_at?: string | number | null
  last_real_sub_ip?: string | null
  last_real_sub_ip_location?: string | null
  last_real_sub_client?: string | null
  last_real_sub_at?: string | number | null
  sub_history?: { ip?: string | null; location?: string | null; client?: string | null; user_agent?: string | null; at?: string | number | null; via_proxy?: boolean }[]
  sharing_suspect?: boolean
  sharing_ips?: string[]
  sharing_reason?: string | null
  recent_real_ips?: string[]
  subscription_url?: string | null
}

export interface PortalUser {
  id: number
  name: string
  contact?: string | null
  device_limit: number
  /** Unix seconds (PasarGuard user convention) or an ISO string; null = no expiry. */
  expire?: string | number | null
  /** Per-person cap in bytes shared across all devices; 0/null = unlimited. */
  data_limit?: number | null
  /** Aggregate used_traffic across all devices, in bytes. */
  used_traffic?: number | null
  /** used_traffic as % of data_limit; null when unlimited. */
  usage_percent?: number | null
  /** Days until expiry (negative = expired); null = never expires. */
  expire_days_left?: number | null
  status: string
  created_at?: string | number | null
  devices: PortalDevice[]
}

export interface UpdatePortalUserPayload {
  device_limit?: number
  /** Unix seconds, matching the PasarGuard user `expire` convention. */
  expire?: number | null
  /** Per-person cap in bytes shared across all devices; 0 = unlimited. */
  data_limit?: number
  status?: string
}

export const applicationsQueryKey = (status: ApplicationStatus) => ['applications', status] as const
export const pendingApplicationsCountQueryKey = ['applications', 'pending-count'] as const
export const portalUsersQueryKey = ['portal-users'] as const

async function fetchApplications(status: ApplicationStatus): Promise<ApplicationsResponse> {
  const data = await fetcher<ApplicationsResponse | PortalApplication[]>(`/api/applications?status=${status}`)
  // Contract is { items, total }; tolerate a bare array while the backend settles.
  if (Array.isArray(data)) return { items: data, total: data.length }
  const items = data?.items ?? []
  return { items, total: data?.total ?? items.length }
}

async function fetchPortalUsers(): Promise<PortalUser[]> {
  const data = await fetcher<PortalUser[] | { items: PortalUser[] }>('/api/portal-users')
  // Contract is a bare array; tolerate { items } while the backend settles.
  const users = Array.isArray(data) ? data : (data?.items ?? [])
  return users.map(user => ({ ...user, devices: user.devices ?? [] }))
}

export function useApplications(status: ApplicationStatus) {
  return useQuery({
    queryKey: applicationsQueryKey(status),
    queryFn: () => fetchApplications(status),
  })
}

/**
 * Pending-application count for the sidebar badge. Polls once a minute and
 * fails silently (no retries, no toast) so a missing/erroring backend never
 * spams the UI; the badge simply stays hidden.
 */
export function usePendingApplicationsCount(enabled: boolean) {
  return useQuery({
    queryKey: pendingApplicationsCountQueryKey,
    queryFn: async () => (await fetchApplications('pending')).total,
    enabled,
    refetchInterval: 60_000,
    retry: false,
  })
}

export function useApproveApplication() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ id, payload }: { id: number; payload: ApproveApplicationPayload }) => fetcher<ApproveApplicationResult>(`/api/applications/${id}/approve`, { method: 'POST', body: payload }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['applications'] })
      queryClient.invalidateQueries({ queryKey: portalUsersQueryKey })
    },
  })
}

export function useRejectApplication() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => fetcher(`/api/applications/${id}/reject`, { method: 'POST' }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['applications'] })
    },
  })
}

export function usePortalUsers() {
  return useQuery({
    queryKey: portalUsersQueryKey,
    queryFn: fetchPortalUsers,
  })
}

export function useUpdatePortalUser() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ id, payload }: { id: number; payload: UpdatePortalUserPayload }) => fetcher(`/api/portal-users/${id}`, { method: 'PUT', body: payload }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: portalUsersQueryKey })
    },
  })
}

export function useSetPortalDeviceEnabled() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ userId, slotId, enabled }: { userId: number; slotId: number; enabled: boolean }) =>
      fetcher(`/api/portal-users/${userId}/devices/${slotId}/${enabled ? 'enable' : 'disable'}`, { method: 'POST' }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: portalUsersQueryKey })
    },
  })
}

export function useDeletePortalDevice() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ userId, slotId }: { userId: number; slotId: number }) =>
      fetcher(`/api/portal-users/${userId}/devices/${slotId}`, { method: 'DELETE' }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: portalUsersQueryKey })
    },
  })
}

export function useDeletePortalUser() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => fetcher(`/api/portal-users/${id}`, { method: 'DELETE' }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: portalUsersQueryKey })
    },
  })
}

export interface GeoCNStatus {
  version: string
  bundled_version: string
  path: string
  last_check?: string | null
  last_update?: string | null
  last_result?: string | null
  latest_seen?: string | null
  auto_update: boolean
  check_interval_days: number
  result?: string
  latest?: string
  error?: string
}

export const geocnStatusQueryKey = ['geocn-status'] as const

export function useGeoCNStatus() {
  return useQuery({
    queryKey: geocnStatusQueryKey,
    queryFn: () => fetcher<GeoCNStatus>('/api/settings/geocn'),
    retry: false,
  })
}

export function useCheckGeoCNUpdate() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => fetcher<GeoCNStatus>('/api/settings/geocn/check', { method: 'POST' }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: geocnStatusQueryKey })
    },
  })
}

/** Extract a human-readable message from an ofetch/FastAPI error, if present. */
export function getPortalErrorMessage(error: unknown): string | undefined {
  const detail = (error as { data?: { detail?: unknown } } | null)?.data?.detail
  if (typeof detail === 'string' && detail) return detail
  if (Array.isArray(detail)) {
    const messages = detail.map(item => (item as { msg?: unknown })?.msg).filter((msg): msg is string => typeof msg === 'string' && msg.length > 0)
    if (messages.length > 0) return messages.join('; ')
  }
  const message = (error as { message?: unknown } | null)?.message
  return typeof message === 'string' && message ? message : undefined
}
