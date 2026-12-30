import { CopyButton } from '@/components/common/copy-button'
import PageHeader from '@/components/layout/page-header'
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from '@/components/ui/alert-dialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Separator } from '@/components/ui/separator'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { TooltipProvider } from '@/components/ui/tooltip'
import { PortalStatusBadge } from '@/features/portal/components/portal-shared'
import { formatPortalDateTime, portalDateToMs } from '@/features/portal/portal-format'
import { cn } from '@/lib/utils'
import { getPortalErrorMessage, useDeletePortalDevice, useDeletePortalUser, usePortalUsers, useSetPortalDeviceEnabled, useUpdatePortalUser, type PortalDevice, type PortalUser, type UpdatePortalUserPayload } from '@/service/portal'
import { bytesToFormGigabytes, formatBytes, formGigabytesToBytes } from '@/utils/formatByte'
import { AlertTriangle, ChevronDown, Power, RefreshCw, Search, Trash2 } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'

function toDateInputValue(ms: number): string {
  const date = new Date(ms)
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

export default function PortalUsersPage() {
  const { t } = useTranslation()
  const { data: users = [], isLoading, isFetching, isError, error, refetch } = usePortalUsers()
  const updateMutation = useUpdatePortalUser()
  const deviceEnabledMutation = useSetPortalDeviceEnabled()
  const deleteDeviceMutation = useDeletePortalDevice()
  const deleteUserMutation = useDeletePortalUser()

  const [search, setSearch] = useState('')
  const [expandedIds, setExpandedIds] = useState<Set<number>>(new Set())
  const [editing, setEditing] = useState<PortalUser | null>(null)
  const [deviceLimit, setDeviceLimit] = useState('')
  const [dataLimitGb, setDataLimitGb] = useState('')
  const [expireDate, setExpireDate] = useState('')
  const [initialExpireDate, setInitialExpireDate] = useState('')
  const [togglingGroup, setTogglingGroup] = useState<PortalUser | null>(null)
  const [pendingDeviceId, setPendingDeviceId] = useState<number | null>(null)
  const [deletingDevice, setDeletingDevice] = useState<{ user: PortalUser; device: PortalDevice } | null>(null)
  const [deletingUser, setDeletingUser] = useState<PortalUser | null>(null)

  const filteredUsers = useMemo(() => {
    const keyword = search.trim().toLowerCase()
    if (!keyword) return users
    return users.filter(user => user.name.toLowerCase().includes(keyword) || (user.contact ?? '').toLowerCase().includes(keyword))
  }, [users, search])

  const toggleExpanded = (id: number) => {
    setExpandedIds(previous => {
      const next = new Set(previous)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const openEdit = (user: PortalUser) => {
    setDeviceLimit(String(user.device_limit))
    setDataLimitGb(String(bytesToFormGigabytes(user.data_limit)))
    const expireMs = portalDateToMs(user.expire)
    const initialDate = expireMs ? toDateInputValue(expireMs) : ''
    setExpireDate(initialDate)
    setInitialExpireDate(initialDate)
    setEditing(user)
  }

  const extendExpireDate = (days: number) => {
    const currentMs = expireDate ? new Date(`${expireDate}T23:59:59`).getTime() : null
    const baseMs = Math.max(Date.now(), currentMs ?? 0)
    setExpireDate(toDateInputValue(baseMs + days * 24 * 60 * 60 * 1000))
  }

  const editingDeviceCount = editing?.devices.length ?? 0
  const parsedEditingLimit = Number.parseInt(deviceLimit, 10)
  const limitBelowDeviceCount = editing !== null && Number.isInteger(parsedEditingLimit) && parsedEditingLimit > 0 && parsedEditingLimit < editingDeviceCount

  const handleSaveEdit = async () => {
    if (!editing) return
    if (!Number.isInteger(parsedEditingLimit) || parsedEditingLimit < 0) {
      toast.error(t('portalUsers.invalidDeviceLimit'))
      return
    }
    const parsedDataLimitGb = Number(dataLimitGb)
    if (dataLimitGb.trim() === '' || !Number.isFinite(parsedDataLimitGb) || parsedDataLimitGb < 0) {
      toast.error(t('portalUsers.invalidDataLimit'))
      return
    }
    const payload: UpdatePortalUserPayload = {}
    if (parsedEditingLimit !== editing.device_limit) payload.device_limit = parsedEditingLimit
    const dataLimitBytes = formGigabytesToBytes(parsedDataLimitGb, editing.data_limit)
    if (dataLimitBytes !== undefined && dataLimitBytes !== (editing.data_limit ?? 0)) payload.data_limit = dataLimitBytes
    if (!expireDate && initialExpireDate) {
      payload.expire = null
    } else if (expireDate && expireDate !== initialExpireDate) {
      // End of the chosen day in local time, sent as unix seconds. Only sent
      // when the date actually changed, so editing the device limit alone
      // never shifts the existing expiry.
      const expireMs = new Date(`${expireDate}T23:59:59`).getTime()
      if (Number.isNaN(expireMs)) {
        toast.error(t('portalUsers.invalidExpireDate'))
        return
      }
      payload.expire = Math.floor(expireMs / 1000)
    }
    if (Object.keys(payload).length === 0) {
      setEditing(null)
      return
    }
    try {
      await updateMutation.mutateAsync({ id: editing.id, payload })
      setEditing(null)
      toast.success(t('portalUsers.updateSuccess'))
    } catch (err) {
      toast.error(t('portalUsers.updateFailed'), { description: getPortalErrorMessage(err) })
    }
  }

  const handleToggleGroup = async () => {
    if (!togglingGroup) return
    const nextStatus = togglingGroup.status === 'disabled' ? 'active' : 'disabled'
    try {
      await updateMutation.mutateAsync({ id: togglingGroup.id, payload: { status: nextStatus } })
      setTogglingGroup(null)
      toast.success(t(nextStatus === 'disabled' ? 'portalUsers.disableGroupSuccess' : 'portalUsers.enableGroupSuccess'))
    } catch (err) {
      toast.error(t('portalUsers.updateFailed'), { description: getPortalErrorMessage(err) })
    }
  }

  const handleToggleDevice = async (user: PortalUser, device: PortalDevice) => {
    const enabled = device.status === 'disabled'
    setPendingDeviceId(device.id)
    try {
      await deviceEnabledMutation.mutateAsync({ userId: user.id, slotId: device.id, enabled })
      toast.success(t(enabled ? 'portalUsers.enableDeviceSuccess' : 'portalUsers.disableDeviceSuccess'))
    } catch (err) {
      toast.error(t('portalUsers.updateFailed'), { description: getPortalErrorMessage(err) })
    } finally {
      setPendingDeviceId(null)
    }
  }

  const handleDeleteDevice = async () => {
    if (!deletingDevice) return
    try {
      await deleteDeviceMutation.mutateAsync({ userId: deletingDevice.user.id, slotId: deletingDevice.device.id })
      setDeletingDevice(null)
      toast.success(t('portalUsers.deleteDeviceSuccess'))
    } catch (err) {
      toast.error(t('portalUsers.deleteFailed'), { description: getPortalErrorMessage(err) })
    }
  }

  const handleDeleteUser = async () => {
    if (!deletingUser) return
    try {
      await deleteUserMutation.mutateAsync(deletingUser.id)
      setDeletingUser(null)
      toast.success(t('portalUsers.deleteGroupSuccess'))
    } catch (err) {
      toast.error(t('portalUsers.deleteFailed'), { description: getPortalErrorMessage(err) })
    }
  }

  return (
    <div className="flex w-full flex-col items-start gap-2">
      <div className="w-full transform-gpu">
        <PageHeader title="portalUsers.title" description="portalUsers.description" />
        <Separator />
      </div>

      <div className="w-full p-4">
        <div className="flex transform-gpu flex-col gap-4">
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative min-w-0 flex-1 sm:max-w-xs">
              <Search className="text-muted-foreground pointer-events-none absolute top-1/2 left-2.5 h-4 w-4 -translate-y-1/2" />
              <Input value={search} onChange={event => setSearch(event.target.value)} placeholder={t('portalUsers.searchPlaceholder')} className="pl-9" />
            </div>
            <Button type="button" variant="outline" size="sm" onClick={() => refetch()} disabled={isFetching}>
              <RefreshCw className={cn('h-4 w-4', isFetching && 'animate-spin')} />
              <span>{t('applications.refresh')}</span>
            </Button>
          </div>

          {isError ? (
            <Card>
              <CardContent className="space-y-4 p-8 text-center">
                <p className="text-muted-foreground">{getPortalErrorMessage(error) ?? t('portalUsers.loadFailed')}</p>
                <Button type="button" variant="outline" size="sm" onClick={() => refetch()}>
                  {t('applications.retry')}
                </Button>
              </CardContent>
            </Card>
          ) : isLoading ? (
            Array.from({ length: 3 }).map((_, index) => (
              <Card key={index}>
                <CardContent className="p-4">
                  <Skeleton className="h-16 w-full" />
                </CardContent>
              </Card>
            ))
          ) : filteredUsers.length === 0 ? (
            <Card>
              <CardContent className="text-muted-foreground p-8 text-center">{t(users.length === 0 ? 'portalUsers.empty' : 'noResults')}</CardContent>
            </Card>
          ) : (
            filteredUsers.map(user => {
              const expanded = expandedIds.has(user.id)
              const expireMs = portalDateToMs(user.expire)
              const isExpired = expireMs !== null && expireMs < Date.now()
              const expireSoon = !isExpired && user.expire_days_left != null && user.expire_days_left <= 3
              const usagePercent = user.usage_percent ?? (user.data_limit ? ((user.used_traffic ?? 0) * 100) / user.data_limit : null)
              const usageOver = usagePercent !== null && usagePercent >= 100
              const usageWarn = usagePercent !== null && usagePercent >= 80 && !usageOver
              const overLimit = user.device_limit > 0 && user.devices.length > user.device_limit
              return (
                <Card key={user.id} className="overflow-hidden">
                  <div className="flex flex-wrap items-center gap-x-4 gap-y-2 p-4">
                    <button type="button" className="flex min-w-0 flex-1 cursor-pointer items-center gap-2 text-left" onClick={() => toggleExpanded(user.id)} aria-expanded={expanded}>
                      <ChevronDown className={cn('h-4 w-4 shrink-0 transition-transform', expanded && 'rotate-180')} />
                      <span className="min-w-0">
                        <span className="flex flex-wrap items-center gap-2">
                          <span className="font-medium break-all">{user.name}</span>
                          <PortalStatusBadge status={user.status} />
                        </span>
                        {user.contact ? <span className="text-muted-foreground block truncate text-sm">{user.contact}</span> : null}
                      </span>
                    </button>

                    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
                      <span className="whitespace-nowrap">
                        <span className="text-muted-foreground">{t('portalUsers.devices')}: </span>
                        <Badge variant={overLimit ? 'red' : 'secondary'}>
                          {user.devices.length} / {user.device_limit > 0 ? user.device_limit : t('unlimited')}
                        </Badge>
                      </span>
                      <span className="whitespace-nowrap">
                        <span className="text-muted-foreground">{t('portalUsers.expire')}: </span>
                        <span className={cn(isExpired && 'text-destructive font-medium', expireSoon && 'font-medium text-amber-600 dark:text-amber-400')}>
                          {expireMs ? formatPortalDateTime(user.expire) : t('unlimited')}
                          {expireSoon ? ` (${t('portalUsers.expireSoon', { days: user.expire_days_left })})` : ''}
                        </span>
                      </span>
                      <span className="whitespace-nowrap">
                        <span className="text-muted-foreground">{t('portalUsers.dataUsage')}: </span>
                        <span className={cn(usageOver && 'text-destructive font-medium', usageWarn && 'font-medium text-amber-600 dark:text-amber-400')}>
                          {formatBytes(user.used_traffic ?? 0)} / {user.data_limit ? formatBytes(user.data_limit) : t('unlimited')}
                          {usagePercent !== null && usagePercent >= 80 ? ` (${Math.floor(usagePercent)}%)` : ''}
                        </span>
                      </span>
                    </div>

                    <div className="flex shrink-0 gap-2">
                      <Button type="button" size="sm" variant="outline" onClick={() => openEdit(user)}>
                        {t('portalUsers.manage')}
                      </Button>
                      <Button type="button" size="sm" variant={user.status === 'disabled' ? 'default' : 'outline'} onClick={() => setTogglingGroup(user)}>
                        <Power className="h-4 w-4" />
                        <span>{t(user.status === 'disabled' ? 'portalUsers.enableGroup' : 'portalUsers.disableGroup')}</span>
                      </Button>
                      <Button type="button" size="sm" variant="outline" className="text-destructive hover:text-destructive" onClick={() => setDeletingUser(user)}>
                        <Trash2 className="h-4 w-4" />
                        <span>{t('portalUsers.deleteGroup')}</span>
                      </Button>
                    </div>
                  </div>

                  {expanded ? (
                    <div className="border-t">
                      {user.devices.length === 0 ? (
                        <p className="text-muted-foreground p-4 text-sm">{t('portalUsers.noDevices')}</p>
                      ) : (
                        <TooltipProvider>
                          <Table className="min-w-[900px]">
                            <TableHeader>
                              <TableRow>
                                <TableHead>{t('portalUsers.deviceLabel')}</TableHead>
                                <TableHead>{t('username')}</TableHead>
                                <TableHead>{t('status')}</TableHead>
                                <TableHead>{t('portalUsers.usedTraffic')}</TableHead>
                                <TableHead>{t('lastOnline')}</TableHead>
                                <TableHead>{t('portalUsers.lastSubIp')}</TableHead>
                                <TableHead>{t('portalUsers.client')}</TableHead>
                                <TableHead>{t('portalUsers.onlineIp')}</TableHead>
                                <TableHead>{t('portalUsers.deviceIdentity')}</TableHead>
                                <TableHead>{t('applications.subscriptionUrl')}</TableHead>
                                <TableHead className="text-right">{t('actions')}</TableHead>
                              </TableRow>
                            </TableHeader>
                            <TableBody>
                              {user.devices.map(device => (
                                <TableRow key={device.id}>
                                  <TableCell className="max-w-[160px]">
                                    <span className="block truncate" title={device.label ?? undefined}>
                                      {device.label || '—'}
                                    </span>
                                    {device.sharing_suspect ? (
                                      <span className="mt-1 block" title={t('portalUsers.sharingBasis')}>
                                        <Badge variant="destructive">{t('portalUsers.sharingSuspect')}</Badge>
                                        {device.sharing_reason ? <span className="text-destructive block text-xs">{device.sharing_reason}</span> : null}
                                        {device.sharing_ips && device.sharing_ips.length > 0 ? (
                                          <span className="text-muted-foreground block font-mono text-xs break-all">{device.sharing_ips.join(', ')}</span>
                                        ) : null}
                                      </span>
                                    ) : null}
                                  </TableCell>
                                  <TableCell className="font-mono text-xs whitespace-nowrap">{device.username || '—'}</TableCell>
                                  <TableCell>
                                    <PortalStatusBadge status={device.status} />
                                  </TableCell>
                                  <TableCell className="whitespace-nowrap">{formatBytes(device.used_traffic ?? 0)}</TableCell>
                                  <TableCell className="whitespace-nowrap">{formatPortalDateTime(device.online_at)}</TableCell>
                                  <TableCell className="whitespace-nowrap">
                                    {device.last_real_sub_ip || device.last_sub_ip ? (
                                      <>
                                        <span className="font-mono text-xs">{device.last_real_sub_ip || device.last_sub_ip}</span>
                                        {(device.last_real_sub_ip ? device.last_real_sub_ip_location : device.last_sub_ip_location) ? (
                                          <span className="text-muted-foreground block text-xs">
                                            {device.last_real_sub_ip ? device.last_real_sub_ip_location : device.last_sub_ip_location}
                                          </span>
                                        ) : null}
                                        {(device.last_real_sub_at || device.last_sub_at) ? (
                                          <span className="text-muted-foreground block text-xs">{formatPortalDateTime(device.last_real_sub_at || device.last_sub_at)}</span>
                                        ) : null}
                                        {device.sub_history && device.sub_history.length > 0 ? (
                                          <details className="mt-1">
                                            <summary className="text-muted-foreground cursor-pointer text-xs">{t('portalUsers.subHistory')}</summary>
                                            <div className="mt-1 space-y-0.5">
                                              {device.sub_history.map((row, index) => (
                                                <div key={index} className="text-xs whitespace-nowrap">
                                                  <span className="font-mono">{row.ip || '—'}</span>
                                                  {row.location ? <span className="text-muted-foreground"> · {row.location}</span> : null}
                                                  {row.client ? <span className="text-muted-foreground"> · {row.client}</span> : null}
                                                  {row.via_proxy ? <span className="text-muted-foreground"> · {t('portalUsers.viaProxy')}</span> : null}
                                                  {row.at ? <span className="text-muted-foreground block">{formatPortalDateTime(row.at)}</span> : null}
                                                </div>
                                              ))}
                                            </div>
                                          </details>
                                        ) : null}
                                      </>
                                    ) : (
                                      <span className="text-muted-foreground text-xs">{t('portalUsers.noSubRecord')}</span>
                                    )}
                                  </TableCell>
                                  <TableCell className="max-w-[200px]">
                                    <span className="block truncate" title={device.last_sub_user_agent ?? undefined}>
                                      {device.last_real_sub_client || device.last_sub_client || device.last_sub_user_agent || '—'}
                                    </span>
                                  </TableCell>
                                  <TableCell className="whitespace-nowrap">
                                    {device.online_ips && device.online_ips.length > 0 ? (
                                      <span className="block">
                                        {(device.online_ip_locations && device.online_ip_locations.length > 0
                                          ? device.online_ip_locations
                                          : device.online_ips.map(ip => ({ ip, location: null }))
                                        ).map(entry => (
                                          <span key={entry.ip} className="block">
                                            <span className="font-mono text-xs">{entry.ip}</span>
                                            {entry.location ? <span className="text-muted-foreground block text-xs">{entry.location}</span> : null}
                                          </span>
                                        ))}
                                      </span>
                                    ) : (
                                      <span className="text-muted-foreground text-xs">{t('portalUsers.noneYet')}</span>
                                    )}
                                  </TableCell>
                                  <TableCell className="max-w-[240px]">
                                    {device.hwids && device.hwids.length > 0 ? (
                                      device.hwids.map(h => (
                                        <span key={h.hwid} className="block truncate font-mono text-xs" title={h.hwid}>
                                          {h.hwid}
                                          {h.device_model || h.device_os ? <span className="text-muted-foreground"> ({h.device_model || h.device_os})</span> : null}
                                        </span>
                                      ))
                                    ) : device.inferred_devices && device.inferred_devices.length > 0 ? (
                                      <span className="block space-y-1" title={t('portalUsers.inferredHint')}>
                                        {device.inferred_devices.map((d, index) => (
                                          <span key={index} className="block text-xs">
                                            {d.online ? (
                                              <span className="mr-1 inline-block h-2 w-2 rounded-full bg-green-500 align-middle" title={t('portalUsers.online')} />
                                            ) : null}
                                            <span>{[d.client, d.location].filter(Boolean).join(' · ') || d.ips[0] || '—'}</span>
                                            {d.online ? <span className="text-green-600 dark:text-green-400"> · {t('portalUsers.online')}</span> : null}
                                            <span className="text-muted-foreground block">
                                              {d.last_seen ? formatPortalDateTime(d.last_seen) : t('portalUsers.onlineNow')}
                                              {d.ip_count > 1 ? ` · ${t('portalUsers.ipCount', { count: d.ip_count })}` : null}
                                            </span>
                                          </span>
                                        ))}
                                      </span>
                                    ) : (
                                      <span className="text-muted-foreground text-xs">{t('portalUsers.noDeviceRecord')}</span>
                                    )}
                                  </TableCell>
                                  <TableCell>
                                    {device.subscription_url ? (
                                      <span className="flex max-w-[220px] items-center gap-1">
                                        <span className="min-w-0 flex-1 truncate font-mono text-xs" title={device.subscription_url}>
                                          {device.subscription_url}
                                        </span>
                                        <CopyButton value={device.subscription_url} showToast />
                                      </span>
                                    ) : (
                                      '—'
                                    )}
                                  </TableCell>
                                  <TableCell className="text-right">
                                    <Button
                                      type="button"
                                      size="sm"
                                      variant={device.status === 'disabled' ? 'default' : 'outline'}
                                      disabled={pendingDeviceId === device.id}
                                      isLoading={pendingDeviceId === device.id}
                                      onClick={() => void handleToggleDevice(user, device)}
                                    >
                                      {t(device.status === 'disabled' ? 'portalUsers.enableDevice' : 'portalUsers.disableDevice')}
                                    </Button>
                                    <Button
                                      type="button"
                                      size="sm"
                                      variant="outline"
                                      className="text-destructive hover:text-destructive ml-2"
                                      onClick={() => setDeletingDevice({ user, device })}
                                    >
                                      <Trash2 className="h-4 w-4" />
                                      <span>{t('portalUsers.deleteDevice')}</span>
                                    </Button>
                                  </TableCell>
                                </TableRow>
                              ))}
                            </TableBody>
                          </Table>
                        </TooltipProvider>
                      )}
                    </div>
                  ) : null}
                </Card>
              )
            })
          )}
        </div>
      </div>

      <Dialog open={editing !== null} onOpenChange={open => !open && setEditing(null)}>
        <DialogContent className="max-w-[calc(100vw-2rem)] sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>{t('portalUsers.manageTitle', { name: editing?.name ?? '' })}</DialogTitle>
            <DialogDescription>{t('portalUsers.manageDescription')}</DialogDescription>
          </DialogHeader>
          <div className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="portal-device-limit">{t('applications.deviceLimit')}</Label>
              <Input id="portal-device-limit" type="number" min={0} step={1} inputMode="numeric" value={deviceLimit} onChange={event => setDeviceLimit(event.target.value)} />
              <p className="text-muted-foreground text-xs">{t('applications.deviceLimitHint')}</p>
              {limitBelowDeviceCount ? (
                <p className="flex items-start gap-1.5 text-sm text-amber-600 dark:text-amber-400">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                  <span>{t('portalUsers.limitBelowDeviceCount', { count: editingDeviceCount })}</span>
                </p>
              ) : null}
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="portal-data-limit">{t('portalUsers.dataLimitGb')}</Label>
              <div className="flex flex-wrap items-center gap-2">
                <Input
                  id="portal-data-limit"
                  type="number"
                  min={0}
                  step="any"
                  inputMode="decimal"
                  value={dataLimitGb}
                  onChange={event => setDataLimitGb(event.target.value)}
                  className="min-w-0 flex-1"
                />
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => setDataLimitGb(String((Number(dataLimitGb) || 0) + 100))}
                >
                  +100 GB
                </Button>
              </div>
              <p className="text-muted-foreground text-xs">
                {t('portalUsers.dataLimitHint', { used: formatBytes(editing?.used_traffic ?? 0) })}
              </p>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="portal-expire-date">{t('portalUsers.expireDate')}</Label>
              <div className="flex flex-wrap items-center gap-2">
                <Input id="portal-expire-date" type="date" value={expireDate} onChange={event => setExpireDate(event.target.value)} className="min-w-0 flex-1" />
                <Button type="button" size="sm" variant="outline" onClick={() => extendExpireDate(30)}>
                  +30{t('portalUsers.days')}
                </Button>
                <Button type="button" size="sm" variant="outline" onClick={() => extendExpireDate(90)}>
                  +90{t('portalUsers.days')}
                </Button>
              </div>
              <p className="text-muted-foreground text-sm">{t(expireDate ? 'portalUsers.clearExpireHint' : 'portalUsers.noExpireHint')}</p>
            </div>
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setEditing(null)} disabled={updateMutation.isPending}>
              {t('cancel')}
            </Button>
            <Button type="button" onClick={() => void handleSaveEdit()} isLoading={updateMutation.isPending} disabled={updateMutation.isPending}>
              {t('save')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <AlertDialog open={togglingGroup !== null} onOpenChange={open => !open && setTogglingGroup(null)}>
        <AlertDialogContent className="max-w-[calc(100vw-2rem)] sm:max-w-lg">
          <AlertDialogHeader>
            <AlertDialogTitle>{t(togglingGroup?.status === 'disabled' ? 'portalUsers.enableGroupTitle' : 'portalUsers.disableGroupTitle')}</AlertDialogTitle>
            <AlertDialogDescription>
              {t(togglingGroup?.status === 'disabled' ? 'portalUsers.enableGroupPrompt' : 'portalUsers.disableGroupPrompt', {
                name: togglingGroup?.name ?? '',
              })}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={updateMutation.isPending}>{t('cancel')}</AlertDialogCancel>
            <AlertDialogAction
              disabled={updateMutation.isPending}
              onClick={event => {
                event.preventDefault()
                void handleToggleGroup()
              }}
            >
              {t(togglingGroup?.status === 'disabled' ? 'portalUsers.enableGroup' : 'portalUsers.disableGroup')}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      <AlertDialog open={deletingDevice !== null} onOpenChange={open => !open && setDeletingDevice(null)}>
        <AlertDialogContent className="max-w-[calc(100vw-2rem)] sm:max-w-lg">
          <AlertDialogHeader>
            <AlertDialogTitle>{t('portalUsers.deleteDevice')}</AlertDialogTitle>
            <AlertDialogDescription>
              {t('portalUsers.deleteDevicePrompt', { name: deletingDevice?.device.label || deletingDevice?.device.username || '' })}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={deleteDeviceMutation.isPending}>{t('cancel')}</AlertDialogCancel>
            <AlertDialogAction
              disabled={deleteDeviceMutation.isPending}
              className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
              onClick={event => {
                event.preventDefault()
                void handleDeleteDevice()
              }}
            >
              {t('portalUsers.deleteDevice')}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      <AlertDialog open={deletingUser !== null} onOpenChange={open => !open && setDeletingUser(null)}>
        <AlertDialogContent className="max-w-[calc(100vw-2rem)] sm:max-w-lg">
          <AlertDialogHeader>
            <AlertDialogTitle>{t('portalUsers.deleteGroup')}</AlertDialogTitle>
            <AlertDialogDescription>
              {t('portalUsers.deleteGroupPrompt', { name: deletingUser?.name ?? '', count: deletingUser?.devices.length ?? 0 })}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={deleteUserMutation.isPending}>{t('cancel')}</AlertDialogCancel>
            <AlertDialogAction
              disabled={deleteUserMutation.isPending}
              className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
              onClick={event => {
                event.preventDefault()
                void handleDeleteUser()
              }}
            >
              {t('portalUsers.deleteGroup')}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}
