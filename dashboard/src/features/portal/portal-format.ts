import { dateUtils } from '@/utils/dateFormatter'

/** Format an ISO string / unix-seconds timestamp for display; '—' when absent or invalid. */
export function formatPortalDateTime(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === '' || value === 0) return '—'
  if (!dateUtils.isValidDate(value)) return String(value)
  return dateUtils.formatDate(value)
}

/** Milliseconds since epoch for an ISO string / unix-seconds value, or null. */
export function portalDateToMs(value: string | number | null | undefined): number | null {
  if (value === null || value === undefined || value === '' || value === 0) return null
  const ms = typeof value === 'number' ? value * 1000 : new Date(value).getTime()
  return Number.isNaN(ms) ? null : ms
}
