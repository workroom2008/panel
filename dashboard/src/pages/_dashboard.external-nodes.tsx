import PageHeader from '@/components/layout/page-header'
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from '@/components/ui/alert-dialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Textarea } from '@/components/ui/textarea'
import {
  getExternalNodeErrorMessage,
  useCreateExternalNode,
  useDeleteExternalNode,
  useExternalNodes,
  useUpdateExternalNode,
  type ExternalNode,
} from '@/service/external-nodes'
import { ArrowDown, ArrowUp, Pencil, Plus, RefreshCw, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

interface NodeForm {
  mode: 'create' | 'edit'
  node: ExternalNode | null
  name: string
  configText: string
  enabled: boolean
}

const CONFIG_PLACEHOLDER = `{
  "name": "示例节点",
  "type": "vless",
  "server": "example.com",
  "port": 443,
  "uuid": "...",
  "tls": true,
  "network": "ws",
  "ws-opts": { "path": "/", "headers": { "Host": "example.com" } }
}`

export default function ExternalNodesPage() {
  const { data, isLoading, isFetching, isError, error, refetch } = useExternalNodes()
  const createMutation = useCreateExternalNode()
  const updateMutation = useUpdateExternalNode()
  const deleteMutation = useDeleteExternalNode()

  const [form, setForm] = useState<NodeForm | null>(null)
  const [deleting, setDeleting] = useState<ExternalNode | null>(null)
  const [busyId, setBusyId] = useState<number | null>(null)

  const nodes = data ?? []

  const openCreate = () => setForm({ mode: 'create', node: null, name: '', configText: '', enabled: true })

  const openEdit = (node: ExternalNode) =>
    setForm({ mode: 'edit', node, name: node.name, configText: JSON.stringify(node.config ?? {}, null, 2), enabled: node.enabled === 1 })

  const submitForm = async () => {
    if (!form) return
    const name = form.name.trim()
    if (!name) {
      toast.error('名称不能为空')
      return
    }
    let config: Record<string, unknown>
    try {
      const parsed: unknown = JSON.parse(form.configText)
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) throw new Error('not an object')
      config = parsed as Record<string, unknown>
    } catch {
      toast.error('config 不是合法的 JSON 对象，请检查')
      return
    }
    if (!config.server || !config.port) {
      toast.error('config 必须包含 server 和 port，否则订阅里不会下发')
      return
    }
    try {
      if (form.mode === 'create') {
        const sort = nodes.length ? Math.max(...nodes.map(n => n.sort)) + 1 : 0
        await createMutation.mutateAsync({ name, config, enabled: form.enabled ? 1 : 0, sort })
        toast.success('外部节点已添加，刷新订阅即可看到')
      } else if (form.node) {
        await updateMutation.mutateAsync({ id: form.node.id, name, config, enabled: form.enabled ? 1 : 0, sort: form.node.sort })
        toast.success('外部节点已更新')
      }
      setForm(null)
    } catch (err) {
      toast.error(getExternalNodeErrorMessage(err))
    }
  }

  const toggleEnabled = async (node: ExternalNode, checked: boolean) => {
    setBusyId(node.id)
    try {
      await updateMutation.mutateAsync({ id: node.id, name: node.name, config: node.config, enabled: checked ? 1 : 0, sort: node.sort })
      toast.success(checked ? `「${node.name}」已启用` : `「${node.name}」已停用，订阅里不再下发`)
    } catch (err) {
      toast.error(getExternalNodeErrorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  const move = async (index: number, direction: -1 | 1) => {
    const target = index + direction
    if (target < 0 || target >= nodes.length) return
    const current = nodes[index]
    const other = nodes[target]
    // Swap sort values; if they collide, fall back to list positions.
    const currentSort = current.sort === other.sort ? target : other.sort
    const otherSort = current.sort === other.sort ? index : current.sort
    setBusyId(current.id)
    try {
      await updateMutation.mutateAsync({ id: current.id, name: current.name, config: current.config, enabled: current.enabled, sort: currentSort })
      await updateMutation.mutateAsync({ id: other.id, name: other.name, config: other.config, enabled: other.enabled, sort: otherSort })
    } catch (err) {
      toast.error(getExternalNodeErrorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className="space-y-4 p-4 md:p-6">
      <PageHeader title="externalNodes.title" description="externalNodes.description" />
      <div className="flex flex-wrap gap-2">
        <Button onClick={openCreate}>
          <Plus className="mr-1 h-4 w-4" /> 加外部节点
        </Button>
        <Button variant="outline" onClick={() => refetch()} disabled={isFetching}>
          <RefreshCw className="mr-1 h-4 w-4" /> 刷新
        </Button>
      </div>

      {isLoading ? (
        <Skeleton className="h-40 w-full" />
      ) : isError ? (
        <Card>
          <CardContent className="p-4 text-sm text-destructive">{getExternalNodeErrorMessage(error)}</CardContent>
        </Card>
      ) : (
        <Card>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>名称</TableHead>
                    <TableHead>类型</TableHead>
                    <TableHead>服务器</TableHead>
                    <TableHead>启用</TableHead>
                    <TableHead>排序</TableHead>
                    <TableHead className="text-right">操作</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {nodes.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={6} className="py-8 text-center text-sm text-muted-foreground">
                        暂无外部节点，点「加外部节点」粘贴一个 Clash 节点配置进来
                      </TableCell>
                    </TableRow>
                  ) : (
                    nodes.map((node, index) => (
                      <TableRow key={node.id}>
                        <TableCell className="font-medium">{node.name}</TableCell>
                        <TableCell>
                          <Badge variant="secondary">{String(node.config?.type ?? 'vless')}</Badge>
                        </TableCell>
                        <TableCell className="text-muted-foreground">
                          {node.config?.server ? `${String(node.config.server)}:${String(node.config.port ?? '-')}` : '-'}
                        </TableCell>
                        <TableCell>
                          <div className="flex items-center gap-2">
                            <Switch checked={node.enabled === 1} disabled={busyId === node.id} onCheckedChange={checked => toggleEnabled(node, checked)} />
                            <span className="text-sm text-muted-foreground">{node.enabled === 1 ? '已启用' : '已停用'}</span>
                          </div>
                        </TableCell>
                        <TableCell>
                          <div className="flex items-center gap-1">
                            <span className="mr-1 text-sm text-muted-foreground">{node.sort}</span>
                            <Button size="icon" variant="ghost" className="h-7 w-7" disabled={index === 0 || busyId === node.id} onClick={() => move(index, -1)} title="上移">
                              <ArrowUp className="h-3.5 w-3.5" />
                            </Button>
                            <Button size="icon" variant="ghost" className="h-7 w-7" disabled={index === nodes.length - 1 || busyId === node.id} onClick={() => move(index, 1)} title="下移">
                              <ArrowDown className="h-3.5 w-3.5" />
                            </Button>
                          </div>
                        </TableCell>
                        <TableCell className="space-x-1 text-right whitespace-nowrap">
                          <Button size="sm" variant="outline" onClick={() => openEdit(node)}>
                            <Pencil className="mr-1 h-3.5 w-3.5" /> 编辑
                          </Button>
                          <Button size="sm" variant="outline" onClick={() => setDeleting(node)}>
                            <Trash2 className="mr-1 h-3.5 w-3.5" /> 删除
                          </Button>
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </div>
          </CardContent>
        </Card>
      )}

      <p className="text-sm text-muted-foreground">
        外部节点会合并进所有用户的订阅（Clash 与链接格式），停用后立即不再下发。列表不展示 uuid、密码等凭据，完整配置只在编辑框里出现。
      </p>

      <Dialog open={!!form} onOpenChange={open => !open && setForm(null)}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle>{form?.mode === 'create' ? '加外部节点' : `编辑外部节点「${form?.node?.name}」`}</DialogTitle>
            <DialogDescription>粘贴单个 Clash 节点配置（JSON 对象）。名称以这里填的为准，config 里的 name 会被覆盖。</DialogDescription>
          </DialogHeader>
          {form && (
            <div className="space-y-3">
              <div className="space-y-1">
                <Label>名称</Label>
                <Input value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} placeholder="如 🇯🇵日本东京01" />
              </div>
              <div className="space-y-1">
                <Label>config（Clash 节点 JSON）</Label>
                <Textarea
                  value={form.configText}
                  onChange={e => setForm({ ...form, configText: e.target.value })}
                  placeholder={CONFIG_PLACEHOLDER}
                  rows={14}
                  className="font-mono text-xs"
                  spellCheck={false}
                />
              </div>
              <div className="flex items-center gap-2">
                <Switch checked={form.enabled} onCheckedChange={checked => setForm({ ...form, enabled: checked })} />
                <Label>启用（下发到订阅）</Label>
              </div>
            </div>
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setForm(null)}>
              取消
            </Button>
            <Button onClick={submitForm} disabled={createMutation.isPending || updateMutation.isPending}>
              保存
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <AlertDialog open={!!deleting} onOpenChange={open => !open && setDeleting(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>删除外部节点「{deleting?.name}」？</AlertDialogTitle>
            <AlertDialogDescription>删除后所有用户的订阅里都不再有这个节点，配置凭据一并移除，不可恢复。只想暂时下线的话用停用开关。</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>取消</AlertDialogCancel>
            <AlertDialogAction
              onClick={async () => {
                if (!deleting) return
                try {
                  await deleteMutation.mutateAsync(deleting.id)
                  toast.success('外部节点已删除')
                } catch (err) {
                  toast.error(getExternalNodeErrorMessage(err))
                }
                setDeleting(null)
              }}
            >
              删除
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}
