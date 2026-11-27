import { useEffect, useRef, useState, type ReactNode } from 'react'

type State = 'Waiting' | 'Running' | 'Completed' | 'Failed' | 'Human approval required'
type GlyphName = 'supervisor' | 'inventory' | 'sales' | 'demand' | 'reorder' | 'validator' | 'play' | 'pause' | 'reset' | 'check' | 'arrow' | 'observe' | 'console' | 'chevron'
function Glyph({ name, size = 18 }: { name: GlyphName; size?: number }) {
  const paths: Record<GlyphName, ReactNode> = {
    supervisor: <><rect x="4" y="7" width="16" height="13" rx="4"/><path d="M12 3v4M8 12h.01M16 12h.01M9 16h6M1 11v5m22-5v5"/></>,
    inventory: <><path d="m12 3 9 5-9 5-9-5 9-5ZM3 8v9l9 5 9-5V8M12 13v9m-5-17 10 6"/></>,
    sales: <path d="M4 3v18h17M9 15v-4m5 4V5m5 10V8"/>,
    demand: <><path d="m3 17 6-6 4 4 8-10M15 5h6v6"/><path d="M3 5h3M4.5 3.5v3"/></>,
    reorder: <><path d="M2 3h3l3 13h11l3-9H6"/><circle cx="9" cy="21" r="1"/><circle cx="18" cy="21" r="1"/></>,
    validator: <><path d="M12 3 3 7v5c0 5 9 9 9 9s9-4 9-9V7l-9-4Z"/><path d="m8 12 3 3 5-6"/></>,
    play: <path d="m8 4 12 8-12 8V4Z"/>,
    pause: <path d="M8 5v14M16 5v14"/>,
    reset: <><path d="M3 10a9 9 0 1 1 1 7M3 3v7h7"/></>,
    check: <path d="m5 12 4 4L19 6"/>,
    arrow: <path d="M4 12h16m-6-6 6 6-6 6"/>,
    observe: <><path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/></>,
    console: <><path d="m5 7 5 5-5 5M13 17h6"/><rect x="2" y="2" width="20" height="20" rx="4"/></>,
    chevron: <path d="m6 9 6 6 6-6"/>,
  }
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">{paths[name]}</svg>
}

