import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { fetcher } from '@/service/http'

/** Hand-written client for the HB frps tunnel management APIs. */

export interface FrpPortRange {
  start: number
  end: number
}

export interface FrpLiveProxy {
  name: string
  proxy_type: string
  remote_port?: number | null
  local_ip?: string | null
  local_port?: number | null
  status?: string | null
  cur_conns?: number
  today_traffic_in?: number
  today_traffic_out?: number
  last_start_time?: string | null
}

export interface FrpMapping {
  id: number | null
  name: string
  proxy_type: string
  local_ip?: string | null
  local_port?: number | null
  remote_port?: number | null
  domain?: string
  domains?: string[]
  public_entry?: string
  note?: string
  client?: FrpClient | null
  registered: boolean
  active: boolean
  live?: FrpLiveProxy | null
  snippet?: string
  firewall?: unknown
  frpc_changed?: boolean
  note_frpc?: string
}

export interface FrpClient {
  client_id?: string
  hostname?: string
  version?: string
  client_ip?: string
  online: boolean
  first_connected_at?: number
  last_connected_at?: number
}

export interface FrpOverview {
  server: {
    version?: string
    bind_port?: number
    client_counts: number
    cur_conns: number
    total_traffic_in: number
    total_traffic_out: number
    proxy_type_count: Record<string, number>
  }
  clients: FrpClient[]
  mappings: FrpMapping[]
  allow_ports: FrpPortRange[]
  helper_ok: boolean
}

export interface CreateFrpMappingPayload {
  name: string
  proxy_type: string
  local_ip: string
  local_port: number
  remote_port: number
  domain: string
  note: string
}

export const frpOverviewQueryKey = ['frp-overview'] as const

export function useFrpOverview() {
  return useQuery({
    queryKey: frpOverviewQueryKey,
    queryFn: () => fetcher<FrpOverview>('/api/frp/overview'),
    refetchInterval: 15_000,
  })
}

function useFrpMutation<TPayload, TResult>(fn: (payload: TPayload) => Promise<TResult>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: frpOverviewQueryKey }),
  })
}

export function useCreateFrpMapping() {
  return useFrpMutation((payload: CreateFrpMappingPayload) => fetcher<FrpMapping>('/api/frp/mappings', { method: 'POST', body: payload }))
}

export function useRegisterFrpMapping() {
  return useFrpMutation((payload: CreateFrpMappingPayload) => fetcher<FrpMapping>('/api/frp/mappings/register', { method: 'POST', body: payload }))
}

export function useUpdateFrpMapping() {
  return useFrpMutation(
    ({ id, ...payload }: { id: number; name?: string; proxy_type?: string; local_ip?: string; local_port?: number; remote_port?: number; domain?: string; note?: string }) =>
      fetcher<FrpMapping>(`/api/frp/mappings/${id}`, { method: 'PUT', body: payload }),
  )
}

export function useDeleteFrpMapping() {
  return useFrpMutation((id: number) => fetcher(`/api/frp/mappings/${id}`, { method: 'DELETE' }))
}

export function useSetFrpAllowPorts() {
  return useFrpMutation((allow_ports: FrpPortRange[]) => fetcher('/api/frp/allow-ports', { method: 'PUT', body: { allow_ports } }))
}

export function useKickFrp() {
  return useFrpMutation((payload: { kind: 'proxy' | 'client'; remote_port?: number; ip?: string }) =>
    fetcher('/api/frp/kick', { method: 'POST', body: payload }),
  )
}

export function useClearFrpOffline() {
  return useFrpMutation(() => fetcher('/api/frp/clear-offline', { method: 'POST' }))
}

export function getFrpErrorMessage(error: unknown): string {
  const anyError = error as { data?: { detail?: string }; message?: string }
  return anyError?.data?.detail || anyError?.message || '操作失败'
}
