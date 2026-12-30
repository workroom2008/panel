import PageHeader from '@/components/layout/page-header'
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Separator } from '@/components/ui/separator'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { CopyableField, PortalStatusBadge } from '@/features/portal/components/portal-shared'
import { formatPortalDateTime } from '@/features/portal/portal-format'
import { cn } from '@/lib/utils'
import { getPortalErrorMessage, useApplications, useApproveApplication, useRejectApplication, type ApplicationStatus, type ApproveApplicationResult, type PortalApplication } from '@/service/portal'
import { Check, RefreshCw, X } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'

const STATUS_TABS: ApplicationStatus[] = ['pending', 'approved', 'rejected']

export default function ApplicationsPage() {
  const { t } = useTranslation()
  const [status, setStatus] = useState<ApplicationStatus>('pending')
  const { data, isLoading, isFetching, isError, error, refetch } = useApplications(status)
  const applications = data?.items ?? []

  const approveMutation = useApproveApplication()
  const rejectMutation = useRejectApplication()

  const [approving, setApproving] = useState<PortalApplication | null>(null)
  const [deviceLimit, setDeviceLimit] = useState('3')
  const [expireDays, setExpireDays] = useState('30')
  const [approveResult, setApproveResult] = useState<ApproveApplicationResult | null>(null)
  const [rejecting, setRejecting] = useState<PortalApplication | null>(null)

  const openApprove = (application: PortalApplication) => {
    setDeviceLimit('3')
    setExpireDays('30')
    setApproving(application)
  }

  const handleApprove = async () => {
    if (!approving) return
    const parsedDeviceLimit = Number.parseInt(deviceLimit, 10)
    const parsedExpireDays = Number.parseInt(expireDays, 10)
    if (!Number.isInteger(parsedDeviceLimit) || parsedDeviceLimit < 0 || !Number.isInteger(parsedExpireDays) || parsedExpireDays < 0) {
      toast.error(t('applications.invalidApproveInput'))
      return
    }
    try {
      const result = await approveMutation.mutateAsync({
        id: approving.id,
        payload: { device_limit: parsedDeviceLimit, expire_days: parsedExpireDays },
      })
      setApproving(null)
      setApproveResult(result ?? {})
      toast.success(t('applications.approveSuccess'))
    } catch (err) {
      toast.error(t('applications.approveFailed'), { description: getPortalErrorMessage(err) })
    }
  }

  const handleReject = async () => {
    if (!rejecting) return
    try {
      await rejectMutation.mutateAsync(rejecting.id)
      setRejecting(null)
      toast.success(t('applications.rejectSuccess'))
    } catch (err) {
      toast.error(t('applications.rejectFailed'), { description: getPortalErrorMessage(err) })
    }
  }

  return (
    <div className="flex w-full flex-col items-start gap-2">
      <div className="w-full transform-gpu">
        <PageHeader title="applications.title" description="applications.description" />
        <Separator />
      </div>

      <div className="w-full p-4">
        <div className="flex transform-gpu flex-col gap-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Tabs value={status} onValueChange={value => setStatus(value as ApplicationStatus)}>
              <TabsList className="grid w-full grid-cols-3 sm:w-auto">
                {STATUS_TABS.map(tab => (
                  <TabsTrigger key={tab} value={tab}>
                    {t(`portal.status.${tab}`)}
                  </TabsTrigger>
                ))}
              </TabsList>
            </Tabs>
            <Button type="button" variant="outline" size="sm" onClick={() => refetch()} disabled={isFetching}>
              <RefreshCw className={cn('h-4 w-4', isFetching && 'animate-spin')} />
              <span>{t('applications.refresh')}</span>
            </Button>
          </div>

          {isError ? (
            <Card>
              <CardContent className="space-y-4 p-8 text-center">
                <p className="text-muted-foreground">{getPortalErrorMessage(error) ?? t('applications.loadFailed')}</p>
                <Button type="button" variant="outline" size="sm" onClick={() => refetch()}>
                  {t('applications.retry')}
                </Button>
              </CardContent>
            </Card>
          ) : (
            <Card className="overflow-hidden">
              <Table className="min-w-[760px]">
                <TableHeader>
                  <TableRow>
                    <TableHead>{t('applications.name')}</TableHead>
                    <TableHead>{t('applications.contact')}</TableHead>
                    <TableHead>{t('applications.note')}</TableHead>
                    <TableHead>{t('ip')}</TableHead>
                    <TableHead>{t('createdAt')}</TableHead>
                    <TableHead>{t('status')}</TableHead>
                    <TableHead className="text-right">{t('actions')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {isLoading ? (
                    Array.from({ length: 5 }).map((_, index) => (
                      <TableRow key={index}>
                        <TableCell colSpan={7}>
                          <Skeleton className="h-6 w-full" />
                        </TableCell>
                      </TableRow>
                    ))
                  ) : applications.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={7} className="text-muted-foreground py-10 text-center">
                        {t('applications.empty')}
                      </TableCell>
                    </TableRow>
                  ) : (
                    applications.map(application => (
                      <TableRow key={application.id}>
                        <TableCell className="font-medium whitespace-nowrap">{application.name}</TableCell>
                        <TableCell className="max-w-[200px] break-all">{application.contact || '—'}</TableCell>
                        <TableCell className="max-w-[240px]">
                          <span className="block truncate" title={application.note ?? undefined}>
                            {application.note || '—'}
                          </span>
                        </TableCell>
                        <TableCell className="whitespace-nowrap">
                          <span className="font-mono text-xs">{application.apply_ip || '—'}</span>
                          {application.apply_ip_location ? (
                            <span className="text-muted-foreground block text-xs">{application.apply_ip_location}</span>
                          ) : null}
                        </TableCell>
                        <TableCell className="whitespace-nowrap">{formatPortalDateTime(application.created_at)}</TableCell>
                        <TableCell>
                          <PortalStatusBadge status={application.status} />
                        </TableCell>
                        <TableCell>
                          {application.status === 'pending' ? (
                            <div className="flex justify-end gap-2">
                              <Button type="button" size="sm" onClick={() => openApprove(application)}>
                                <Check className="h-4 w-4" />
                                <span>{t('applications.approve')}</span>
                              </Button>
                              <Button type="button" size="sm" variant="outline" onClick={() => setRejecting(application)}>
                                <X className="h-4 w-4" />
                                <span>{t('applications.reject')}</span>
                              </Button>
                            </div>
                          ) : (
                            <span className="text-muted-foreground block text-right">—</span>
                          )}
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </Card>
          )}
        </div>
      </div>

      <Dialog open={approving !== null} onOpenChange={open => !open && setApproving(null)}>
        <DialogContent className="max-w-[calc(100vw-2rem)] sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>{t('applications.approveTitle', { name: approving?.name ?? '' })}</DialogTitle>
            <DialogDescription>{t('applications.approveDescription')}</DialogDescription>
          </DialogHeader>
          <div className="grid grid-cols-2 gap-4">
            <div className="space-y-1.5">
              <Label htmlFor="approve-device-limit">{t('applications.deviceLimit')}</Label>
              <Input id="approve-device-limit" type="number" min={0} step={1} inputMode="numeric" value={deviceLimit} onChange={event => setDeviceLimit(event.target.value)} />
              <p className="text-muted-foreground text-xs">{t('applications.deviceLimitHint')}</p>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="approve-expire-days">{t('applications.expireDays')}</Label>
              <Input id="approve-expire-days" type="number" min={0} step={1} inputMode="numeric" value={expireDays} onChange={event => setExpireDays(event.target.value)} />
              <p className="text-muted-foreground text-xs">{t('applications.expireDaysHint')}</p>
            </div>
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setApproving(null)} disabled={approveMutation.isPending}>
              {t('cancel')}
            </Button>
            <Button type="button" onClick={handleApprove} isLoading={approveMutation.isPending} disabled={approveMutation.isPending}>
              {t('applications.approve')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={approveResult !== null} onOpenChange={open => !open && setApproveResult(null)}>
        <DialogContent className="max-w-[calc(100vw-2rem)] sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>{t('applications.approveResultTitle')}</DialogTitle>
            <DialogDescription>{t('applications.approveResultDescription')}</DialogDescription>
          </DialogHeader>
          <div className="min-w-0 space-y-4">
            {approveResult?.portal_url ? <CopyableField label={t('applications.portalUrl')} value={approveResult.portal_url} /> : null}
            {approveResult?.subscription_url ? <CopyableField label={t('applications.subscriptionUrl')} value={approveResult.subscription_url} /> : null}
            {approveResult?.query_code ? <CopyableField label={t('applications.queryCode')} value={approveResult.query_code} /> : null}
            {!approveResult?.portal_url && !approveResult?.subscription_url && !approveResult?.query_code ? (
              <p className="text-muted-foreground text-sm">{t('applications.approveResultEmpty')}</p>
            ) : null}
          </div>
          <DialogFooter>
            <Button type="button" onClick={() => setApproveResult(null)}>
              {t('applications.done')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <AlertDialog open={rejecting !== null} onOpenChange={open => !open && setRejecting(null)}>
        <AlertDialogContent className="max-w-[calc(100vw-2rem)] sm:max-w-lg">
          <AlertDialogHeader>
            <AlertDialogTitle>{t('applications.rejectTitle')}</AlertDialogTitle>
            <AlertDialogDescription>{t('applications.rejectPrompt', { name: rejecting?.name ?? '' })}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={rejectMutation.isPending}>{t('cancel')}</AlertDialogCancel>
            <AlertDialogAction
              disabled={rejectMutation.isPending}
              onClick={event => {
                event.preventDefault()
                void handleReject()
              }}
            >
              {t('applications.reject')}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}