const nodes: { name: string; short: string; icon: GlyphName; role: string; task: string; x: number; y: number; tool: string[] }[] = [
  { name: 'Manager / Supervisor Agent', short: 'Manager / Supervisor', icon: 'supervisor', role: 'Coordinate all six agents', task: 'Delegate parallel analysis', x: 295, y: 32, tool: ['delegate_tasks', 'replan_flow'] },
  { name: 'Inventory Agent', short: 'Inventory Agent', icon: 'inventory', role: 'Monitor stock health', task: 'Scan 1,248 product records', x: 35, y: 210, tool: ['inventory_lookup', 'stock_analysis'] },
  { name: 'Sales Analysis Agent', short: 'Sales Analysis Agent', icon: 'sales', role: 'Analyze sales patterns', task: 'Analyze product-level sales', x: 555, y: 210, tool: ['sales_query', 'category_analysis'] },
  { name: 'Demand Prediction Agent', short: 'Demand Prediction', icon: 'demand', role: 'Estimate product demand', task: 'Run Gradient Boosting model', x: 295, y: 310, tool: ['feature_pipeline', 'model_predict'] },
  { name: 'Reorder Agent', short: 'Reorder Agent', icon: 'reorder', role: 'Propose order quantities', task: 'Calculate order quantities', x: 295, y: 500, tool: ['quantity_calculator', 'order_builder'] },
  { name: 'Risk / Validator Agent', short: 'Risk / Validator', icon: 'validator', role: 'Enforce business rules', task: 'Check quantity and risk policy', x: 555, y: 500, tool: ['business_rules', 'risk_assessment'] },
]
const stages = ['Analyze', 'Predict', 'Decide', 'Validate', 'Act', 'Observe', 'Replan']
const stageAt = [0, 0, 0, 0, 1, 2, 3, 3, 6, 2, 3, 3, 4, 5, 5]
type ConsoleEvent = { time: string; agent: string; status: State; message: string; step: number }
const eventScript: { agent: number; status: State; message: string }[][] = [
  [],
  [{ agent: 0, status: 'Running', message: 'WF-2084 initiated · replenish Organic Whole Milk (PRD-001).' }],
  [{ agent: 1, status: 'Running', message: 'Inventory scan started.' }, { agent: 2, status: 'Running', message: 'Sales analysis started in parallel.' }],
  [{ agent: 1, status: 'Completed', message: '1,248 products scanned · 24 milk units on hand · reorder level 50.' }],
  [{ agent: 2, status: 'Completed', message: 'Sales features delivered; both analysis branches merged.' }, { agent: 3, status: 'Running', message: 'Estimating product-level demand using Gradient Boosting.' }],
  [{ agent: 3, status: 'Completed', message: 'Demand estimate: 138 units · safety buffer: 6 units.' }, { agent: 4, status: 'Running', message: 'Building initial replenishment proposal.' }],
  [{ agent: 4, status: 'Completed', message: 'Initial proposal: 300 units · $1,350. Sent to validator.' }, { agent: 5, status: 'Running', message: 'Checking QTY-002 and budget constraints.' }],
  [{ agent: 5, status: 'Failed', message: 'REJECTED · 300 units > 150-unit limit; $1,350 > $1,000 budget.' }],
  [{ agent: 0, status: 'Running', message: 'Replanning triggered. Validator feedback routed to Supervisor.' }],
  [{ agent: 4, status: 'Running', message: 'Revised constraints received. 138 demand − 24 stock + 6 buffer = 120 units.' }],
  [{ agent: 4, status: 'Completed', message: 'Revised proposal: 120 units · $540 · revision 2.' }, { agent: 5, status: 'Running', message: 'Revalidating quantity, product status, supplier, and budget.' }],
  [{ agent: 5, status: 'Human approval required', message: 'All business rules passed. Human sign-off required after rejected proposal.' }],
  [{ agent: 5, status: 'Completed', message: 'Human approved revision 2. Simulated order execution started.' }],
  [{ agent: 0, status: 'Running', message: 'Simulated execution complete. Observing projected stock: 144 units.' }],
  [{ agent: 0, status: 'Completed', message: 'Observation healthy. Workflow complete · 1 replan · no real order placed.' }],
]
function nodeState(index: number, step: number): State {
  if (step === 0) return 'Waiting'
  if (index === 0) return step === 14 ? 'Completed' : 'Running'
  if (index === 1) return step < 2 ? 'Waiting' : step === 2 ? 'Running' : 'Completed'
  if (index === 2) return step < 2 ? 'Waiting' : step < 4 ? 'Running' : 'Completed'
  if (index === 3) return step < 4 ? 'Waiting' : step === 4 ? 'Running' : 'Completed'
  if (index === 4) return step < 5 ? 'Waiting' : step === 5 || step === 9 ? 'Running' : 'Completed'
  return step < 6 || step === 9 ? 'Waiting' : step === 6 || step === 10 ? 'Running' : step === 7 || step === 8 ? 'Failed' : step === 11 ? 'Human approval required' : 'Completed'
}
const ink: Record<State, string> = { Waiting: '#839ba8', Running: '#67d7e8', Completed: '#5ee9b0', Failed: '#fb929e', 'Human approval required': '#f5c477' }
function StatePill({ state, paused = false }: { state: State; paused?: boolean }) {
  const styles: Record<State, string> = { Waiting: 'bg-elevated text-muted', Running: 'bg-intelligence text-ai', Completed: 'bg-positive text-accent', Failed: 'bg-negative text-danger', 'Human approval required': 'bg-caution text-warning' }
  return <span className={`inline-flex items-center gap-1.5 rounded px-2 py-1 text-xs font-medium ${styles[state]}`}><span className={`h-1.5 w-1.5 rounded-full bg-current ${state === 'Running' && !paused ? 'motion-safe:animate-pulse' : ''}`}/>{state === 'Running' && paused ? 'Paused' : state === 'Human approval required' ? 'Approval required' : state}</span>
}
function Control({ children, onClick, disabled = false, primary = false, label }: { children: ReactNode; onClick: () => void; disabled?: boolean; primary?: boolean; label?: string }) {
  return <button aria-label={label} disabled={disabled} onClick={onClick} className={`inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border px-3 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-40 ${primary ? 'border-accent/40 bg-primary text-white hover:bg-primary-hover' : 'border-stroke bg-surface text-soft hover:bg-inset'}`}>{children}</button>
}

