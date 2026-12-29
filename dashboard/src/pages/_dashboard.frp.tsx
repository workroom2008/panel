import PageHeader from '@/components/layout/page-header'
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from '@/components/ui/alert-dialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Textarea } from '@/components/ui/textarea'
import {
  getFrpErrorMessage,
  useClearFrpOffline,
  useCreateFrpMapping,
  useDeleteFrpMapping,
  useFrpOverview,
  useKickFrp,
  useSetFrpAllowPorts,
  type FrpMapping,
  type FrpPortRange,
} from '@/service/frp'
import { formatBytes } from '@/utils/formatByte'
import { Copy, Eraser, Plus, RefreshCw, Shield, Trash2, Unplug } from 'lucide-react'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'

function formatAllowPorts(ports: FrpPortRange[]): string {
  return ports.map(p => (p.start === p.end ? `${p.start}` : `${p.start}-${p.end}`)).join(', ')
}

function parseAllowPorts(text: string): FrpPortRange[] {
  return text
    .split(/[,\s]+/)
    .filter(Boolean)
    .map(part => {
      const [start, end] = part.split('-').map(Number)
      return { start, end: end ?? start }
    })
}

export default function FrpPage() {
  const { data, isLoading, isFetching, isError, error, refetch } = useFrpOverview()
  const createMutation = useCreateFrpMapping()
  const deleteMutation = useDeleteFrpMapping()
  const allowPortsMutation = useSetFrpAllowPorts()
  const kickMutation = useKickFrp()
  const clearOfflineMutation = useClearFrpOffline()

  const [addOpen, setAddOpen] = useState(false)
  const [form, setForm] = useState({ name: '', proxy_type: 'tcp', local_ip: '127.0.0.1', local_port: '', remote_port: '', domain: '', note: '' })
  const [snippet, setSnippet] = useState('')
  const [allowPortsText, setAllowPortsText] = useState('')
  const [deleting, setDeleting] = useState<FrpMapping | null>(null)
  const [kicking, setKicking] = useState<{ title: string; payload: { kind: 'proxy' | 'client'; remote_port?: number; ip?: string } } | null>(null)
  const [savingAllowPorts, setSavingAllowPorts] = useState(false)

  useEffect(() => {
    if (data && !savingAllowPorts) setAllowPortsText(formatAllowPorts(data.allow_ports))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data?.allow_ports])

  const submitMapping = async () => {
    try {
      const result = await createMutation.mutateAsync({
        name: form.name.trim(),
        proxy_type: form.proxy_type,
        local_ip: form.local_ip.trim() || '127.0.0.1',
        local_port: Number(form.local_port),
        remote_port: Number(form.remote_port),
        domain: form.domain.trim(),
        note: form.note.trim(),
      })
      setSnippet(result.snippet || '')
      toast.success('映射已登记，防火墙端口已放行；把配置片段贴到 frpc 后生效')
    } catch (err) {
      toast.error(getFrpErrorMessage(err))
    }
  }

  const saveAllowPorts = async () => {
    setSavingAllowPorts(true)
    try {
      await allowPortsMutation.mutateAsync(parseAllowPorts(allowPortsText))
      toast.success('端口白名单已保存，frps 已重启生效')
    } catch (err) {
      toast.error(getFrpErrorMessage(err))
    } finally {
      setSavingAllowPorts(false)
    }
  }

  return (
    <div className="space-y-4 p-4 md:p-6">
      <PageHeader title="frp.title" description="frp.description" />
      <div className="flex flex-wrap gap-2">
        <Button onClick={() => setAddOpen(true)}>
          <Plus className="mr-1 h-4 w-4" /> 加映射
        </Button>
        <Button variant="outline" onClick={() => refetch()} disabled={isFetching}>
          <RefreshCw className="mr-1 h-4 w-4" /> 刷新
        </Button>
        <Button
          variant="outline"
          onClick={async () => {
            try {
              await clearOfflineMutation.mutateAsync(undefined as never)
              toast.success('离线代理记录已清理')
            } catch (err) {
              toast.error(getFrpErrorMessage(err))
            }
          }}
        >
          <Eraser className="mr-1 h-4 w-4" /> 清理离线记录
        </Button>
      </div>

      {isLoading ? (
        <Skeleton className="h-40 w-full" />
      ) : isError ? (
        <Card>
          <CardContent className="p-4 text-sm text-destructive">{getFrpErrorMessage(error)}</CardContent>
        </Card>
      ) : data ? (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            {[
              ['frps 版本', data.server.version || '-'],
              ['监听端口', data.server.bind_port ?? '-'],
              ['在线客户端', data.server.client_counts],
              ['当前连接', data.server.cur_conns],
            ].map(([label, value]) => (
              <Card key={label as string}>
                <CardContent className="p-4">
                  <div className="text-xs text-muted-foreground">{label}</div>
                  <div className="mt-1 text-xl font-semibold">{value}</div>
                </CardContent>
              </Card>
            ))}
          </div>
          {!data.helper_ok && (
            <Card>
              <CardContent className="p-4 text-sm text-amber-600">宿主机助手未连接：只能查看状态，限端口与踢连接暂不可用。</CardContent>
            </Card>
          )}

          <Card>
            <CardContent className="space-y-3 p-4">
              <div className="font-medium">frpc 客户端</div>
              {data.clients.length === 0 ? (
                <div className="text-sm text-muted-foreground">暂无客户端连接</div>
              ) : (
                data.clients.map(client => (
                  <div key={client.client_id} className="flex flex-wrap items-center gap-2 text-sm">
                    <Badge variant={client.online ? 'default' : 'secondary'}>{client.online ? '在线' : '离线'}</Badge>
                    <span className="font-medium">{client.hostname || client.client_id}</span>
                    <span className="text-muted-foreground">
                      {client.client_ip} · frpc {client.version}
                    </span>
                    {client.online && client.client_ip && (
                      <Button size="sm" variant="outline" onClick={() => setKicking({ title: `踢掉客户端 ${client.hostname || client.client_ip}`, payload: { kind: 'client', ip: client.client_ip } })}>
                        <Unplug className="mr-1 h-3.5 w-3.5" /> 踢连接
                      </Button>
                    )}
                  </div>
                ))
              )}
            </CardContent>
          </Card>

          <Card>
            <CardContent className="p-0">
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>映射</TableHead>
                      <TableHead>远程端口</TableHead>
                      <TableHead>本地</TableHead>
                      <TableHead>状态</TableHead>
                      <TableHead>连接</TableHead>
                      <TableHead>今日流量</TableHead>
                      <TableHead className="text-right">操作</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {data.mappings.map(mapping => (
                      <TableRow key={`${mapping.name}-${mapping.remote_port}`}>
                        <TableCell>
                          <div className="font-medium">{mapping.name}</div>
                          <div className="text-xs text-muted-foreground">
                            {mapping.proxy_type}
                            {mapping.domain ? ` · ${mapping.domain}` : ''}
                            {mapping.note ? ` · ${mapping.note}` : ''}
                            {!mapping.registered ? ' · 未登记台账' : ''}
                          </div>
                        </TableCell>
                        <TableCell>{mapping.remote_port ?? '-'}</TableCell>
                        <TableCell>
                          {mapping.local_ip || '-'}
                          {mapping.local_port ? `:${mapping.local_port}` : ''}
                        </TableCell>
                        <TableCell>
                          <Badge variant={mapping.active ? 'default' : 'secondary'}>{mapping.active ? '已生效' : mapping.registered ? '未生效' : '离线'}</Badge>
                        </TableCell>
                        <TableCell>{mapping.live?.cur_conns ?? 0}</TableCell>
                        <TableCell>
                          ↑{formatBytes(mapping.live?.today_traffic_out ?? 0)} ↓{formatBytes(mapping.live?.today_traffic_in ?? 0)}
                        </TableCell>
                        <TableCell className="space-x-1 text-right whitespace-nowrap">
                          {mapping.remote_port && (
                            <Button size="sm" variant="outline" onClick={() => setKicking({ title: `断开映射 ${mapping.name} 的当前连接`, payload: { kind: 'proxy', remote_port: mapping.remote_port ?? undefined } })}>
                              <Unplug className="mr-1 h-3.5 w-3.5" /> 踢连接
                            </Button>
                          )}
                          {mapping.registered && mapping.id != null && (
                            <Button size="sm" variant="outline" onClick={() => setDeleting(mapping)}>
                              <Trash2 className="mr-1 h-3.5 w-3.5" /> 删台账
                            </Button>
                          )}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardContent className="space-y-3 p-4">
              <div className="flex items-center gap-2 font-medium">
                <Shield className="h-4 w-4" /> 端口白名单（allowPorts）
              </div>
              <p className="text-sm text-muted-foreground">frpc 只能申请白名单内的远程端口。格式：单端口或范围，逗号分隔，如 23000, 20000-20099。保存会重启 frps，穿透短暂断开后自动恢复。</p>
              <div className="flex flex-col gap-2 md:flex-row">
                <Input value={allowPortsText} onChange={e => setAllowPortsText(e.target.value)} placeholder="23000, 25666, 20000-20099" />
                <Button onClick={saveAllowPorts} disabled={allowPortsMutation.isPending}>
                  保存并重启 frps
                </Button>
              </div>
            </CardContent>
          </Card>
        </>
      ) : null}

      <Dialog
        open={addOpen}
        onOpenChange={open => {
          setAddOpen(open)
          if (!open) setSnippet('')
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>加映射</DialogTitle>
            <DialogDescription>服务端不能单方面建映射：这里登记台账并放行防火墙，生成 frpc 配置片段，贴到 NAS 的 frpc 配置后才生效。</DialogDescription>
          </DialogHeader>
          {snippet ? (
            <div className="space-y-3">
              <Textarea readOnly value={snippet} rows={9} className="font-mono text-xs" />
              <Button
                variant="outline"
                onClick={() => {
                  navigator.clipboard.writeText(snippet)
                  toast.success('已复制')
                }}
              >
                <Copy className="mr-1 h-4 w-4" /> 复制配置片段
              </Button>
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <Label>名称</Label>
                <Input value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} placeholder="如 jellyfin" />
              </div>
              <div className="space-y-1">
                <Label>类型</Label>
                <Input value={form.proxy_type} onChange={e => setForm({ ...form, proxy_type: e.target.value })} placeholder="tcp / udp" />
              </div>
              <div className="space-y-1">
                <Label>本地 IP</Label>
                <Input value={form.local_ip} onChange={e => setForm({ ...form, local_ip: e.target.value })} />
              </div>
              <div className="space-y-1">
                <Label>本地端口</Label>
                <Input inputMode="numeric" value={form.local_port} onChange={e => setForm({ ...form, local_port: e.target.value })} placeholder="如 8096" />
              </div>
              <div className="space-y-1">
                <Label>远程端口（白名单内）</Label>
                <Input inputMode="numeric" value={form.remote_port} onChange={e => setForm({ ...form, remote_port: e.target.value })} placeholder="如 20001" />
              </div>
              <div className="space-y-1">
                <Label>域名（可选）</Label>
                <Input value={form.domain} onChange={e => setForm({ ...form, domain: e.target.value })} placeholder="如 media.example.com" />
              </div>
              <div className="col-span-2 space-y-1">
                <Label>备注（可选）</Label>
                <Input value={form.note} onChange={e => setForm({ ...form, note: e.target.value })} />
              </div>
            </div>
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setAddOpen(false)}>
              关闭
            </Button>
            {!snippet && (
              <Button onClick={submitMapping} disabled={createMutation.isPending}>
                登记并生成配置
              </Button>
            )}
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <AlertDialog open={!!deleting} onOpenChange={open => !open && setDeleting(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>删除台账「{deleting?.name}」？</AlertDialogTitle>
            <AlertDialogDescription>只删面板台账记录，frpc 侧配置不移除的话映射仍会生效。</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>取消</AlertDialogCancel>
            <AlertDialogAction
              onClick={async () => {
                if (deleting?.id == null) return
                try {
                  await deleteMutation.mutateAsync(deleting.id)
                  toast.success('台账已删除')
                } catch (err) {
                  toast.error(getFrpErrorMessage(err))
                }
                setDeleting(null)
              }}
            >
              删除
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      <AlertDialog open={!!kicking} onOpenChange={open => !open && setKicking(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{kicking?.title}？</AlertDialogTitle>
            <AlertDialogDescription>通过重启 frps 断开当前连接，全部穿透会短暂中断，frpc 自动重连后恢复，映射不下线。</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>取消</AlertDialogCancel>
            <AlertDialogAction
              onClick={async () => {
                if (!kicking) return
                try {
                  await kickMutation.mutateAsync(kicking.payload)
                  toast.success('已断开当前连接')
                } catch (err) {
                  toast.error(getFrpErrorMessage(err))
                }
                setKicking(null)
              }}
            >
              踢掉
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}
