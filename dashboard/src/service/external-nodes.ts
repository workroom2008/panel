import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { fetcher } from '@/service/http'

/** Hand-written client for the HB external (third-party) node APIs. */

export interface ExternalNode {
  id: number
  name: string
  /** Clash proxy dict; may contain credentials, never render it in lists. */
  config: Record<string, unknown>
  enabled: number
  sort: number
}

export interface ExternalNodePayload {
  name: string
  config: Record<string, unknown>
  enabled: number
  sort: number
}

export const externalNodesQueryKey = ['external-nodes'] as const

export function useExternalNodes() {
  return useQuery({
    queryKey: externalNodesQueryKey,
    queryFn: () => fetcher<ExternalNode[]>('/api/external-nodes'),
  })
}

function useExternalNodeMutation<TPayload, TResult>(fn: (payload: TPayload) => Promise<TResult>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: externalNodesQueryKey }),
  })
}

export function useCreateExternalNode() {
  return useExternalNodeMutation((payload: ExternalNodePayload) => fetcher<ExternalNode>('/api/external-nodes', { method: 'POST', body: payload }))
}

export function useUpdateExternalNode() {
  return useExternalNodeMutation(({ id, ...payload }: { id: number } & ExternalNodePayload) =>
    fetcher<ExternalNode>(`/api/external-nodes/${id}`, { method: 'PUT', body: payload }),
  )
}

export function useDeleteExternalNode() {
  return useExternalNodeMutation((id: number) => fetcher(`/api/external-nodes/${id}`, { method: 'DELETE' }))
}

export function getExternalNodeErrorMessage(error: unknown): string {
  const anyError = error as { data?: { detail?: string }; message?: string }
  return anyError?.data?.detail || anyError?.message || '操作失败'
}