export default function AgentCommandCenter() {
  const [step, setStep] = useState(0)
  const [running, setRunning] = useState(false)
  const [speed, setSpeed] = useState(1)
  const [selected, setSelected] = useState(0)
  const [events, setEvents] = useState<ConsoleEvent[]>([])
  const [consoleOpen, setConsoleOpen] = useState(true)
  const [ioTab, setIoTab] = useState<'Input' | 'Output'>('Output')
  const [zoom, setZoom] = useState(1)
  const viewport = useRef<HTMLDivElement>(null)
  const consoleEnd = useRef<HTMLDivElement>(null)
  const paused = !running && step > 0 && step < 14 && step !== 11
  const status = step === 0 ? 'Ready to simulate' : step === 14 ? 'Completed' : step === 11 ? 'Awaiting your approval' : paused ? 'Paused' : 'Simulation running'
  useEffect(() => {
    if (!running || step === 0 || step >= 14 || step === 11) return
    const timer = window.setTimeout(() => setStep(s => s + 1), (step === 7 || step === 8 ? 3200 : 2200) / speed)
    return () => window.clearTimeout(timer)
  }, [running, step, speed])
  useEffect(() => {
    if (step === 0) { setEvents([]); return }
    const time = new Date().toLocaleTimeString('en-GB')
    setEvents(previous => [...previous, ...eventScript[step].map(event => ({ ...event, time, agent: nodes[event.agent].short, step }))])
    if (step === 14) setRunning(false)
  }, [step])
  useEffect(() => {
    const container = consoleEnd.current?.parentElement
    if (consoleOpen && container) container.scrollTop = container.scrollHeight
  }, [events, consoleOpen])
  const run = () => { setEvents([]); setStep(1); setRunning(true); setSelected(0) }
  const reset = () => { setRunning(false); setStep(0); setSelected(0) }
  const fit = () => { if (viewport.current) setZoom(Math.min(1, Math.max(.65, (viewport.current.clientWidth - 16) / 800))) }
  const revised = step >= 9
  const agent = nodes[selected]
  const state = nodeState(selected, step)
  const currentTask = (index: number) => {
    const s = nodeState(index, step)
    if (s === 'Waiting') return 'Waiting for upstream results'
    if (index === 0) return step === 8 ? 'Replanning rejected proposal' : step === 14 ? 'Cycle complete · 1 replan' : step >= 9 ? 'Supervising revised execution' : 'Coordinating parallel agents'
    if (index === 4) return revised ? 'Revision 2 · 120 units / $540' : step >= 6 ? 'Revision 1 · 300 units / $1,350' : 'Calculate replenishment quantity'
    if (index === 5) return s === 'Failed' ? 'QTY-002 · excessive quantity' : step === 11 ? 'Rules passed · human sign-off' : s === 'Completed' ? 'Revision 2 approved · all checks passed' : 'Validate quantity & order budget'
    if (s === 'Completed') return index === 1 ? '24 units available · 42 low stock' : index === 2 ? 'Sales features delivered' : '138 units estimated demand'
    return nodes[index].task
  }
  const input = [
    { request: 'Replenish low-stock products', store_id: 'STR-001', feedback: step >= 8 ? { rule: 'QTY-002', max_units: 150, max_cost: 1000 } : null },
    { source: 'Supervisor', store_id: 'STR-001', product_id: 'PRD-001', scan_products: 1248 },
    { source: 'Supervisor', category: 'Dairy & Eggs', product_id: 'PRD-001', features: ['recent_sales', 'unit_price', 'category'] },
    { sources: ['Inventory', 'Sales Analysis'], product_id: 'PRD-001', stock: 24, model: 'Gradient Boosting', prediction_type: 'product_level' },
    { source: revised ? 'Supervisor / replan' : 'Demand Prediction', estimated_demand: 138, on_hand: 24, safety_buffer: 6, max_quantity: revised ? 150 : null },
    { source: 'Reorder', revision: revised ? 2 : 1, quantity: revised ? 120 : 300, unit_price: 4.5, cost: revised ? 540 : 1350, quantity_limit: 150, budget_limit: 1000 },
  ][selected]
  const output = [
    { workflow_id: 'WF-2084', mode: 'simulation', delegated: ['Inventory', 'Sales Analysis'], replans: step >= 8 ? 1 : 0, status },
    { product_id: 'PRD-001', on_hand: 24, reorder_level: 50, products_scanned: 1248, low_stock_count: 42 },
    { product_id: 'PRD-001', category: 'Dairy & Eggs', category_growth_pct: 12.3, features_ready: true },
    { product_id: 'PRD-001', estimated_units: 138, model: 'Gradient Boosting', model_r_squared: 0.946 },
    { product_id: 'PRD-001', revision: revised ? 2 : 1, quantity: revised ? 120 : 300, estimated_cost: revised ? 540 : 1350, calculation: revised ? '138 - 24 + 6 = 120' : 'initial excessive proposal (test scenario)' },
    { passed: step >= 11, quantity_check: revised ? 'passed' : 'failed', budget_check: revised ? 'passed' : 'failed', human_approved: step >= 12, replan_required: step === 7 || step === 8 },
  ][selected]
  const edgeState = (id: string): State => {
    if (step === 0) return 'Waiting'
    if (id === 'delegate-inv' || id === 'delegate-sales') return step <= 2 ? 'Running' : 'Completed'
    if (id === 'inventory-demand') return step < 3 ? 'Waiting' : step === 3 || step === 4 ? 'Running' : 'Completed'
    if (id === 'sales-demand') return step < 4 ? 'Waiting' : step === 4 ? 'Running' : 'Completed'
    if (id === 'demand-reorder') return step < 5 ? 'Waiting' : step === 5 ? 'Running' : 'Completed'
    if (id === 'reorder-validator') return step < 6 || step === 9 ? 'Waiting' : step === 7 || step === 8 ? 'Failed' : step === 6 || step === 10 ? 'Running' : step === 11 ? 'Human approval required' : 'Completed'
    if (id === 'feedback' || id === 'rejected') return step < 7 ? 'Waiting' : step === 7 ? 'Failed' : step === 8 ? 'Running' : 'Completed'
    if (id === 'revision') return step < 9 ? 'Waiting' : step === 9 ? 'Running' : 'Completed'
    if (id === 'execute') return step < 12 ? 'Waiting' : step === 12 ? 'Running' : 'Completed'
    if (id === 'observe') return step < 13 ? 'Waiting' : step === 13 ? 'Running' : 'Completed'
    return step >= 14 ? 'Completed' : 'Waiting'
  }
  const edges = [
    { id: 'delegate-inv', d: 'M345 166 V180 Q345 190 330 190 H155 Q140 190 140 205', label: 'Delegate stock analysis', x: 230, y: 181 },
    { id: 'delegate-sales', d: 'M455 166 V180 Q455 190 470 190 H645 Q660 190 660 205', label: 'Delegate sales analysis', x: 570, y: 181 },
    { id: 'inventory-demand', d: 'M245 277 C275 277 265 377 290 377', label: 'Stock data', x: 200, y: 389 },
    { id: 'sales-demand', d: 'M555 277 C525 277 535 377 510 377', label: 'Sales features', x: 608, y: 389 },
    { id: 'demand-reorder', d: 'M400 444 V495', label: 'Demand estimate', x: 469, y: 475 },
    { id: 'reorder-validator', d: 'M505 567 H550', label: '', x: 0, y: 0 },
    { id: 'execute', d: 'M660 634 V665', label: '', x: 0, y: 0 },
    { id: 'observe', d: 'M555 690 H510', label: '', x: 0, y: 0 },
    { id: 'replan-observe', d: 'M295 690 H250', label: '', x: 0, y: 0 },
    { id: 'rejected', d: 'M710 634 V638 Q710 648 698 648 H152 Q140 648 140 661', label: 'Rejected proposal → replan', x: 390, y: 651 },
    { id: 'feedback', d: 'M140 666 V470 Q140 452 120 452 H32 Q15 452 15 434 V28 Q15 12 32 12 H380 Q400 12 400 27', label: 'REPLAN / VALIDATOR FEEDBACK', x: 166, y: 438 },
    { id: 'revision', d: 'M295 99 H275 Q265 99 265 113 V549 Q265 567 290 567', label: 'Revised constraints', x: 174, y: 553 },
  ]
  return <div className="space-y-5">
    <div className="flex flex-wrap items-center justify-between gap-4">
      <div><div className="mb-2 flex items-center gap-2 text-xs font-medium tracking-wide text-accent"><span className="h-1.5 w-1.5 rounded-full bg-accent"/>MULTI-AGENT ORCHESTRATION<span className="text-muted">/</span><span className="font-mono text-muted">WF-2084</span></div><h1 className="text-[27px] font-semibold tracking-[-.8px]">Agent Command Center</h1><p className="mt-1 text-sm text-muted">Six specialized agents. One coordinated operational brain.</p></div>
      <Control primary onClick={run} disabled={step > 0 && step < 14}><Glyph name="play" size={16}/>{step === 14 ? 'Run demo again' : 'Run Demo Workflow'}</Control>
    </div>
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-stroke bg-positive px-4 py-3">
      <div className="flex items-center gap-3"><span className="rounded-lg border border-stroke bg-surface p-2 text-accent"><Glyph name="supervisor"/></span><div><p className="text-sm font-semibold text-accent">Autonomous replenishment <span className="ml-2 rounded border border-accent/35 px-1.5 py-0.5 text-xs font-medium">SIMULATION</span></p><p className="mt-1 text-sm text-muted">Organic Whole Milk · PRD-001 · rejection → replanning → human approval</p></div></div><span className="text-sm text-muted">No live agents or external actions</span>
    </div>
    <div className="grid items-start gap-4 min-[1380px]:grid-cols-[minmax(0,1fr)_280px]">
      <section aria-label="Agent orchestration canvas" className="min-w-0 overflow-hidden rounded-xl border border-stroke bg-surface bg-panel-sheen shadow-panel">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-stroke px-4 py-3"><div className="flex items-center gap-2"><Glyph name="supervisor" size={17}/><h2 className="text-sm font-semibold">Workflow graph</h2><span className="rounded bg-inset px-2 py-1 text-xs text-muted">6 agents</span></div><div role="status" className={`flex items-center gap-2 text-sm ${step === 11 ? 'text-warning' : 'text-muted'}`}><span className={`h-1.5 w-1.5 rounded-full ${step === 11 ? 'bg-warning' : running ? 'bg-ai motion-safe:animate-pulse' : 'bg-accent'}`}/>{status}</div></div>
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-stroke bg-inset px-4 py-2">
          <div className="flex flex-wrap items-center gap-2"><Control onClick={() => setRunning(r => !r)} disabled={step === 0 || step >= 14 || step === 11}><Glyph name={paused ? 'play' : 'pause'} size={15}/>{paused ? 'Resume' : 'Pause'}</Control><Control onClick={reset}><Glyph name="reset" size={15}/>Reset</Control><label className="flex min-h-11 items-center gap-2 pl-1 text-sm text-muted">Speed<select aria-label="Execution speed" value={speed} onChange={e => setSpeed(Number(e.target.value))} className="min-h-11 rounded-lg bg-transparent px-1 font-medium text-soft"><option value={.5}>0.5×</option><option value={1}>1×</option><option value={2}>2×</option></select></label></div>
          <div className="flex items-center gap-1"><Control onClick={() => setZoom(z => Math.max(.65, +(z - .1).toFixed(2)))} label="Zoom out">−</Control><span className="w-10 text-center text-xs text-muted">{Math.round(zoom * 100)}%</span><Control onClick={() => setZoom(z => Math.min(1.4, +(z + .1).toFixed(2)))} label="Zoom in">+</Control><Control onClick={fit}>Fit</Control></div>
        </div>
        <div ref={viewport} tabIndex={0} aria-label="Scrollable workflow graph. Use Tab to select agents." className="overflow-auto bg-inset p-2" style={{ backgroundImage: 'radial-gradient(#253943 .8px, transparent .8px)', backgroundSize: '18px 18px' }}>
          <div className="relative mx-auto" style={{ width: 800 * zoom, height: 745 * zoom }}>
            <div className="absolute left-0 top-0 h-[745px] w-[800px] origin-top-left" style={{ transform: `scale(${zoom})` }}>
              <svg viewBox="0 0 800 745" className="pointer-events-none absolute inset-0 h-full w-full overflow-visible" aria-label="Directed connections between agents, execution stages, and the Supervisor feedback loop" role="img">
                <defs>{Object.entries(ink).map(([s, color]) => <marker key={s} id={`gb-arrow-${s.replaceAll(' ', '-')}`} viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse"><path d="M0 0 10 5 0 10Z" fill={color}/></marker>)}</defs>
                {edges.map(edge => { const s = edgeState(edge.id); const active = s === 'Running'; return <g key={edge.id}><path d={edge.d} fill="none" stroke={ink[s]} strokeWidth={active ? 2 : 1.6} strokeDasharray={active || edge.id === 'feedback' || edge.id === 'revision' ? '5 5' : undefined} markerEnd={`url(#gb-arrow-${s.replaceAll(' ', '-')})`} className={active ? 'gb-data-flow' : ''} style={{ animationPlayState: running ? 'running' : 'paused', opacity: s === 'Waiting' ? .55 : 1 }}/>{active && running && <circle r="3" fill={ink[s]} className="gb-flow-particle"><animateMotion dur={`${2 / speed}s`} repeatCount="indefinite" path={edge.d}/></circle>}{edge.label && <g><rect x={edge.x - edge.label.length * 3.5} y={edge.y - 12} width={edge.label.length * 7} height="19" rx="4" fill="#0c151e"/><text x={edge.x} y={edge.y + 1} textAnchor="middle" fontFamily="DM Sans, sans-serif" fontSize="12" fill={s === 'Waiting' ? '#a4b7bf' : ink[s]}>{edge.label}</text></g>}</g> })}
              </svg>
              <span className="absolute left-[49px] top-[135px] rounded bg-inset px-2 py-1 text-xs font-medium tracking-wide text-muted">PARALLEL ANALYSIS</span>
              {nodes.map((n, index) => { const s = nodeState(index, step); const chosen = selected === index; return <button key={n.name} aria-label={`${n.name}: ${s}. Inspect agent.`} aria-pressed={chosen} onClick={() => setSelected(index)} className={`absolute flex h-[134px] w-[210px] flex-col rounded-xl border bg-surface p-3 text-left transition-[border-color,box-shadow] ${s === 'Running' ? 'border-ai/40 shadow-[0_0_0_3px_#15353e,0_4px_16px_#22d3ee14]' : s === 'Failed' ? 'border-danger/40 shadow-[0_3px_12px_#dc262610]' : s === 'Human approval required' ? 'border-warning/40 shadow-[0_3px_12px_#d9770610]' : s === 'Completed' ? 'border-accent/35' : 'border-stroke'} ${chosen ? 'ring-2 ring-accent/60 ring-offset-[3px] ring-offset-inset' : 'hover:ring-2 hover:ring-accent/20'}`} style={{ left: n.x, top: n.y }}>
                <div className="flex w-full items-center gap-2"><span className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-lg ${s === 'Failed' ? 'bg-negative text-danger' : s === 'Running' ? 'bg-intelligence text-ai' : 'bg-positive text-accent'}`}><Glyph name={n.icon} size={17}/></span><span className="text-sm font-semibold leading-4 tracking-[-.25px]">{n.short}</span><span className="ml-auto h-1.5 w-1.5 shrink-0 rounded-full" style={{ background: ink[s] }}/></div>
                <p className="mt-2 text-sm leading-[18px] text-muted">{n.role}</p><p className={`mt-1 w-full truncate text-sm ${s === 'Failed' ? 'text-danger' : 'text-muted'}`}>{currentTask(index)}</p>
                <div className="mt-auto flex w-full items-center justify-between"><StatePill state={s} paused={paused}/>{s === 'Completed' ? <span className="text-accent"><Glyph name="check" size={14}/></span> : <span className="font-mono text-xs text-muted">0{index + 1}</span>}</div>
                <span className="absolute -top-1 left-1/2 h-2 w-2 rounded-full border border-stroke bg-subtle"/><span className="absolute -bottom-1 left-1/2 h-2 w-2 rounded-full border border-stroke bg-subtle"/>
              </button> })}
              {[{ label: 'Replan', sub: step >= 8 ? '1 revision requested' : 'On validation failure', x: 35, icon: 'reset', s: step === 8 ? 'Running' : step >= 9 ? 'Completed' : 'Waiting' }, { label: 'Observe', sub: step >= 14 ? '144 projected units · healthy' : 'Monitor projected outcome', x: 295, icon: 'observe', s: step === 13 ? 'Running' : step >= 14 ? 'Completed' : 'Waiting' }, { label: 'Execute', sub: step >= 13 ? 'Demo order recorded' : 'Approved actions only', x: 555, icon: 'play', s: step === 12 ? 'Running' : step >= 13 ? 'Completed' : 'Waiting' }].map(n => <div key={n.label} className={`absolute top-[666px] flex h-[62px] w-[210px] items-center gap-3 rounded-lg border px-3 ${n.s === 'Running' ? 'border-ai/40 bg-intelligence' : n.s === 'Completed' ? 'border-accent/35 bg-positive' : 'border-stroke bg-inset'}`} style={{ left: n.x }}><span style={{ color: ink[n.s as State] }}><Glyph name={n.icon as GlyphName} size={18}/></span><div><p className="text-sm font-semibold">{n.label}</p><p className="mt-1 text-xs text-muted">{n.sub}</p></div></div>)}
            </div>
          </div>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-stroke px-4 py-3"><p className="text-xs text-muted">Select a node to inspect its inputs, tools, and outputs.</p><div className="flex flex-wrap items-center gap-3">{(['Completed', 'Running', 'Waiting', 'Failed'] as State[]).map(s => <span key={s} className="flex items-center gap-1.5 text-xs text-muted"><i className="h-1.5 w-1.5 rounded-full" style={{ background: ink[s] }}/>{s}</span>)}</div></div>
        <div className="flex flex-wrap items-center gap-1 border-t border-stroke bg-inset px-3 py-2">{stages.map((s, i) => <div key={s} className="flex items-center gap-1"><span aria-current={step > 0 && i === stageAt[step] ? 'step' : undefined} className={`rounded-md px-2 py-1.5 text-xs ${step > 0 && i === stageAt[step] ? 'bg-positive font-semibold text-accent' : 'text-muted'}`}>{s}</span>{i < 6 && <span className="text-muted">→</span>}</div>)}</div>
      </section>
      <aside aria-label="Selected agent inspector" className="min-w-0 overflow-hidden rounded-xl border border-stroke bg-surface">
        <div className="flex items-center justify-between border-b border-stroke px-4 py-4"><h2 className="text-sm font-semibold">Agent inspector</h2><span className="font-mono text-xs text-muted">AGT-0{selected + 1}</span></div>
        <div className="space-y-5 p-4">
          <div><div className="mb-3 flex h-10 w-10 items-center justify-center rounded-xl border border-stroke bg-positive text-accent"><Glyph name={agent.icon} size={22}/></div><h3 className="text-base font-semibold leading-6">{agent.name}</h3><p className="mt-1 text-sm leading-6 text-muted">{agent.role}</p><div className="mt-3"><StatePill state={state} paused={paused}/></div></div>
          <div className="space-y-4 border-y border-stroke py-4"><InspectorField label="CURRENT OPERATION" value={currentTask(selected)}/><div className="flex justify-between gap-2"><InspectorField label="DURATION" value={state === 'Waiting' ? 'Not started' : `${(Math.max(1, Math.min(step - [0, 1, 1, 3, 4, 5][selected], selected === 0 ? 14 : 4)) * 2.2).toFixed(1)}s (sim.)`}/><InspectorField label="EXECUTION" value={selected >= 4 && revised ? 'Revision 02' : 'Revision 01'}/></div></div>
          <div><p className="mb-2 text-xs font-semibold tracking-wider text-muted">TOOLS INVOKED</p><div className="flex flex-wrap gap-1.5">{agent.tool.map(t => <span key={t} className="break-all rounded-md border border-stroke bg-inset px-2 py-1 font-mono text-xs text-soft">{t}</span>)}</div></div>
          {selected === 5 && (step === 7 || step === 8) && <div role="alert" className="rounded-lg border border-danger/40 bg-negative p-3 text-sm leading-6 text-danger"><strong className="block">Proposal rejected · QTY-002</strong>300 units exceeds the 150-unit cap. Cost also exceeds the $1,000 limit. Feedback sent to Supervisor.</div>}
          {step === 11 && <div className="rounded-lg border border-warning/40 bg-caution p-3 text-sm leading-6 text-warning"><strong className="block">Human oversight checkpoint</strong>Revision 2 passes all rules. A previously rejected decision needs your sign-off.<button onClick={() => { setStep(12); setRunning(true); setSelected(5) }} className="mt-3 min-h-11 w-full rounded-lg bg-warning-action px-3 py-2 font-medium text-white hover:bg-warning-action-hover">Approve 120 units · $540</button><p className="mt-2 text-xs">Demo approval only. No order is placed.</p></div>}
          <div><div role="tablist" aria-label="Structured data preview" className="mb-3 grid grid-cols-2 rounded-lg bg-inset p-1">{(['Input', 'Output'] as const).map(t => <button key={t} role="tab" aria-selected={ioTab === t} aria-controls="agent-json" id={`agent-tab-${t}`} tabIndex={ioTab === t ? 0 : -1} onKeyDown={e => { if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); setIoTab(t === 'Input' ? 'Output' : 'Input'); (e.currentTarget.parentElement?.querySelector(`#agent-tab-${t === 'Input' ? 'Output' : 'Input'}`) as HTMLButtonElement)?.focus() } }} onClick={() => setIoTab(t)} className={`min-h-11 rounded-md text-sm ${ioTab === t ? 'bg-surface font-medium text-accent shadow-sm' : 'text-muted'}`}>{t} JSON</button>)}</div><div id="agent-json" role="tabpanel" aria-labelledby={`agent-tab-${ioTab}`} className="overflow-hidden rounded-lg border border-stroke bg-inset"><div className="flex justify-between border-b border-stroke px-3 py-2 text-xs text-muted"><span>{ioTab === 'Input' ? 'input.json' : 'output.json'}</span><span>DEMO</span></div><pre className="max-h-[380px] overflow-auto whitespace-pre-wrap break-all p-3 font-mono text-sm leading-6 text-code">{state === 'Waiting' ? JSON.stringify({ status: 'awaiting_upstream', preview: input }, null, 2) : ioTab === 'Output' && state === 'Running' ? JSON.stringify({ status: paused ? 'paused' : 'processing', input_received: true, task: currentTask(selected) }, null, 2) : JSON.stringify(ioTab === 'Input' ? input : output, null, 2)}</pre></div></div>
          <p className="flex items-start gap-2 text-sm leading-6 text-muted"><Glyph name="validator" size={17}/>Structured results are simulated, not live tool responses.</p>
        </div>
      </aside>
    </div>
    <section className="overflow-hidden rounded-xl border border-stroke bg-console text-ink" aria-label="Workflow execution console">
      <button onClick={() => setConsoleOpen(o => !o)} aria-expanded={consoleOpen} aria-controls="workflow-console" className="flex min-h-14 w-full items-center justify-between gap-3 px-5 text-left"><span className="flex items-center gap-3"><Glyph name="console" size={18}/><span className="text-sm font-medium">Execution console</span><span className="rounded bg-elevated px-2 py-1 font-mono text-xs text-muted">{events.length} events</span></span><span className="flex items-center gap-3 text-xs text-muted"><span className="hidden sm:inline">WF-2084 · SIMULATED</span><span className={`transition-transform ${consoleOpen ? 'rotate-180' : ''}`}><Glyph name="chevron" size={16}/></span></span></button>
      {consoleOpen && <div id="workflow-console" className="max-h-[285px] overflow-auto border-t border-stroke px-4 py-3 font-mono text-sm"><div role="log" aria-label="Chronological simulated execution events" aria-live="polite">{events.length === 0 ? <p className="px-1 py-5 text-muted"><span className="mr-3 text-accent">›</span>Ready. Run the demo to watch agents collaborate, validate, and replan.</p> : events.map((e, i) => <div key={`${e.step}-${i}`} className="grid gap-x-3 gap-y-1 border-b border-stroke px-1 py-3 last:border-0 sm:grid-cols-[75px_185px_115px_1fr]"><time className="text-muted">{e.time}</time><span className="text-ink">{e.agent}</span><span className={e.status === 'Failed' ? 'text-danger' : e.status === 'Human approval required' ? 'text-warning' : e.status === 'Running' ? 'text-ai' : 'text-accent'}>{e.status === 'Human approval required' ? 'APPROVAL' : e.status.toUpperCase()}</span><span className="leading-6 text-muted">{e.message}</span></div>)}</div><div ref={consoleEnd}/></div>}
      <div className="flex flex-wrap justify-between gap-2 border-t border-stroke px-5 py-2 text-xs text-muted"><span>{step === 0 ? 'Awaiting workflow initiation' : `Stage: ${stages[stageAt[step]]} · ${step >= 8 ? '1 replan' : '0 replans'} · ${step >= 12 ? 'human approval recorded' : 'human oversight enabled'}`}</span><span>LOCAL SIMULATION · NO BACKEND</span></div>
    </section>
  </div>
}

function InspectorField({ label, value }: { label: string; value: string }) {
  return <div><p className="text-xs font-semibold tracking-wider text-muted">{label}</p><p className="mt-1.5 text-sm leading-6 text-soft">{value}</p></div>
}
