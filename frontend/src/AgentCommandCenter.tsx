import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { agentWorkflowsService } from './services/agentWorkflows'
import type { WorkflowRun, WorkflowTask } from './services/api/types'
import type { ScreenProduct } from './services/api/adapters'

type Props = { products: ScreenProduct[] }
type State = 'Waiting' | 'Running' | 'Completed' | 'Failed'
type AgentNode = { key: string; name: string; role: string; icon: string; x: number; y: number }
const nodes: AgentNode[] = [
  { key: 'inventory_review', name: 'Inventory Agent', role: 'Retrieve stock and identify low-stock products', icon: '▦', x: 35, y: 210 },
  { key: 'sales_review', name: 'Sales Analysis Agent', role: 'Analyze recorded product sales', icon: '⌁', x: 555, y: 210 },
  { key: 'demand_forecast', name: 'Forecasting Agent', role: 'Use the configured demand forecast service', icon: '↗', x: 295, y: 310 },
  { key: 'replenishment_decision', name: 'Decision Agent', role: 'Prepare deterministic replenishment proposals', icon: '🛒', x: 295, y: 500 },
  { key: 'recommendation_validation', name: 'Validation Agent', role: 'Validate proposals against business constraints', icon: '✓', x: 555, y: 500 },
  { key: 'procurement_preparation', name: 'Procurement Agent', role: 'Prepare validated proposals for human review', icon: '▤', x: 35, y: 500 },
]
const statusStyle: Record<State, string> = { Waiting: 'bg-elevated text-muted', Running: 'bg-intelligence text-ai', Completed: 'bg-positive text-accent', Failed: 'bg-negative text-danger' }
function AgentGlyph({ children }: { children: ReactNode }) { return <span aria-hidden="true" className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-positive text-accent">{children}</span> }
function Control({ children, onClick, disabled = false, primary = false }: { children: ReactNode; onClick: () => void; disabled?: boolean; primary?: boolean }) { return <button disabled={disabled} onClick={onClick} className={`inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border px-3 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-40 ${primary ? 'border-accent/40 bg-primary text-white hover:bg-primary-hover' : 'border-stroke bg-surface text-soft hover:bg-inset'}`}>{children}</button> }
function StatePill({ state }: { state: State }) { return <span className={`inline-flex items-center gap-1.5 rounded px-2 py-1 text-xs font-medium ${statusStyle[state]}`}><span className="h-1.5 w-1.5 rounded-full bg-current"/>{state}</span> }
function InspectorField({ label, value }: { label: string; value: string }) { return <div><p className="text-xs font-semibold tracking-wider text-muted">{label}</p><p className="mt-1.5 break-words text-sm leading-6 text-soft">{value}</p></div> }
const stateFor = (task?: WorkflowTask): State => !task || task.status === 'queued' || task.status === 'skipped' ? 'Waiting' : task.status === 'running' ? 'Running' : task.status === 'succeeded' ? 'Completed' : 'Failed'

export default function AgentCommandCenter({ products }: Props) {
  const [runs, setRuns] = useState<WorkflowRun[]>([])
  const [selectedRunId, setSelectedRunId] = useState('')
  const [tasks, setTasks] = useState<WorkflowTask[]>([])
  const [selectedTask, setSelectedTask] = useState(0)
  const [selectedProducts, setSelectedProducts] = useState<string[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [zoom, setZoom] = useState(1)
  const [consoleOpen, setConsoleOpen] = useState(true)
  const [ioTab, setIoTab] = useState<'Input' | 'Output'>('Output')
  const viewport = useRef<HTMLDivElement>(null)
  const selectedRun = runs.find(run => run.workflow_id === selectedRunId) || null
  const refresh = async (runId = selectedRunId) => {
    try {
      const history = await agentWorkflowsService.history(25)
      setRuns(history.items)
      if (!runId && history.items.length) runId = history.items[0].workflow_id
      if (runId) {
        const [run, taskRows] = await Promise.all([agentWorkflowsService.get(runId), agentWorkflowsService.tasks(runId)])
        setSelectedRunId(run.workflow_id)
        setRuns(current => [run, ...current.filter(item => item.workflow_id !== run.workflow_id)])
        setTasks(taskRows)
      } else setTasks([])
      setError('')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to retrieve workflow data.')
    }
  }
  useEffect(() => { void refresh('') }, [])
  useEffect(() => {
    if (!selectedRun || !['queued', 'running'].includes(selectedRun.status)) return
    const timer = window.setInterval(() => { void refresh(selectedRun.workflow_id) }, 3000)
    return () => window.clearInterval(timer)
  }, [selectedRun?.workflow_id, selectedRun?.status])
  const start = async () => {
    if (!selectedProducts.length || selectedProducts.length > 100) return
    setLoading(true); setError('')
    try {
      const run = await agentWorkflowsService.start(selectedProducts)
      setSelectedRunId(run.workflow_id)
      setRuns(current => [run, ...current.filter(item => item.workflow_id !== run.workflow_id)])
      setTasks([])
      await refresh(run.workflow_id)
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Unable to start replenishment workflow.') }
    finally { setLoading(false) }
  }
  const taskFor = (key: string) => tasks.find(task => task.task_key === key)
  const selectedNode = nodes[selectedTask]
  const selectedRecord = taskFor(selectedNode.key)
  const taskState = stateFor(selectedRecord)
  const events = useMemo(() => [...tasks].sort((a, b) => a.sequence_number - b.sequence_number).filter(task => task.status !== 'queued').map(task => ({
    key: task.id, agent: task.agent_name, status: task.status, time: task.completed_at || task.started_at || task.updated_at,
    message: task.failure?.message || (task.output ? 'Structured task result persisted.' : `${task.task_key} ${task.status}.`),
  })), [tasks])
  const fit = () => { if (viewport.current) setZoom(Math.min(1, Math.max(.65, (viewport.current.clientWidth - 16) / 800))) }
  const displayValue = (value: unknown) => value == null ? 'No output is available for this task.' : JSON.stringify(value, null, 2)
  const graphEdges = [
    { from: 0, to: 2, path: 'M245 277 C275 277 265 377 290 377' },
    { from: 1, to: 2, path: 'M555 277 C525 277 535 377 510 377' },
    { from: 2, to: 3, path: 'M400 444 V495' },
    { from: 3, to: 4, path: 'M505 567 H550' },
    { from: 4, to: 5, path: 'M555 634 H245' },
  ]
  return <div className="space-y-5">
    <div className="flex flex-wrap items-center justify-between gap-4"><div><div className="mb-2 flex items-center gap-2 text-xs font-medium tracking-wide text-accent"><span className="h-1.5 w-1.5 rounded-full bg-accent"/>MULTI-AGENT ORCHESTRATION<span className="text-muted">/</span><span className="font-mono text-muted">{selectedRun?.workflow_id.slice(0, 8) || '—'}</span></div><h1 className="text-[27px] font-semibold tracking-[-.8px]">Agent Command Center</h1><p className="mt-1 text-sm text-muted">Six sequential agents. Workflow status and outputs are loaded from the backend.</p></div><Control primary onClick={()=>void start()} disabled={loading||!selectedProducts.length}><span>{loading?'Starting…':'Start workflow'}</span></Control></div>
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-stroke bg-positive px-4 py-3"><div className="flex min-w-0 flex-wrap items-center gap-3"><span className="rounded-lg border border-stroke bg-surface p-2 text-accent">⇢</span><div><p className="text-sm font-semibold text-accent">Replenishment workflow <span className="ml-2 rounded border border-accent/35 px-1.5 py-0.5 text-xs font-medium">HUMAN APPROVAL REQUIRED</span></p><p className="mt-1 text-sm text-muted">Agents prepare and validate proposals; no agent approves or executes purchase orders.</p></div></div><div className="flex flex-wrap items-center gap-2"><select aria-label="Workflow history" value={selectedRunId} onChange={event=>{setSelectedRunId(event.target.value);void refresh(event.target.value)}} className="min-h-10 max-w-[260px] rounded-lg border border-stroke bg-surface px-3 text-sm"><option value="">Select workflow history</option>{runs.map(run=><option key={run.workflow_id} value={run.workflow_id}>{run.workflow_id.slice(0,8)} · {run.status}</option>)}</select><select aria-label="Products to analyze" multiple value={selectedProducts} onChange={event=>setSelectedProducts(Array.from(event.target.selectedOptions,option=>option.value))} className="min-h-10 max-w-[280px] rounded-lg border border-stroke bg-surface px-3 text-sm">{products.map(product=><option key={product.apiId} value={product.id}>{product.name} · {product.id}</option>)}</select></div></div>
    {error&&<p role="alert" className="rounded-lg border border-danger/40 bg-negative p-3 text-sm text-danger">{error}</p>}
    <div className="grid items-start gap-4 min-[1380px]:grid-cols-[minmax(0,1fr)_280px]">
      <section aria-label="Agent orchestration canvas" className="min-w-0 overflow-hidden rounded-xl border border-stroke bg-surface bg-panel-sheen shadow-panel">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-stroke px-4 py-3"><div className="flex items-center gap-2"><span aria-hidden="true">⇢</span><h2 className="text-sm font-semibold">Workflow graph</h2><span className="rounded bg-inset px-2 py-1 text-xs text-muted">6 agents</span></div><div role="status" className="flex items-center gap-2 text-sm"><span className={`h-1.5 w-1.5 rounded-full ${selectedRun?.status==='running'?'bg-ai motion-safe:animate-pulse':'bg-accent'}`}/>{selectedRun?.status||'No workflow selected'}</div></div>
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-stroke bg-inset px-4 py-2"><span className="text-sm text-muted">Inventory → Sales → Forecast → Decision → Validation → Procurement</span><div className="flex items-center gap-1"><Control onClick={()=>setZoom(value=>Math.max(.65,+(value-.1).toFixed(2)))}>−</Control><span className="w-10 text-center text-xs text-muted">{Math.round(zoom*100)}%</span><Control onClick={()=>setZoom(value=>Math.min(1.4,+(value+.1).toFixed(2)))}>+</Control><Control onClick={fit}>Fit</Control></div></div>
        <div ref={viewport} tabIndex={0} aria-label="Scrollable workflow graph. Select an agent for persisted task data." className="overflow-auto bg-inset p-2" style={{backgroundImage:'radial-gradient(#253943 .8px, transparent .8px)',backgroundSize:'18px 18px'}}><div className="relative mx-auto" style={{width:800*zoom,height:745*zoom}}><div className="absolute left-0 top-0 h-[745px] w-[800px] origin-top-left" style={{transform:`scale(${zoom})`}}><svg viewBox="0 0 800 745" className="pointer-events-none absolute inset-0 h-full w-full overflow-visible" aria-label="Sequential agent task dependencies" role="img">{graphEdges.map((edge,index)=><path key={index} d={edge.path} fill="none" stroke={stateFor(taskFor(nodes[edge.from].key))==='Completed'?'#5ee9b0':'#526a77'} strokeWidth="2" markerEnd="url(#gb-workflow-arrow)"/>)}<defs><marker id="gb-workflow-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto"><path d="M0 0 10 5 0 10Z" fill="#5ee9b0"/></marker></defs></svg>{nodes.map((node,index)=>{const state=stateFor(taskFor(node.key));const chosen=selectedTask===index;return <button key={node.key} aria-label={`${node.name}: ${state}. Inspect task.`} aria-pressed={chosen} onClick={()=>setSelectedTask(index)} className={`absolute flex h-[134px] w-[210px] flex-col rounded-xl border bg-surface p-3 text-left transition-[border-color,box-shadow] ${state==='Running'?'border-ai/40 shadow-[0_0_0_3px_#15353e,0_4px_16px_#22d3ee14]':state==='Failed'?'border-danger/40':'border-stroke'} ${chosen?'ring-2 ring-accent/60 ring-offset-[3px] ring-offset-inset':'hover:ring-2 hover:ring-accent/20'}`} style={{left:node.x,top:node.y}}><div className="flex w-full items-center gap-2"><AgentGlyph>{node.icon}</AgentGlyph><span className="text-sm font-semibold leading-4">{node.name}</span><span className="ml-auto h-1.5 w-1.5 rounded-full bg-current"/></div><p className="mt-2 text-sm leading-[18px] text-muted">{node.role}</p><p className="mt-1 w-full truncate text-sm text-muted">{taskFor(node.key)?.failure?.message||taskFor(node.key)?.task_key||'Awaiting task record'}</p><div className="mt-auto flex w-full items-center justify-between"><StatePill state={state}/><span className="font-mono text-xs text-muted">0{index+1}</span></div></button>})}</div></div></div>
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-stroke px-4 py-3"><p className="text-xs text-muted">Task status changes only after backend task events are persisted.</p><div className="flex flex-wrap items-center gap-3">{(['Completed','Running','Waiting','Failed'] as State[]).map(state=><span key={state} className="flex items-center gap-1.5 text-xs text-muted"><i className="h-1.5 w-1.5 rounded-full" style={{background:state==='Completed'?'#5ee9b0':state==='Running'?'#67d7e8':state==='Failed'?'#fb929e':'#839ba8'}}/>{state}</span>)}</div></div>
      </section>
      <aside aria-label="Selected agent inspector" className="min-w-0 overflow-hidden rounded-xl border border-stroke bg-surface"><div className="flex items-center justify-between border-b border-stroke px-4 py-4"><h2 className="text-sm font-semibold">Agent inspector</h2><span className="font-mono text-xs text-muted">TASK 0{selectedTask+1}</span></div><div className="space-y-5 p-4"><div><div className="mb-3"><AgentGlyph>{selectedNode.icon}</AgentGlyph></div><h3 className="text-base font-semibold leading-6">{selectedNode.name}</h3><p className="mt-1 text-sm leading-6 text-muted">{selectedNode.role}</p><div className="mt-3"><StatePill state={taskState}/></div></div><div className="space-y-4 border-y border-stroke py-4"><InspectorField label="TASK" value={selectedNode.key}/><InspectorField label="STARTED" value={selectedRecord?.started_at?new Date(selectedRecord.started_at).toLocaleString():'Not started'}/><InspectorField label="COMPLETED" value={selectedRecord?.completed_at?new Date(selectedRecord.completed_at).toLocaleString():'Not completed'}/></div><div><div role="tablist" aria-label="Persisted task data" className="mb-3 grid grid-cols-2 rounded-lg bg-inset p-1">{(['Input','Output'] as const).map(tab=><button key={tab} role="tab" aria-selected={ioTab===tab} onClick={()=>setIoTab(tab)} className={`min-h-11 rounded-md text-sm ${ioTab===tab?'bg-surface font-medium text-accent shadow-sm':'text-muted'}`}>{tab} JSON</button>)}</div><div role="tabpanel" className="overflow-hidden rounded-lg border border-stroke bg-inset"><div className="border-b border-stroke px-3 py-2 text-xs text-muted">{ioTab==='Input'?'Workflow context':'Persisted task output'}</div><pre className="max-h-[380px] overflow-auto whitespace-pre-wrap break-all p-3 font-mono text-sm leading-6 text-code">{ioTab==='Input'?displayValue(selectedRun?{workflow_id:selectedRun.workflow_id,workflow_type:selectedRun.workflow_type,status:selectedRun.status}:null):displayValue(selectedRecord?.output||selectedRecord?.failure)}</pre></div></div><p className="text-sm leading-6 text-muted">Procurement preparation cannot approve or execute purchase orders. Human approval remains mandatory.</p></div></aside>
    </div>
    <section className="overflow-hidden rounded-xl border border-stroke bg-console text-ink" aria-label="Workflow execution console"><button onClick={()=>setConsoleOpen(open=>!open)} aria-expanded={consoleOpen} className="flex min-h-14 w-full items-center justify-between gap-3 px-5 text-left"><span className="flex items-center gap-3"><span aria-hidden="true">›_</span><span className="text-sm font-medium">Execution console</span><span className="rounded bg-elevated px-2 py-1 font-mono text-xs text-muted">{events.length} task records</span></span><span className="text-xs text-muted">{selectedRun?.workflow_id.slice(0,8)||'No workflow selected'}</span></button>{consoleOpen&&<div className="max-h-[285px] overflow-auto border-t border-stroke px-4 py-3 font-mono text-sm"><div role="log" aria-label="Persisted workflow task records" aria-live="polite">{events.length?events.map(event=><div key={event.key} className="grid gap-x-3 gap-y-1 border-b border-stroke px-1 py-3 last:border-0 sm:grid-cols-[180px_170px_100px_1fr]"><time className="text-muted">{new Date(event.time).toLocaleString()}</time><span className="text-ink">{event.agent}</span><span className={event.status==='failed'?'text-danger':event.status==='running'?'text-ai':'text-accent'}>{event.status.toUpperCase()}</span><span className="leading-6 text-muted">{event.message}</span></div>):<p className="px-1 py-5 text-muted">No task records were returned for this workflow.</p>}</div></div>}<div className="flex flex-wrap justify-between gap-2 border-t border-stroke px-5 py-2 text-xs text-muted"><span>{selectedRun?.status==='interrupted'?'Execution interrupted; automatic resume is disabled.':selectedRun?.error||selectedRun?.status||'Select products and start a workflow.'}</span><span>Persisted backend state</span></div></section>
  </div>
}
