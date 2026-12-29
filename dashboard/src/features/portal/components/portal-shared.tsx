import { CopyButton } from '@/components/common/copy-button'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { TooltipProvider } from '@/components/ui/tooltip'
import { useTranslation } from 'react-i18next'

const STATUS_VARIANTS: Record<string, 'green' | 'red' | 'yellow' | 'blue' | 'blank'> = {
  pending: 'yellow',
  approved: 'green',
  rejected: 'red',
  active: 'green',
  disabled: 'red',
  expired: 'red',
  limited: 'yellow',
  on_hold: 'blue',
}

export function PortalStatusBadge({ status }: { status: string }) {
  const { t } = useTranslation()
  const variant = STATUS_VARIANTS[status] ?? 'blank'
  return (
    <Badge variant={variant} className="whitespace-nowrap">
      {t(`portal.status.${status}`, { defaultValue: status })}
    </Badge>
  )
}

/** Read-only link/code field with a copy button; truncates instead of overflowing on narrow screens. */
export function CopyableField({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0 space-y-1.5">
      <Label>{label}</Label>
      <div className="flex min-w-0 items-center gap-1">
        <Input readOnly value={value} className="min-w-0 flex-1 truncate font-mono text-xs" onFocus={event => event.currentTarget.select()} />
        <TooltipProvider>
          <CopyButton value={value} showToast />
        </TooltipProvider>
      </div>
    </div>
  )
}
