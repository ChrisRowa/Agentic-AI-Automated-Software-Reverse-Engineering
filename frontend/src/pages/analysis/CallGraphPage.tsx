import React, { useState, useMemo, useCallback, useRef, useEffect } from 'react'
import { useOutletContext, useNavigate, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import {
  GitGraph,
  Search,
  X,
  Maximize2,
  Minimize2,
  ZoomIn,
  ZoomOut,
  RotateCcw,
  SlidersHorizontal,
  Layers,
  FileCode,
  ArrowDownRight,
  ArrowUpRight,
  CheckCircle2,
  AlertCircle,
  Loader2,
  ChevronRight,
  Code2,
  Download,
  MapPin,
  Target,
  Sparkles,
  RefreshCw,
  Activity,
  ArrowRight,
  CornerDownRight,
  Info,
} from 'lucide-react'
import ReactFlow, {
  Background,
  Controls,
  MiniMap,
  MarkerType,
  Handle,
  Position,
  useReactFlow,
  ReactFlowProvider,
} from 'reactflow'
import type { Node, Edge, NodeProps } from 'reactflow'
import 'reactflow/dist/style.css'
import { getCallGraph } from '../../api/client'
import type { Project } from '../../store/appStore'
import {
  computeHierarchicalLayout,
  extractCallDepthSubgraph,
  exportGraphAsJSON,
} from '../../utils/graphLayout'

// ─── Custom Function Call Node Component ──────────────────────────────────────

interface FunctionNodeData {
  label: string
  qualifiedName?: string
  nodeType: string
  file?: string
  lineStart?: number
  lineEnd?: number
  className?: string
  inDegree: number
  outDegree: number
  isRoot?: boolean
  isCaller?: boolean
  isCallee?: boolean
  isSelected?: boolean
  isDimmed?: boolean
  depthLevel?: number
  layoutDirection: 'LR' | 'TB'
}

const FunctionCallNode = ({ data }: NodeProps<FunctionNodeData>) => {
  const isMethod = data.nodeType === 'METHOD'
  const isClass = data.nodeType === 'CLASS'
  const isTB = data.layoutDirection === 'TB'

  let borderStyle = 'border-surface-700/80 hover:border-surface-500'
  let ringStyle = ''
  let badgeText = ''
  let badgeColor = ''

  if (data.isRoot) {
    borderStyle = 'border-brand-400'
    ringStyle = 'ring-2 ring-brand-400/80 shadow-[0_0_24px_rgba(99,102,241,0.5)] scale-[1.04]'
    badgeText = 'ROOT'
    badgeColor = 'bg-brand-500/20 text-brand-300 border-brand-500/50'
  } else if (data.isSelected) {
    borderStyle = 'border-sky-400'
    ringStyle = 'ring-2 ring-sky-400/70 shadow-[0_0_20px_rgba(56,189,248,0.4)] scale-[1.02]'
    badgeText = 'SELECTED'
    badgeColor = 'bg-sky-500/20 text-sky-300 border-sky-500/50'
  } else if (data.isCaller) {
    borderStyle = 'border-emerald-500'
    ringStyle = 'ring-1 ring-emerald-500/50 shadow-[0_0_15px_rgba(16,185,129,0.25)]'
    badgeText = 'CALLER'
    badgeColor = 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
  } else if (data.isCallee) {
    borderStyle = 'border-amber-500'
    ringStyle = 'ring-1 ring-amber-500/50 shadow-[0_0_15px_rgba(245,158,11,0.25)]'
    badgeText = 'CALLEE'
    badgeColor = 'bg-amber-500/20 text-amber-300 border-amber-500/40'
  }

  const opacityStyle = data.isDimmed ? 'opacity-20 grayscale' : 'opacity-100'

  const typeBadgeBg = isClass
    ? 'bg-purple-500/20 text-purple-300 border-purple-500/30'
    : isMethod
    ? 'bg-cyan-500/20 text-cyan-300 border-cyan-500/30'
    : 'bg-emerald-500/20 text-emerald-300 border-emerald-500/30'

  const fileName = data.file ? data.file.split('/').pop() || data.file : ''

  return (
    <div
      className={`relative min-w-[220px] max-w-[280px] rounded-xl bg-surface-950/95 border transition-all duration-200 cursor-pointer select-none backdrop-blur-md p-3 ${borderStyle} ${ringStyle} ${opacityStyle}`}
      style={{ boxShadow: '0 6px 20px rgba(0,0,0,0.5)' }}
    >
      <Handle
        type="target"
        position={isTB ? Position.Top : Position.Left}
        className="w-2.5 h-2.5 !bg-indigo-400 !border-2 !border-surface-950 rounded-full"
      />

      {/* Header bar */}
      <div className="flex items-center justify-between gap-1.5 mb-1.5">
        <span
          className={`text-[9px] font-bold px-1.5 py-0.5 rounded border uppercase tracking-wider font-mono ${typeBadgeBg}`}
        >
          {isClass ? 'CLASS' : isMethod ? 'METHOD' : 'FN'}
        </span>

        {badgeText && (
          <span
            className={`text-[9px] font-bold px-1.5 py-0.5 rounded border tracking-wider font-mono ${badgeColor}`}
          >
            {badgeText}
          </span>
        )}

        {typeof data.depthLevel === 'number' && data.depthLevel > 0 && (
          <span className="text-[9px] px-1 rounded bg-surface-800 text-slate-400 font-mono">
            hop {data.depthLevel}
          </span>
        )}

        <div className="flex items-center gap-1.5 text-[10px] text-slate-400 font-mono ml-auto">
          <span title="Incoming callers" className="text-emerald-400">
            ↓{data.inDegree}
          </span>
          <span className="text-slate-600">·</span>
          <span title="Outgoing callees" className="text-amber-400">
            ↑{data.outDegree}
          </span>
        </div>
      </div>

      {/* Symbol label */}
      <div
        className="text-xs font-bold text-slate-100 font-mono tracking-tight leading-snug break-words"
        title={data.label}
      >
        {data.label}
      </div>

      {/* Class context if method */}
      {data.className && (
        <div className="text-[10px] text-purple-300/80 font-mono truncate mt-0.5">
          class {data.className}
        </div>
      )}

      {/* Source location */}
      {fileName && (
        <div
          className="text-[10px] text-slate-400 font-mono truncate mt-1 flex items-center gap-1"
          title={`${data.file}:${data.lineStart || 1}`}
        >
          <FileCode size={10} className="text-slate-500 flex-shrink-0" />
          <span className="truncate">{fileName}</span>
          {data.lineStart ? <span className="text-slate-500">:{data.lineStart}</span> : null}
        </div>
      )}

      <Handle
        type="source"
        position={isTB ? Position.Bottom : Position.Right}
        className="w-2.5 h-2.5 !bg-amber-400 !border-2 !border-surface-950 rounded-full"
      />
    </div>
  )
}

const NODE_TYPES = { functionCallNode: FunctionCallNode }

// ─── Main CallGraph Flow Component ───────────────────────────────────────────

function CallGraphFlow() {
  const project = useOutletContext<Project>()
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const { setCenter, fitView, zoomIn, zoomOut } = useReactFlow()
  const containerRef = useRef<HTMLDivElement>(null)

  // Exploration Root & Call Depth States
  const urlRootId = searchParams.get('root')
  const [rootNodeId, setRootNodeId] = useState<string | null>(urlRootId)
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(urlRootId)
  const [callDepth, setCallDepth] = useState<number>(2) // 1, 2, 3, or Infinity (all)
  const [directionMode, setDirectionMode] = useState<'both' | 'callees' | 'callers'>('both')

  // Search & Filter States
  const [searchQuery, setSearchQuery] = useState('')
  const [searchFocused, setSearchFocused] = useState(false)
  const [activeFilters, setActiveFilters] = useState<Record<string, boolean>>({
    CALLS: true,
    INSTANTIATES: true,
    INHERITS: true,
    IMPORTS: false,
  })
  const [includeExternal, setIncludeExternal] = useState<boolean>(false)
  const [showIsolatedNodes, setShowIsolatedNodes] = useState(false)
  const [layoutDirection, setLayoutDirection] = useState<'LR' | 'TB'>('LR')
  const [showMinimap, setShowMinimap] = useState<boolean>(true)
  const [isFullscreen, setIsFullscreen] = useState<boolean>(false)

  // Fetch real call graph from backend API
  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['callgraph', project.id],
    queryFn: () => getCallGraph(project.id, { limit: 2000 }),
    enabled: ['COMPLETED', 'PARTIAL'].includes(project.status),
    staleTime: 60000,
  })

  // Sync url root change
  useEffect(() => {
    if (urlRootId && urlRootId !== rootNodeId) {
      setRootNodeId(urlRootId)
      setSelectedNodeId(urlRootId)
    }
  }, [urlRootId])

  const nodeTypes = useMemo(() => ({ functionCallNode: FunctionCallNode }), [])

  // Deduplicate nodes & edges by unique ID / relationship to prevent any React key warnings
  const rawNodes = useMemo(() => {
    const list = data?.nodes || []
    const seen = new Set<string>()
    const deduped: any[] = []
    for (const n of list) {
      const id = String(n.id)
      if (!seen.has(id)) {
        seen.add(id)
        deduped.push(n)
      }
    }
    return deduped
  }, [data?.nodes])

  const rawEdges = useMemo(() => {
    const list = data?.edges || []
    const seen = new Set<string>()
    const deduped: any[] = []
    for (const e of list) {
      const s = String(e.source_id || e.source || '')
      const t = String(e.target_id || e.target || '')
      const rel = String(e.relationship_type || 'CALLS')
      const key = `${s}->${t}:${rel}`
      if (!seen.has(key)) {
        seen.add(key)
        deduped.push(e)
      }
    }
    return deduped
  }, [data?.edges])

  // Degree calculation across all raw edges
  const nodeDegrees = useMemo(() => {
    const inDeg: Record<string, number> = {}
    const outDeg: Record<string, number> = {}
    rawNodes.forEach((n: any) => {
      const id = String(n.id)
      inDeg[id] = 0
      outDeg[id] = 0
    })
    rawEdges.forEach((e: any) => {
      const src = String(e.source_id || e.source || '')
      const tgt = String(e.target_id || e.target || '')
      if (outDeg[src] !== undefined) outDeg[src]++
      if (inDeg[tgt] !== undefined) inDeg[tgt]++
    })
    return { inDeg, outDeg }
  }, [rawNodes, rawEdges])

  // Filter edges based on relationship types and internal-only toggle
  const filteredEdges = useMemo(() => {
    return rawEdges.filter((e: any) => {
      const rel = e.relationship_type || 'CALLS'
      if (!activeFilters[rel]) return false

      if (!includeExternal && rel === 'CALLS') {
        const status = (e.properties?.resolution_status || e.resolution_status || '').toUpperCase()
        if (status === 'BUILTIN' || status === 'CONFIRMED_EXTERNAL' || status === 'UNRESOLVED') {
          return false
        }
      }
      return true
    })
  }, [rawEdges, activeFilters, includeExternal])

  // Connected node IDs
  const connectedNodeIds = useMemo(() => {
    const set = new Set<string>()
    filteredEdges.forEach((e: any) => {
      set.add(String(e.source_id || e.source || ''))
      set.add(String(e.target_id || e.target || ''))
    })
    return set
  }, [filteredEdges])

  // Base candidate nodes
  const candidateNodes = useMemo(() => {
    if (showIsolatedNodes) {
      return rawNodes
    }
    return rawNodes.filter((n: any) => connectedNodeIds.has(String(n.id)))
  }, [rawNodes, connectedNodeIds, showIsolatedNodes])

  // ── Depth-Filtered Subgraph Extraction from Root ─────────────────────────────
  const { activeNodes, activeEdges, reachedDepths } = useMemo(() => {
    if (!rootNodeId) {
      return {
        activeNodes: candidateNodes,
        activeEdges: filteredEdges,
        reachedDepths: {} as Record<string, number>,
      }
    }

    const { filteredNodes: depthNodes, filteredEdges: depthEdges, reachedDepths: depths } =
      extractCallDepthSubgraph(rootNodeId, callDepth, candidateNodes, filteredEdges, directionMode)

    return {
      activeNodes: depthNodes,
      activeEdges: depthEdges,
      reachedDepths: depths,
    }
  }, [rootNodeId, callDepth, candidateNodes, filteredEdges, directionMode])

  // Direct callers & callees of currently selected node
  const selectionContext = useMemo(() => {
    if (!selectedNodeId) return { callers: new Set<string>(), callees: new Set<string>() }

    const callers = new Set<string>()
    const callees = new Set<string>()

    activeEdges.forEach((e: any) => {
      const src = String(e.source_id || e.source || '')
      const tgt = String(e.target_id || e.target || '')

      if (tgt === selectedNodeId) callers.add(src)
      if (src === selectedNodeId) callees.add(tgt)
    })

    return { callers, callees }
  }, [selectedNodeId, activeEdges])

  // Pre-computed Hierarchical Positions
  const nodePositions = useMemo(() => {
    const edgeSkeleton = activeEdges.map((e: any) => ({
      source: String(e.source_id || e.source || ''),
      target: String(e.target_id || e.target || ''),
    }))
    return computeHierarchicalLayout(activeNodes, edgeSkeleton, layoutDirection)
  }, [activeNodes, activeEdges, layoutDirection])

  // ReactFlow Nodes mapping
  const flowNodes: Node[] = useMemo(() => {
    return activeNodes.map((n: any) => {
      const nodeId = String(n.id)
      const isSelected = nodeId === selectedNodeId
      const isRoot = nodeId === rootNodeId
      const isCaller = selectionContext.callers.has(nodeId)
      const isCallee = selectionContext.callees.has(nodeId)
      const isDimmed = !!selectedNodeId && !isSelected && !isRoot && !isCaller && !isCallee

      return {
        id: nodeId,
        type: 'functionCallNode',
        position: nodePositions[nodeId] || { x: 50, y: 50 },
        data: {
          label: n.label || n.name || n.qualified_name || `fn_${nodeId.slice(0, 6)}`,
          qualifiedName: n.qualified_name,
          nodeType: n.node_type || 'FUNCTION',
          file: n.file_path || n.file,
          lineStart: n.line_start || n.line,
          lineEnd: n.line_end,
          className: n.properties?.class_name,
          inDegree: nodeDegrees.inDeg[nodeId] || 0,
          outDegree: nodeDegrees.outDeg[nodeId] || 0,
          isRoot,
          isSelected,
          isCaller,
          isCallee,
          isDimmed,
          depthLevel: reachedDepths[nodeId],
          layoutDirection,
        },
      }
    })
  }, [activeNodes, nodePositions, selectedNodeId, rootNodeId, selectionContext, nodeDegrees, reachedDepths, layoutDirection])

  // ReactFlow Edges mapping
  const flowEdges: Edge[] = useMemo(() => {
    return activeEdges.map((e: any, i: number) => {
      const src = String(e.source_id || e.source || '')
      const tgt = String(e.target_id || e.target || '')
      const rel = e.relationship_type || 'CALLS'

      const isIncoming = selectedNodeId === tgt
      const isOutgoing = selectedNodeId === src
      const isConnected = isIncoming || isOutgoing
      const isDimmed = !!selectedNodeId && !isConnected

      let strokeColor = '#6366f1' // Default Indigo for resolved CALLS
      let strokeDash = undefined
      let animated = rel === 'CALLS' || rel === 'INSTANTIATES'

      if (rel === 'INSTANTIATES') {
        strokeColor = '#ec4899' // Pink for instantiation
      } else if (rel === 'INHERITS') {
        strokeColor = '#a855f7'
        animated = false
      } else if (rel === 'IMPORTS') {
        strokeColor = '#10b981'
        animated = false
      }

      let strokeWidth = 1.8

      if (isIncoming) {
        strokeColor = '#10b981' // Green for caller
        strokeWidth = 2.8
        animated = true
      } else if (isOutgoing) {
        strokeColor = '#f59e0b' // Amber for callee
        strokeWidth = 2.8
        animated = true
      } else if (isDimmed) {
        strokeColor = '#334155'
        strokeWidth = 1
        animated = false
      }

      return {
        id: String(e.id || `e-${src}-${tgt}-${i}`),
        source: src,
        target: tgt,
        type: 'smoothstep',
        animated,
        label: isIncoming ? 'CALLER' : isOutgoing ? 'CALLEE' : undefined,
        style: {
          stroke: strokeColor,
          strokeWidth,
          strokeDasharray: strokeDash,
          opacity: isDimmed ? 0.15 : 0.9,
          transition: 'all 0.2s ease',
        },
        markerEnd: {
          type: MarkerType.ArrowClosed,
          width: 13,
          height: 13,
          color: strokeColor,
        },
        labelStyle: {
          fill: isIncoming ? '#34d399' : '#fbbf24',
          fontSize: 9,
          fontWeight: 700,
          fontFamily: 'monospace',
        },
        labelBgStyle: {
          fill: '#0f172a',
          fillOpacity: 0.9,
          rx: 4,
          ry: 4,
        },
      }
    })
  }, [activeEdges, selectedNodeId])

  // Selected node object
  const selectedNode = useMemo(() => {
    if (!selectedNodeId) return null
    return rawNodes.find((n: any) => String(n.id) === selectedNodeId) || null
  }, [selectedNodeId, rawNodes])

  // Root node object
  const rootNode = useMemo(() => {
    if (!rootNodeId) return null
    return rawNodes.find((n: any) => String(n.id) === rootNodeId) || null
  }, [rootNodeId, rawNodes])

  // Callers and callees list
  const callersList = useMemo(() => {
    if (!selectedNodeId) return []
    const ids = Array.from(selectionContext.callers)
    return ids.map((id) => rawNodes.find((n: any) => String(n.id) === id)).filter(Boolean)
  }, [selectedNodeId, selectionContext.callers, rawNodes])

  const calleesList = useMemo(() => {
    if (!selectedNodeId) return []
    const ids = Array.from(selectionContext.callees)
    return ids.map((id) => rawNodes.find((n: any) => String(n.id) === id)).filter(Boolean)
  }, [selectedNodeId, selectionContext.callees, rawNodes])

  // Search results
  const searchResults = useMemo(() => {
    if (!searchQuery.trim()) return []
    const q = searchQuery.toLowerCase().trim()
    return rawNodes
      .filter((n: any) => {
        const label = (n.label || n.name || '').toLowerCase()
        const qname = (n.qualified_name || '').toLowerCase()
        return label.includes(q) || qname.includes(q)
      })
      .slice(0, 10)
  }, [searchQuery, rawNodes])

  // Focus and select node
  const handleSelectNode = useCallback(
    (nodeId: string) => {
      setSelectedNodeId(nodeId)
      const targetNode = flowNodes.find((n) => n.id === nodeId)
      if (targetNode) {
        setCenter(targetNode.position.x + 110, targetNode.position.y + 40, {
          zoom: 1.15,
          duration: 500,
        })
      }
    },
    [flowNodes, setCenter]
  )

  const handleSetAsRoot = (nodeId: string) => {
    setRootNodeId(nodeId)
    setSelectedNodeId(nodeId)
    setSearchParams({ root: nodeId })
  }

  const handleClearRoot = () => {
    setRootNodeId(null)
    setSearchParams({})
  }

  const clearSelection = () => {
    setSelectedNodeId(null)
  }

  // Live Statistics
  const stats = useMemo(() => {
    const totalFunctions = rawNodes.filter((n: any) => n.node_type !== 'CLASS').length
    const totalClasses = rawNodes.filter((n: any) => n.node_type === 'CLASS').length
    const callCount = rawEdges.filter((e: any) => (e.relationship_type || 'CALLS') === 'CALLS').length
    const inheritsCount = rawEdges.filter((e: any) => e.relationship_type === 'INHERITS').length

    return {
      totalFunctions,
      totalClasses,
      callCount,
      inheritsCount,
      visibleNodes: flowNodes.length,
      visibleEdges: flowEdges.length,
    }
  }, [rawNodes, rawEdges, flowNodes, flowEdges])

  return (
    <div
      ref={containerRef}
      className={`space-y-3 animate-fade-in ${
        isFullscreen ? 'fixed inset-0 z-50 bg-surface-950 p-4 space-y-2' : ''
      }`}
    >
      {/* ── Top Header Bar & Live Statistics ───────────────────────────────── */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-lg bg-indigo-500/15 border border-indigo-500/30 flex items-center justify-center text-indigo-400">
              <GitGraph size={18} />
            </div>
            <div>
              <h1 className="text-xl font-bold text-slate-100 flex items-center gap-2">
                Call Graph &amp; Flow Exploration
              </h1>
              <p className="text-xs text-slate-400">
                Directional static call hierarchy, root-based propagation &amp; multi-level caller/callee tracing
              </p>
            </div>
          </div>
        </div>

        {/* Live Grounded Statistics Badges */}
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <div className="px-2.5 py-1 rounded bg-surface-900 border border-surface-800 flex items-center gap-1.5" title="Total functions and methods extracted from AST">
            <span className="text-slate-400">Functions:</span>
            <span className="font-mono font-bold text-emerald-400">{stats.totalFunctions}</span>
          </div>
          <div className="px-2.5 py-1 rounded bg-surface-900 border border-surface-800 flex items-center gap-1.5" title="Classes">
            <span className="text-slate-400">Classes:</span>
            <span className="font-mono font-bold text-purple-400">{stats.totalClasses}</span>
          </div>
          <div className="px-2.5 py-1 rounded bg-surface-900 border border-surface-800 flex items-center gap-1.5" title="Function-to-function static calls">
            <span className="text-slate-400">Calls:</span>
            <span className="font-mono font-bold text-indigo-400">{stats.callCount}</span>
          </div>
          <div className="px-2.5 py-1 rounded bg-indigo-500/10 border border-indigo-500/30 flex items-center gap-1.5 text-indigo-300 font-mono">
            <span>Rendered:</span>
            <span className="font-bold">{stats.visibleNodes}N / {stats.visibleEdges}E</span>
          </div>
        </div>
      </div>

      {/* ── Active Root Exploration Banner ─────────────────────────────────── */}
      {rootNode && (
        <div className="card p-2.5 px-4 bg-brand-950/30 border-brand-500/40 flex items-center justify-between gap-3 text-xs">
          <div className="flex items-center gap-2 min-w-0 font-mono">
            <Target size={15} className="text-brand-400 flex-shrink-0 animate-pulse" />
            <span className="text-slate-400 font-semibold uppercase text-[10px] tracking-wider">
              Exploration Root:
            </span>
            <span className="font-bold text-slate-100 truncate">{rootNode.label}</span>
            <span className="text-slate-500 text-[10px] truncate max-w-xs">
              ({rootNode.file_path || 'unknown file'})
            </span>
          </div>

          <div className="flex items-center gap-2 flex-shrink-0">
            <span className="text-[11px] text-brand-300 font-mono font-medium">
              Depth: {callDepth === Infinity ? 'Full Graph' : `${callDepth} hops`} ({directionMode})
            </span>
            <button
              onClick={handleClearRoot}
              className="px-2 py-0.5 rounded bg-surface-800 hover:bg-surface-700 text-slate-300 text-xs border border-surface-700 font-mono flex items-center gap-1"
            >
              <X size={12} /> Clear Root
            </button>
          </div>
        </div>
      )}

      {/* ── Toolbar: Search, Call Depth, Layout, and Canvas Controls ────────── */}
      <div className="card p-2.5 border-surface-700/60 bg-surface-900/90 flex flex-wrap items-center justify-between gap-2.5">
        {/* Search input with autocomplete */}
        <div className="relative min-w-[260px] max-w-[360px] flex-1">
          <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            className="input w-full pl-9 pr-7 text-xs py-1.5 bg-surface-950 border-surface-700 focus:border-brand-500 font-mono text-slate-200"
            placeholder="Search function, method, class..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            onFocus={() => setSearchFocused(true)}
            onBlur={() => setTimeout(() => setSearchFocused(false), 200)}
          />
          {searchQuery && (
            <button
              onClick={() => setSearchQuery('')}
              className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-500 hover:text-slate-300"
            >
              <X size={12} />
            </button>
          )}

          {/* Autocomplete Dropdown */}
          {searchFocused && searchQuery.trim() && (
            <div className="absolute left-0 right-0 top-full mt-1 bg-surface-950 border border-surface-700 rounded-lg shadow-2xl z-50 max-h-60 overflow-y-auto divide-y divide-surface-800">
              {searchResults.length === 0 ? (
                <div className="p-3 text-xs text-slate-400 text-center font-sans">
                  No matching function found
                </div>
              ) : (
                searchResults.map((item: any) => (
                  <button
                    key={item.id}
                    onMouseDown={() => {
                      handleSelectNode(String(item.id))
                      setSearchQuery('')
                    }}
                    className="w-full text-left p-2.5 hover:bg-surface-900 flex items-center justify-between gap-2 text-xs transition-colors"
                  >
                    <div className="min-w-0 font-mono">
                      <div className="font-bold text-slate-100 truncate">{item.label}</div>
                      <div className="text-[10px] text-slate-500 truncate font-mono">
                        {item.file_path || 'No file'}:{item.line_start || 1}
                      </div>
                    </div>
                    <span className="text-[9px] px-1.5 py-0.5 rounded font-mono border uppercase bg-surface-900 text-slate-400 border-surface-700">
                      {item.node_type}
                    </span>
                  </button>
                ))
              )}
            </div>
          )}
        </div>

        {/* Call Depth Selector */}
        <div className="flex items-center gap-1 bg-surface-950 p-1 rounded-lg border border-surface-800 text-xs font-mono">
          <span className="text-slate-500 px-2 text-[11px] font-medium font-sans">Call Depth:</span>
          {[
            { depth: 1, label: '1 Hop' },
            { depth: 2, label: '2 Hops' },
            { depth: 3, label: '3 Hops' },
            { depth: Infinity, label: 'All' },
          ].map((d) => (
            <button
              key={d.label}
              onClick={() => setCallDepth(d.depth)}
              className={`px-2.5 py-1 rounded text-[11px] font-medium transition-colors ${
                callDepth === d.depth ? 'bg-indigo-600 text-white' : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              {d.label}
            </button>
          ))}
        </div>

        {/* Direction Mode Selector */}
        {rootNodeId && (
          <div className="flex items-center gap-1 bg-surface-950 p-1 rounded-lg border border-surface-800 text-xs font-mono">
            <span className="text-slate-500 px-2 text-[11px] font-medium font-sans">Direction:</span>
            {[
              { id: 'both', label: 'Both' },
              { id: 'callees', label: 'Callees ↓' },
              { id: 'callers', label: 'Callers ↑' },
            ].map((dm) => (
              <button
                key={dm.id}
                onClick={() => setDirectionMode(dm.id as any)}
                className={`px-2.5 py-1 rounded text-[11px] font-medium transition-colors ${
                  directionMode === dm.id ? 'bg-brand-600 text-white' : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {dm.label}
              </button>
            ))}
          </div>
        )}

        {/* Filters: Internal Only vs External */}
        <div className="flex items-center gap-1.5">
          <button
            onClick={() => setIncludeExternal(!includeExternal)}
            className={`px-2.5 py-1 rounded text-xs font-medium border transition-all flex items-center gap-1 font-mono ${
              !includeExternal
                ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40'
                : 'bg-surface-800 text-slate-400 border-surface-700 hover:text-slate-200'
            }`}
            title="Toggle between internal project calls only vs including third-party/builtins"
          >
            {!includeExternal ? '⚡ Internal' : '🌐 All Calls'}
          </button>

          <button
            onClick={() => setShowIsolatedNodes(!showIsolatedNodes)}
            className={`px-2.5 py-1 rounded text-xs font-medium border transition-colors font-mono ${
              showIsolatedNodes
                ? 'bg-brand-500/20 text-brand-300 border-brand-500/40'
                : 'bg-surface-800 text-slate-500 border-surface-700 hover:text-slate-300'
            }`}
            title="Toggle functions with 0 calls in the project"
          >
            {showIsolatedNodes ? 'All Functions' : 'Connected'}
          </button>
        </div>

        {/* Canvas Controls */}
        <div className="flex items-center gap-1.5">
          <button
            onClick={() => setLayoutDirection((d) => (d === 'LR' ? 'TB' : 'LR'))}
            className="px-2.5 py-1 rounded bg-surface-800 border border-surface-700 hover:bg-surface-700 text-slate-300 text-xs flex items-center gap-1 font-medium font-mono"
            title="Toggle layout direction (Left-to-Right or Top-to-Bottom)"
          >
            <Layers size={13} />
            {layoutDirection === 'LR' ? 'L→R' : 'T↓B'}
          </button>

          <button
            onClick={() => zoomIn({ duration: 300 })}
            className="p-1.5 rounded bg-surface-800 border border-surface-700 hover:bg-surface-700 text-slate-300"
            title="Zoom In"
          >
            <ZoomIn size={14} />
          </button>
          <button
            onClick={() => zoomOut({ duration: 300 })}
            className="p-1.5 rounded bg-surface-800 border border-surface-700 hover:bg-surface-700 text-slate-300"
            title="Zoom Out"
          >
            <ZoomOut size={14} />
          </button>
          <button
            onClick={() => fitView({ padding: 0.2, duration: 600 })}
            className="px-2.5 py-1 rounded bg-surface-800 border border-surface-700 hover:bg-surface-700 text-slate-300 text-xs flex items-center gap-1 font-medium"
            title="Fit to Screen"
          >
            <RotateCcw size={12} /> Fit
          </button>

          <button
            onClick={() => setShowMinimap(!showMinimap)}
            className={`p-1.5 rounded border text-xs transition-colors ${
              showMinimap
                ? 'bg-indigo-600/20 text-indigo-300 border-indigo-500/40'
                : 'bg-surface-800 text-slate-400 border-surface-700'
            }`}
            title="Toggle Minimap"
          >
            <MapPin size={14} />
          </button>

          <button
            onClick={() => exportGraphAsJSON(flowNodes, flowEdges, `${project.name}_callgraph`)}
            className="p-1.5 rounded bg-surface-800 border border-surface-700 hover:bg-surface-700 text-slate-300"
            title="Export Call Graph (JSON)"
          >
            <Download size={14} />
          </button>

          <button
            onClick={() => setIsFullscreen(!isFullscreen)}
            className="p-1.5 rounded bg-surface-800 border border-surface-700 hover:bg-surface-700 text-slate-300"
            title={isFullscreen ? 'Exit Fullscreen' : 'Enter Fullscreen'}
          >
            {isFullscreen ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
          </button>

          {selectedNodeId && (
            <button
              onClick={clearSelection}
              className="px-2 py-1 rounded bg-rose-500/10 border border-rose-500/30 text-rose-300 hover:bg-rose-500/20 text-xs font-medium"
              title="Clear Selected Function"
            >
              Clear
            </button>
          )}
        </div>
      </div>

      {/* ── Main Canvas & Details Drawer Container ─────────────────────────── */}
      <div
        className={`relative card overflow-hidden border-surface-700/60 ${
          isFullscreen ? 'h-[calc(100vh-140px)]' : 'h-[680px]'
        }`}
      >
        {isLoading ? (
          <div className="h-full flex flex-col items-center justify-center gap-3 text-slate-400">
            <Loader2 size={32} className="animate-spin text-brand-400" />
            <span className="text-sm font-medium">Resolving AST call graph relationships...</span>
          </div>
        ) : isError ? (
          <div className="h-full flex flex-col items-center justify-center gap-3 text-rose-400 p-6 text-center">
            <AlertCircle size={36} />
            <div className="text-base font-semibold">Failed to load Call Graph</div>
            <p className="text-xs text-slate-400 max-w-md">
              {String((error as any)?.message || 'An error occurred while connecting to the graph service.')}
            </p>
            <button onClick={() => refetch()} className="btn-primary text-xs mt-2">
              Retry
            </button>
          </div>
        ) : flowNodes.length === 0 ? (
          <div className="h-full flex flex-col items-center justify-center gap-3 text-slate-400 p-8 text-center">
            <GitGraph size={48} className="text-slate-600 mb-1 opacity-60" />
            <h3 className="text-base font-semibold text-slate-200">No Call Nodes in Selected Scope</h3>
            <p className="text-xs text-slate-400 max-w-md">
              {rootNodeId
                ? `No functions are connected to ${rootNode?.label} within ${callDepth} hops.`
                : 'No call relationships match current filters.'}
            </p>
            <div className="flex items-center gap-2 mt-2">
              {rootNodeId && (
                <button onClick={handleClearRoot} className="btn-secondary text-xs">
                  Clear Root Filter
                </button>
              )}
              <button
                onClick={() => {
                  setCallDepth(Infinity)
                  setShowIsolatedNodes(true)
                  setIncludeExternal(true)
                }}
                className="btn-primary text-xs"
              >
                Reset Graph Constraints
              </button>
            </div>
          </div>
        ) : (
          <ReactFlow
            nodes={flowNodes}
            edges={flowEdges}
            nodeTypes={NODE_TYPES}
            onNodeClick={(_, node) => handleSelectNode(node.id)}
            onPaneClick={clearSelection}
            fitView
            minZoom={0.1}
            maxZoom={2.5}
            onlyRenderVisibleElements={true}
            style={{ background: '#070b14' }}
          >
            <Background color="#1e293b" gap={28} size={1} />
            <Controls className="!bg-surface-900 !border !border-surface-800 !rounded-lg overflow-hidden !shadow-2xl" />
            {showMinimap && (
              <MiniMap
                nodeColor={(n: any) => {
                  if (n.data?.isRoot) return '#6366f1'
                  if (n.data?.isSelected) return '#38bdf8'
                  if (n.data?.isCaller) return '#10b981'
                  if (n.data?.isCallee) return '#f59e0b'
                  if (n.data?.nodeType === 'CLASS') return '#8b5cf6'
                  return '#10b981'
                }}
                maskColor="rgba(7, 11, 20, 0.8)"
                className="!bg-surface-900 !border !border-surface-800 !rounded-lg overflow-hidden !bottom-4 !right-4"
              />
            )}
          </ReactFlow>
        )}

        {/* ── Slide-in Function Details Panel ──────────────────────────────── */}
        {selectedNode && (
          <div className="absolute top-0 right-0 bottom-0 w-96 bg-surface-950/95 border-l border-surface-800 shadow-2xl backdrop-blur-xl p-5 flex flex-col z-20 overflow-y-auto animate-fade-in">
            {/* Panel Header */}
            <div className="flex items-start justify-between gap-3 pb-3 border-b border-surface-800">
              <div className="min-w-0">
                <div className="flex items-center gap-2 mb-1">
                  <span className="text-[10px] font-bold px-2 py-0.5 rounded border uppercase tracking-wider bg-indigo-500/20 text-indigo-300 border-indigo-500/40 font-mono">
                    {selectedNode.node_type || 'FUNCTION'}
                  </span>
                  <span className="text-[10px] text-emerald-400 font-mono flex items-center gap-1">
                    <CheckCircle2 size={11} /> AST Verified
                  </span>
                </div>
                <h3 className="text-base font-bold text-slate-100 font-mono break-all leading-tight">
                  {selectedNode.label}
                </h3>
              </div>
              <button
                onClick={clearSelection}
                className="text-slate-400 hover:text-slate-200 p-1 rounded-md hover:bg-surface-800 transition-colors"
                title="Close panel"
              >
                <X size={16} />
              </button>
            </div>

            {/* Quick Set As Root Action */}
            <div className="pt-3">
              {rootNodeId === selectedNode.id ? (
                <div className="p-2 rounded bg-brand-500/10 border border-brand-500/30 text-brand-300 text-xs font-mono flex items-center justify-between">
                  <span className="flex items-center gap-1.5 font-bold">
                    <Target size={13} /> Active Root Function
                  </span>
                  <button
                    onClick={handleClearRoot}
                    className="text-xs text-slate-400 hover:text-slate-200 underline"
                  >
                    Clear
                  </button>
                </div>
              ) : (
                <button
                  onClick={() => handleSetAsRoot(selectedNode.id)}
                  className="w-full py-1.5 px-3 rounded bg-indigo-600/20 hover:bg-indigo-600/30 border border-indigo-500/50 text-indigo-300 text-xs font-mono font-medium flex items-center justify-center gap-1.5 transition-colors"
                >
                  <Target size={13} /> Set as Exploration Root
                </button>
              )}
            </div>

            {/* Panel Body */}
            <div className="space-y-4 py-3 flex-1 text-xs">
              {/* Provenance Metadata */}
              <div className="bg-surface-900/90 rounded-lg p-3 border border-surface-800 space-y-2 font-mono">
                <div>
                  <div className="text-[10px] uppercase font-semibold text-slate-500 tracking-wider">
                    Qualified Name
                  </div>
                  <div className="text-slate-200 break-all text-[11px] mt-0.5">
                    {selectedNode.qualified_name || selectedNode.label}
                  </div>
                </div>

                <div>
                  <div className="text-[10px] uppercase font-semibold text-slate-500 tracking-wider">
                    Source File
                  </div>
                  <div className="text-slate-300 break-all text-[11px] mt-0.5 flex items-center gap-1.5">
                    <FileCode size={13} className="text-brand-400 flex-shrink-0" />
                    <span>{selectedNode.file_path || 'Not available'}</span>
                  </div>
                </div>

                {(selectedNode.line_start || selectedNode.line_end) && (
                  <div className="grid grid-cols-2 gap-2 pt-1 border-t border-surface-800/80">
                    <div>
                      <div className="text-[10px] uppercase font-semibold text-slate-500">Line Start</div>
                      <div className="text-slate-200 font-bold">{selectedNode.line_start ?? '—'}</div>
                    </div>
                    <div>
                      <div className="text-[10px] uppercase font-semibold text-slate-500">Line End</div>
                      <div className="text-slate-200 font-bold">{selectedNode.line_end ?? '—'}</div>
                    </div>
                  </div>
                )}
              </div>

              {/* Direct Callers (Incoming) */}
              <div>
                <div className="flex items-center justify-between mb-1.5 font-mono">
                  <span className="font-semibold text-slate-300 flex items-center gap-1 text-xs">
                    <ArrowDownRight size={14} className="text-emerald-400" />
                    Direct Callers ({callersList.length})
                  </span>
                  <span className="text-[10px] text-slate-500">Incoming calls</span>
                </div>

                {callersList.length === 0 ? (
                  <div className="p-2.5 rounded bg-surface-900/40 border border-surface-800/60 text-slate-500 text-[11px] italic font-mono">
                    No incoming callers detected (Entry point or uncalled function)
                  </div>
                ) : (
                  <div className="space-y-1.5 max-h-36 overflow-y-auto pr-1">
                    {callersList.map((caller: any) => (
                      <button
                        key={caller.id}
                        onClick={() => handleSelectNode(String(caller.id))}
                        className="w-full text-left p-2 rounded bg-emerald-950/20 border border-emerald-800/40 hover:border-emerald-500/60 text-emerald-200 flex items-center justify-between group transition-colors font-mono"
                      >
                        <div className="min-w-0 pr-2">
                          <div className="font-bold truncate text-[11px]">{caller.label}</div>
                          <div className="text-[9px] text-emerald-400/80 truncate">
                            {caller.file_path ? caller.file_path.split('/').pop() : ''}:{caller.line_start || 1}
                          </div>
                        </div>
                        <ChevronRight size={13} className="text-emerald-400/50 group-hover:text-emerald-300 flex-shrink-0" />
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {/* Direct Callees (Outgoing) */}
              <div>
                <div className="flex items-center justify-between mb-1.5 font-mono">
                  <span className="font-semibold text-slate-300 flex items-center gap-1 text-xs">
                    <ArrowUpRight size={14} className="text-amber-400" />
                    Direct Callees ({calleesList.length})
                  </span>
                  <span className="text-[10px] text-slate-500">Outgoing calls</span>
                </div>

                {calleesList.length === 0 ? (
                  <div className="p-2.5 rounded bg-surface-900/40 border border-surface-800/60 text-slate-500 text-[11px] italic font-mono">
                    No outgoing calls detected (Leaf function)
                  </div>
                ) : (
                  <div className="space-y-1.5 max-h-36 overflow-y-auto pr-1">
                    {calleesList.map((callee: any) => (
                      <button
                        key={callee.id}
                        onClick={() => handleSelectNode(String(callee.id))}
                        className="w-full text-left p-2 rounded bg-amber-950/20 border border-amber-800/40 hover:border-amber-500/60 text-amber-200 flex items-center justify-between group transition-colors font-mono"
                      >
                        <div className="min-w-0 pr-2">
                          <div className="font-bold truncate text-[11px]">{callee.label}</div>
                          <div className="text-[9px] text-amber-400/80 truncate">
                            {callee.file_path ? callee.file_path.split('/').pop() : ''}:{callee.line_start || 1}
                          </div>
                        </div>
                        <ChevronRight size={13} className="text-amber-400/50 group-hover:text-amber-300 flex-shrink-0" />
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>

            {/* Panel Footer Actions */}
            <div className="pt-3 border-t border-surface-800 space-y-2">
              <button
                onClick={() => {
                  const targetFile = selectedNode.file_path || selectedNode.file
                  if (targetFile) {
                    navigate(
                      `/analysis/${project.id}/code?file=${encodeURIComponent(
                        targetFile
                      )}&line=${selectedNode.line_start || 1}`
                    )
                  }
                }}
                className="btn-primary w-full text-xs py-2 flex items-center justify-center gap-2"
              >
                <Code2 size={14} />
                View in Code Explorer
              </button>

              <button
                onClick={() => {
                  navigate(
                    `/analysis/${project.id}/impact?entity=${encodeURIComponent(
                      selectedNode.label
                    )}`
                  )
                }}
                className="btn-secondary w-full text-xs py-2 flex items-center justify-center gap-2 text-slate-300 hover:text-white"
              >
                <Activity size={14} />
                Run Change Impact Analysis
              </button>
            </div>
          </div>
        )}
      </div>

      {/* ── Visual Legend ──────────────────────────────────────────────────── */}
      <div className="card p-3 border-surface-700/60 bg-surface-900/40 flex flex-wrap items-center justify-between gap-3 text-xs">
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-slate-400 font-semibold flex items-center gap-1">
            <Info size={13} className="text-slate-500" />
            Legend:
          </span>
          <div className="flex items-center gap-1.5 font-mono text-[11px]">
            <span className="w-2.5 h-2.5 rounded-full bg-brand-500 ring-2 ring-brand-400/50" /> Root Function
          </div>
          <div className="flex items-center gap-1.5 font-mono text-[11px]">
            <span className="w-2.5 h-2.5 rounded-full bg-emerald-500" /> Caller (Incoming)
          </div>
          <div className="flex items-center gap-1.5 font-mono text-[11px]">
            <span className="w-2.5 h-2.5 rounded-full bg-amber-500" /> Callee (Outgoing)
          </div>
          <div className="flex items-center gap-1.5 font-mono text-[11px]">
            <span className="w-2.5 h-2.5 rounded-full bg-indigo-500" /> Call Edge
          </div>
          <div className="flex items-center gap-1.5 font-mono text-[11px]">
            <span className="w-2.5 h-2.5 rounded-full bg-pink-500" /> Instantiation Edge
          </div>
          <div className="flex items-center gap-1.5 font-mono text-[11px]">
            <span className="w-2.5 h-2.5 rounded-full bg-purple-500" /> Inheritance Edge
          </div>
        </div>

        <div className="text-[11px] text-slate-500 font-mono">
          Click any function to inspect callers/callees or set as exploration root
        </div>
      </div>
    </div>
  )
}

export default function CallGraphPage() {
  return (
    <ReactFlowProvider>
      <CallGraphFlow />
    </ReactFlowProvider>
  )
}
