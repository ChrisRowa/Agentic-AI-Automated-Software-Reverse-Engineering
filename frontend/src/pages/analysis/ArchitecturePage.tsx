import React, { useState, useMemo, useCallback, useRef } from 'react'
import { useOutletContext, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import {
  Network,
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
  FolderGit2,
  Code2,
  Package,
  Boxes,
  ArrowRight,
  CornerDownRight,
  ExternalLink,
  Download,
  MapPin,
  Eye,
  Filter,
  CheckCircle2,
  AlertCircle,
  Loader2,
  ChevronRight,
  GitGraph,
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
import { getGraph } from '../../api/client'
import type { Project } from '../../store/appStore'
import {
  computeHierarchicalLayout,
  computeClusteredLayout,
  computeTieredLayout,
  exportGraphAsJSON,
  type LayoutAlgorithm,
} from '../../utils/graphLayout'

// ─── Node Type Color Palette & Icons ──────────────────────────────────────────

const NODE_CONFIG: Record<
  string,
  { label: string; bg: string; border: string; text: string; hex: string; icon: any }
> = {
  FILE: {
    label: 'FILE',
    bg: 'bg-blue-500/15',
    border: 'border-blue-500/40',
    text: 'text-blue-300',
    hex: '#3b82f6',
    icon: FileCode,
  },
  MODULE: {
    label: 'MODULE',
    bg: 'bg-amber-500/15',
    border: 'border-amber-500/40',
    text: 'text-amber-300',
    hex: '#f59e0b',
    icon: Boxes,
  },
  DIRECTORY: {
    label: 'DIR',
    bg: 'bg-cyan-500/15',
    border: 'border-cyan-500/40',
    text: 'text-cyan-300',
    hex: '#06b6d4',
    icon: FolderGit2,
  },
  PACKAGE: {
    label: 'PACKAGE',
    bg: 'bg-pink-500/15',
    border: 'border-pink-500/40',
    text: 'text-pink-300',
    hex: '#ec4899',
    icon: Package,
  },
  CLASS: {
    label: 'CLASS',
    bg: 'bg-purple-500/15',
    border: 'border-purple-500/40',
    text: 'text-purple-300',
    hex: '#8b5cf6',
    icon: Layers,
  },
  INTERFACE: {
    label: 'INTERFACE',
    bg: 'bg-teal-500/15',
    border: 'border-teal-500/40',
    text: 'text-teal-300',
    hex: '#14b8a6',
    icon: Layers,
  },
  FUNCTION: {
    label: 'FUNCTION',
    bg: 'bg-emerald-500/15',
    border: 'border-emerald-500/40',
    text: 'text-emerald-300',
    hex: '#10b981',
    icon: Code2,
  },
  METHOD: {
    label: 'METHOD',
    bg: 'bg-emerald-500/15',
    border: 'border-emerald-500/40',
    text: 'text-emerald-300',
    hex: '#10b981',
    icon: Code2,
  },
  DEPENDENCY: {
    label: 'DEPENDENCY',
    bg: 'bg-violet-500/15',
    border: 'border-violet-500/40',
    text: 'text-violet-300',
    hex: '#a855f7',
    icon: Package,
  },
  API: {
    label: 'API',
    bg: 'bg-rose-500/15',
    border: 'border-rose-500/40',
    text: 'text-rose-300',
    hex: '#ef4444',
    icon: Network,
  },
  PROJECT: {
    label: 'PROJECT',
    bg: 'bg-indigo-500/15',
    border: 'border-indigo-500/40',
    text: 'text-indigo-300',
    hex: '#6366f1',
    icon: Network,
  },
}

// ─── Custom Architecture Node Component ──────────────────────────────────────

interface ArchitectureNodeData {
  label: string
  nodeType: string
  file?: string
  lineStart?: number
  lineEnd?: number
  module?: string
  inDegree: number
  outDegree: number
  isSelected?: boolean
  isFocused?: boolean
  isDimmed?: boolean
  layoutDirection?: 'LR' | 'TB'
}

const ArchitectureNode = ({ data }: NodeProps<ArchitectureNodeData>) => {
  const cfg = NODE_CONFIG[data.nodeType] || NODE_CONFIG.FILE
  const Icon = cfg.icon

  const isSelected = data.isSelected
  const isFocused = data.isFocused
  const isDimmed = data.isDimmed

  let borderStyle = `border-surface-700/80 hover:border-surface-500`
  let ringStyle = ''

  if (isSelected) {
    borderStyle = 'border-sky-400'
    ringStyle = 'ring-2 ring-sky-400/70 shadow-[0_0_24px_rgba(56,189,248,0.4)] scale-[1.03]'
  } else if (isFocused) {
    borderStyle = 'border-brand-400'
    ringStyle = 'ring-2 ring-brand-400/50 shadow-[0_0_18px_rgba(99,102,241,0.3)]'
  }

  const opacityStyle = isDimmed ? 'opacity-20 grayscale' : 'opacity-100'
  const isTB = data.layoutDirection === 'TB'

  const fileName = data.file ? data.file.split('/').pop() || data.file : ''

  return (
    <div
      className={`relative min-w-[220px] max-w-[280px] rounded-xl bg-surface-950/95 border transition-all duration-200 cursor-pointer select-none backdrop-blur-md p-3 ${borderStyle} ${ringStyle} ${opacityStyle}`}
      style={{ boxShadow: '0 8px 24px rgba(0,0,0,0.5)' }}
    >
      {/* Target Handle */}
      <Handle
        type="target"
        position={isTB ? Position.Top : Position.Left}
        className="w-2.5 h-2.5 !bg-brand-400 !border-2 !border-surface-950 rounded-full"
      />

      {/* Header bar */}
      <div className="flex items-center justify-between gap-2 mb-1.5">
        <div className="flex items-center gap-1.5 min-w-0">
          <div className={`p-1 rounded-md border ${cfg.bg} ${cfg.border} ${cfg.text}`}>
            <Icon size={12} />
          </div>
          <span
            className={`text-[9px] font-bold px-1.5 py-0.5 rounded border uppercase tracking-wider ${cfg.bg} ${cfg.border} ${cfg.text}`}
          >
            {cfg.label}
          </span>
        </div>

        {/* Degree counts */}
        <div className="flex items-center gap-1 text-[10px] text-slate-400 font-mono">
          <span title="Incoming dependencies" className="text-emerald-400">
            ↓{data.inDegree}
          </span>
          <span className="text-slate-600">·</span>
          <span title="Outgoing dependencies" className="text-amber-400">
            ↑{data.outDegree}
          </span>
        </div>
      </div>

      {/* Label */}
      <div
        className="text-xs font-bold text-slate-100 font-mono tracking-tight leading-snug break-words"
        title={data.label}
      >
        {data.label}
      </div>

      {/* Location / Context Subtitle */}
      {fileName ? (
        <div
          className="text-[10px] text-slate-400 font-mono truncate mt-1 flex items-center gap-1"
          title={`${data.file}:${data.lineStart || 1}`}
        >
          <FileCode size={10} className="text-slate-500 flex-shrink-0" />
          <span className="truncate">{fileName}</span>
          {data.lineStart ? <span className="text-slate-500">:{data.lineStart}</span> : null}
        </div>
      ) : data.module ? (
        <div className="text-[10px] text-slate-500 font-mono truncate mt-1">
          mod: {data.module}
        </div>
      ) : null}

      {/* Source Handle */}
      <Handle
        type="source"
        position={isTB ? Position.Bottom : Position.Right}
        className="w-2.5 h-2.5 !bg-amber-400 !border-2 !border-surface-950 rounded-full"
      />
    </div>
  )
}

const NODE_TYPES = { architectureNode: ArchitectureNode }

// ─── Main Flow Component ──────────────────────────────────────────────────────

function ArchitectureFlow() {
  const project = useOutletContext<Project>()
  const navigate = useNavigate()
  const { setCenter, fitView, zoomIn, zoomOut } = useReactFlow()
  const containerRef = useRef<HTMLDivElement>(null)

  // View & Filter States
  const [layoutAlgorithm, setLayoutAlgorithm] = useState<LayoutAlgorithm>('hierarchical_lr')
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null)
  const [searchQuery, setSearchQuery] = useState('')
  const [searchFocused, setSearchFocused] = useState(false)
  const [scopeFilter, setScopeFilter] = useState<'all' | 'high_level' | 'classes' | 'functions'>('all')
  const [relFilters, setRelFilters] = useState<Record<string, boolean>>({
    CONTAINS: true,
    DEFINES: true,
    INSTANTIATES: true,
    IMPORTS: true,
    DEPENDS_ON: true,
    CALLS: true,
    INHERITS: true,
    IMPLEMENTS: true,
  })
  const [focusMode, setFocusMode] = useState<boolean>(false)
  const [showMinimap, setShowMinimap] = useState<boolean>(true)
  const [isFullscreen, setIsFullscreen] = useState<boolean>(false)

  // Fetch full knowledge graph from backend API
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['graph', project.id],
    queryFn: () => getGraph(project.id, { limit: 1500 }),
    enabled: ['COMPLETED', 'PARTIAL'].includes(project.status),
    staleTime: 60000,
  })

  const nodeTypes = useMemo(() => ({ architectureNode: ArchitectureNode }), [])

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
      const rel = String(e.relationship_type || '')
      const key = `${s}->${t}:${rel}`
      if (!seen.has(key)) {
        seen.add(key)
        deduped.push(e)
      }
    }
    return deduped
  }, [data?.edges])

  // Scope Filtering (High-level vs Detailed entities)
  const scopedNodes = useMemo(() => {
    return rawNodes.filter((n: any) => {
      const t = (n.node_type || '').toUpperCase()
      if (scopeFilter === 'high_level') {
        return ['PROJECT', 'DIRECTORY', 'FILE', 'MODULE', 'PACKAGE', 'DEPENDENCY', 'API'].includes(t)
      }
      if (scopeFilter === 'classes') {
        return ['CLASS', 'INTERFACE', 'FILE', 'MODULE'].includes(t)
      }
      if (scopeFilter === 'functions') {
        return ['FUNCTION', 'METHOD', 'CLASS', 'FILE'].includes(t)
      }
      return true
    })
  }, [rawNodes, scopeFilter])

  const scopedNodeIdSet = useMemo(() => {
    return new Set(scopedNodes.map((n: any) => String(n.id)))
  }, [scopedNodes])

  // Filter Edges by Relationship Type & Scope
  const filteredEdges = useMemo(() => {
    return rawEdges.filter((e: any) => {
      const rel = (e.relationship_type || '').toUpperCase()
      if (!relFilters[rel]) return false

      const s = String(e.source_id || e.source || '')
      const t = String(e.target_id || e.target || '')
      return scopedNodeIdSet.has(s) && scopedNodeIdSet.has(t)
    })
  }, [rawEdges, relFilters, scopedNodeIdSet])

  // Connected degrees for nodes
  const nodeDegrees = useMemo(() => {
    const inDeg: Record<string, number> = {}
    const outDeg: Record<string, number> = {}
    scopedNodes.forEach((n: any) => {
      const id = String(n.id)
      inDeg[id] = 0
      outDeg[id] = 0
    })
    filteredEdges.forEach((e: any) => {
      const s = String(e.source_id || e.source || '')
      const t = String(e.target_id || e.target || '')
      if (outDeg[s] !== undefined) outDeg[s]++
      if (inDeg[t] !== undefined) inDeg[t]++
    })
    return { inDeg, outDeg }
  }, [scopedNodes, filteredEdges])

  // 1st-degree neighborhood calculation for Focus Mode
  const focusContext = useMemo(() => {
    if (!selectedNodeId) return { neighborIds: new Set<string>() }

    const neighborIds = new Set<string>([selectedNodeId])
    filteredEdges.forEach((e: any) => {
      const s = String(e.source_id || e.source || '')
      const t = String(e.target_id || e.target || '')
      if (s === selectedNodeId) neighborIds.add(t)
      if (t === selectedNodeId) neighborIds.add(s)
    })
    return { neighborIds }
  }, [selectedNodeId, filteredEdges])

  // Active nodes based on Focus Mode
  const activeNodes = useMemo(() => {
    if (focusMode && selectedNodeId) {
      return scopedNodes.filter((n: any) => focusContext.neighborIds.has(String(n.id)))
    }
    return scopedNodes
  }, [scopedNodes, focusMode, selectedNodeId, focusContext.neighborIds])

  // Active edges based on Focus Mode
  const activeEdges = useMemo(() => {
    if (focusMode && selectedNodeId) {
      return filteredEdges.filter((e: any) => {
        const s = String(e.source_id || e.source || '')
        const t = String(e.target_id || e.target || '')
        return focusContext.neighborIds.has(s) && focusContext.neighborIds.has(t)
      })
    }
    return filteredEdges
  }, [filteredEdges, focusMode, selectedNodeId, focusContext.neighborIds])

  // Pre-calculate positions based on selected layout algorithm
  const nodePositions = useMemo(() => {
    const edgeSkeleton = activeEdges.map((e: any) => ({
      source: String(e.source_id || e.source || ''),
      target: String(e.target_id || e.target || ''),
    }))

    if (layoutAlgorithm === 'hierarchical_tb') {
      return computeHierarchicalLayout(activeNodes, edgeSkeleton, 'TB')
    }
    if (layoutAlgorithm === 'clustered') {
      return computeClusteredLayout(activeNodes, edgeSkeleton)
    }
    if (layoutAlgorithm === 'tiered') {
      return computeTieredLayout(activeNodes, edgeSkeleton)
    }
    // Default: hierarchical_lr
    return computeHierarchicalLayout(activeNodes, edgeSkeleton, 'LR')
  }, [activeNodes, activeEdges, layoutAlgorithm])

  // ReactFlow Nodes mapping
  const flowNodes: Node[] = useMemo(() => {
    const isTB = layoutAlgorithm === 'hierarchical_tb'

    return activeNodes.map((n: any) => {
      const nodeId = String(n.id)
      const isSelected = nodeId === selectedNodeId
      const isFocused = focusContext.neighborIds.has(nodeId)
      const isDimmed = !!selectedNodeId && !isSelected && !isFocused && !focusMode

      return {
        id: nodeId,
        type: 'architectureNode',
        position: nodePositions[nodeId] || { x: 50, y: 50 },
        data: {
          label: n.label || n.qualified_name || `node_${nodeId.slice(0, 6)}`,
          nodeType: (n.node_type || 'FILE').toUpperCase(),
          file: n.file_path,
          lineStart: n.line_start,
          lineEnd: n.line_end,
          module: n.module,
          inDegree: nodeDegrees.inDeg[nodeId] || 0,
          outDegree: nodeDegrees.outDeg[nodeId] || 0,
          isSelected,
          isFocused,
          isDimmed,
          layoutDirection: isTB ? 'TB' : 'LR',
        },
      }
    })
  }, [activeNodes, nodePositions, selectedNodeId, focusContext, nodeDegrees, layoutAlgorithm, focusMode])

  // ReactFlow Edges mapping
  const flowEdges: Edge[] = useMemo(() => {
    return activeEdges.map((e: any, idx: number) => {
      const src = String(e.source_id || e.source || '')
      const tgt = String(e.target_id || e.target || '')
      const rel = (e.relationship_type || 'RELATES_TO').toUpperCase()

      const isConnected = selectedNodeId ? src === selectedNodeId || tgt === selectedNodeId : false
      const isDimmed = !!selectedNodeId && !isConnected && !focusMode

      // Stylistic colors per relationship
      let strokeColor = '#64748b'
      let strokeDash: string | undefined = undefined
      let animated = false

      if (rel === 'CONTAINS' || rel === 'DEFINES') {
        strokeColor = '#06b6d4' // Cyan
        strokeDash = '4,4'
      } else if (rel === 'INSTANTIATES') {
        strokeColor = '#ec4899' // Pink
        animated = true
      } else if (rel === 'IMPORTS') {
        strokeColor = '#10b981' // Emerald
      } else if (rel === 'DEPENDS_ON') {
        strokeColor = '#a855f7' // Purple
      } else if (rel === 'CALLS') {
        strokeColor = '#6366f1' // Indigo
        animated = true
      } else if (rel === 'INHERITS' || rel === 'IMPLEMENTS') {
        strokeColor = '#f59e0b' // Amber
      }

      if (isConnected) {
        strokeColor = '#38bdf8' // Sky highlight
        animated = true
      }

      return {
        id: String(e.id || `e-${src}-${tgt}-${idx}`),
        source: src,
        target: tgt,
        type: 'smoothstep',
        animated,
        label: isConnected || selectedNodeId ? rel : undefined,
        style: {
          stroke: isConnected ? '#38bdf8' : strokeColor,
          strokeWidth: isConnected ? 2.5 : 1.4,
          strokeDasharray: strokeDash,
          opacity: isDimmed ? 0.15 : 0.85,
          transition: 'all 0.2s ease',
        },
        markerEnd: {
          type: MarkerType.ArrowClosed,
          width: 13,
          height: 13,
          color: isConnected ? '#38bdf8' : strokeColor,
        },
        labelStyle: {
          fill: '#94a3b8',
          fontSize: 9,
          fontWeight: 600,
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
  }, [activeEdges, selectedNodeId, focusMode])

  // Currently selected node object for Details Drawer
  const selectedNode = useMemo(() => {
    if (!selectedNodeId) return null
    return rawNodes.find((n: any) => String(n.id) === selectedNodeId) || null
  }, [selectedNodeId, rawNodes])

  // Relationships connected to the selected node
  const selectedNodeRelations = useMemo(() => {
    if (!selectedNodeId) return { incoming: [], outgoing: [] }

    const incoming: any[] = []
    const outgoing: any[] = []

    rawEdges.forEach((e: any) => {
      const s = String(e.source_id || e.source || '')
      const t = String(e.target_id || e.target || '')

      if (t === selectedNodeId) {
        const sourceNode = rawNodes.find((n: any) => String(n.id) === s)
        incoming.push({ edge: e, node: sourceNode })
      }
      if (s === selectedNodeId) {
        const targetNode = rawNodes.find((n: any) => String(n.id) === t)
        outgoing.push({ edge: e, node: targetNode })
      }
    })

    return { incoming, outgoing }
  }, [selectedNodeId, rawEdges, rawNodes])

  // Search results
  const searchResults = useMemo(() => {
    if (!searchQuery.trim()) return []
    const q = searchQuery.toLowerCase().trim()
    return rawNodes
      .filter((n: any) => {
        const label = (n.label || '').toLowerCase()
        const qname = (n.qualified_name || '').toLowerCase()
        const fpath = (n.file_path || '').toLowerCase()
        return label.includes(q) || qname.includes(q) || fpath.includes(q)
      })
      .slice(0, 10)
  }, [searchQuery, rawNodes])

  // Select node & center canvas
  const handleSelectNode = useCallback(
    (nodeId: string) => {
      setSelectedNodeId(nodeId)
      const target = flowNodes.find((n) => n.id === nodeId)
      if (target) {
        setCenter(target.position.x + 110, target.position.y + 40, {
          zoom: 1.1,
          duration: 500,
        })
      }
    },
    [flowNodes, setCenter]
  )

  const clearSelection = () => {
    setSelectedNodeId(null)
    setFocusMode(false)
  }

  // Statistics Summary
  const stats = useMemo(() => {
    const totalNodes = rawNodes.length
    const totalEdges = rawEdges.length
    const filesCount = rawNodes.filter((n: any) => n.node_type === 'FILE').length
    const classesCount = rawNodes.filter((n: any) => n.node_type === 'CLASS').length
    const functionsCount = rawNodes.filter((n: any) => n.node_type === 'FUNCTION' || n.node_type === 'METHOD').length
    const depsCount = rawNodes.filter((n: any) => n.node_type === 'DEPENDENCY' || n.node_type === 'PACKAGE').length

    return {
      totalNodes,
      totalEdges,
      filesCount,
      classesCount,
      functionsCount,
      depsCount,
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
            <div className="w-8 h-8 rounded-lg bg-brand-500/15 border border-brand-500/30 flex items-center justify-center text-brand-400">
              <Network size={18} />
            </div>
            <div>
              <h1 className="text-xl font-bold text-slate-100 flex items-center gap-2">
                Architecture Exploration
              </h1>
              <p className="text-xs text-slate-400">
                Interactive Program Knowledge Graph (PKG) with multi-paradigm layout &amp; structural clustering
              </p>
            </div>
          </div>
        </div>

        {/* Live Grounded Statistics Badges */}
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <div className="px-2.5 py-1 rounded bg-surface-900 border border-surface-800 flex items-center gap-1.5" title="Total nodes in PKG">
            <span className="text-slate-400">Nodes:</span>
            <span className="font-mono font-bold text-slate-200">{stats.totalNodes}</span>
          </div>
          <div className="px-2.5 py-1 rounded bg-surface-900 border border-surface-800 flex items-center gap-1.5" title="Source files">
            <span className="text-slate-400">Files:</span>
            <span className="font-mono font-bold text-blue-400">{stats.filesCount}</span>
          </div>
          <div className="px-2.5 py-1 rounded bg-surface-900 border border-surface-800 flex items-center gap-1.5" title="Extracted classes">
            <span className="text-slate-400">Classes:</span>
            <span className="font-mono font-bold text-purple-400">{stats.classesCount}</span>
          </div>
          <div className="px-2.5 py-1 rounded bg-surface-900 border border-surface-800 flex items-center gap-1.5" title="Functions & methods">
            <span className="text-slate-400">Functions:</span>
            <span className="font-mono font-bold text-emerald-400">{stats.functionsCount}</span>
          </div>
          <div className="px-2.5 py-1 rounded bg-surface-900 border border-surface-800 flex items-center gap-1.5" title="Total relationship edges">
            <span className="text-slate-400">Edges:</span>
            <span className="font-mono font-bold text-indigo-400">{stats.totalEdges}</span>
          </div>
          <div className="px-2.5 py-1 rounded bg-brand-500/10 border border-brand-500/30 flex items-center gap-1.5 text-brand-300 font-mono">
            <span>Rendered:</span>
            <span className="font-bold">{stats.visibleNodes}N / {stats.visibleEdges}E</span>
          </div>
        </div>
      </div>

      {/* ── Toolbar: Search, Filters, Layouts & Canvas Controls ─────────────── */}
      <div className="card p-2.5 border-surface-700/60 bg-surface-900/90 flex flex-wrap items-center justify-between gap-2.5">
        {/* Search input with autocomplete */}
        <div className="relative min-w-[260px] max-w-[360px] flex-1">
          <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            className="input w-full pl-9 pr-7 text-xs py-1.5 bg-surface-950 border-surface-700 focus:border-brand-500 font-mono text-slate-200"
            placeholder="Search entity, class, file path..."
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

          {/* Search Dropdown */}
          {searchFocused && searchQuery.trim() && (
            <div className="absolute left-0 right-0 top-full mt-1 bg-surface-950 border border-surface-700 rounded-lg shadow-2xl z-50 max-h-60 overflow-y-auto divide-y divide-surface-800">
              {searchResults.length === 0 ? (
                <div className="p-3 text-xs text-slate-400 text-center font-sans">
                  No matching architecture entity found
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
                      <div className="text-[10px] text-slate-500 truncate">{item.file_path || 'No file'}</div>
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

        {/* Scope Selector (High-level vs Detailed) */}
        <div className="flex items-center gap-1 bg-surface-950 p-1 rounded-lg border border-surface-800 text-xs">
          <span className="text-slate-500 px-2 text-[11px] font-medium">Scope:</span>
          {[
            { id: 'all', label: 'All Entities' },
            { id: 'high_level', label: 'High-Level (Files/APIs)' },
            { id: 'classes', label: 'Classes' },
            { id: 'functions', label: 'Functions' },
          ].map((s) => (
            <button
              key={s.id}
              onClick={() => setScopeFilter(s.id as any)}
              className={`px-2.5 py-1 rounded text-[11px] font-medium transition-colors ${
                scopeFilter === s.id ? 'bg-brand-600 text-white' : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              {s.label}
            </button>
          ))}
        </div>

        {/* Layout Algorithm Selector */}
        <div className="flex items-center gap-1 bg-surface-950 p-1 rounded-lg border border-surface-800 text-xs">
          <span className="text-slate-500 px-2 text-[11px] font-medium">Layout:</span>
          {[
            { id: 'hierarchical_lr', label: 'Hierarchical (L→R)' },
            { id: 'hierarchical_tb', label: 'Layered (T↓B)' },
            { id: 'clustered', label: 'Clustered' },
            { id: 'tiered', label: 'Tiers' },
          ].map((l) => (
            <button
              key={l.id}
              onClick={() => setLayoutAlgorithm(l.id as any)}
              className={`px-2.5 py-1 rounded text-[11px] font-medium transition-colors ${
                layoutAlgorithm === l.id ? 'bg-brand-600 text-white' : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              {l.label}
            </button>
          ))}
        </div>

        {/* Action Controls: Zoom, Fit, Focus Mode, Export, Minimap, Fullscreen */}
        <div className="flex items-center gap-1.5">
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

          {selectedNodeId && (
            <button
              onClick={() => setFocusMode(!focusMode)}
              className={`px-2.5 py-1 rounded text-xs font-medium border flex items-center gap-1 transition-colors ${
                focusMode
                  ? 'bg-amber-500/20 text-amber-300 border-amber-500/50'
                  : 'bg-surface-800 text-slate-300 border-surface-700 hover:bg-surface-700'
              }`}
              title="Isolate selected node and its direct connections"
            >
              <Eye size={12} /> {focusMode ? 'Exit Focus' : 'Focus Mode'}
            </button>
          )}

          <button
            onClick={() => setShowMinimap(!showMinimap)}
            className={`p-1.5 rounded border text-xs transition-colors ${
              showMinimap
                ? 'bg-brand-600/20 text-brand-300 border-brand-500/40'
                : 'bg-surface-800 text-slate-400 border-surface-700'
            }`}
            title="Toggle Minimap"
          >
            <MapPin size={14} />
          </button>

          <button
            onClick={() => exportGraphAsJSON(flowNodes, flowEdges, project.name)}
            className="p-1.5 rounded bg-surface-800 border border-surface-700 hover:bg-surface-700 text-slate-300"
            title="Export Graph Data (JSON)"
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
              title="Clear Selected Node"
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
            <span className="text-sm font-medium">Extracting Program Knowledge Graph from AST...</span>
          </div>
        ) : error ? (
          <div className="h-full flex flex-col items-center justify-center gap-3 text-rose-400 p-6 text-center">
            <AlertCircle size={36} />
            <div className="text-base font-semibold">Failed to load Knowledge Graph</div>
            <p className="text-xs text-slate-400 max-w-md">
              {String((error as any)?.message || 'An error occurred while loading graph data.')}
            </p>
            <button onClick={() => refetch()} className="btn-primary text-xs mt-2">
              Retry
            </button>
          </div>
        ) : flowNodes.length === 0 ? (
          <div className="h-full flex flex-col items-center justify-center gap-3 text-slate-400 p-8 text-center">
            <Network size={48} className="text-slate-600 mb-1 opacity-60" />
            <h3 className="text-base font-semibold text-slate-200">No Architecture Nodes Found</h3>
            <p className="text-xs text-slate-400 max-w-md">
              Zero entities match the current scope or relationship filters. Try switching the Scope selector to "All Entities" or resetting the filters.
            </p>
            <button
              onClick={() => {
                setScopeFilter('all')
                setRelFilters({
                  CONTAINS: true,
                  IMPORTS: true,
                  DEPENDS_ON: true,
                  CALLS: true,
                  INHERITS: true,
                  IMPLEMENTS: true,
                })
              }}
              className="btn-primary text-xs mt-2"
            >
              Reset Filters
            </button>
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
                  const cfg = NODE_CONFIG[n.data?.nodeType]
                  return cfg ? cfg.hex : '#64748b'
                }}
                maskColor="rgba(7, 11, 20, 0.8)"
                className="!bg-surface-900 !border !border-surface-800 !rounded-lg overflow-hidden !bottom-4 !right-4"
              />
            )}
          </ReactFlow>
        )}

        {/* ── Slide-Over Node Details Drawer ─────────────────────────────────── */}
        {selectedNode && (
          <div className="absolute top-0 right-0 bottom-0 w-96 bg-surface-950/95 border-l border-surface-800 shadow-2xl backdrop-blur-xl p-5 flex flex-col z-20 overflow-y-auto animate-fade-in">
            {/* Drawer Header */}
            <div className="flex items-start justify-between gap-3 pb-3 border-b border-surface-800">
              <div className="min-w-0">
                <div className="flex items-center gap-2 mb-1">
                  <span className="text-[10px] font-bold px-2 py-0.5 rounded border uppercase tracking-wider bg-brand-500/20 text-brand-300 border-brand-500/40 font-mono">
                    {selectedNode.node_type}
                  </span>
                  <span className="text-[10px] text-emerald-400 font-mono flex items-center gap-1">
                    <CheckCircle2 size={11} /> Grounded Entity
                  </span>
                </div>
                <h3 className="text-base font-bold text-slate-100 font-mono break-all leading-tight">
                  {selectedNode.label}
                </h3>
              </div>
              <button
                onClick={clearSelection}
                className="text-slate-400 hover:text-slate-200 p-1 rounded-md hover:bg-surface-800 transition-colors"
                title="Close drawer"
              >
                <X size={16} />
              </button>
            </div>

            {/* Drawer Content */}
            <div className="space-y-4 py-3 flex-1 text-xs">
              {/* Provenance Metadata */}
              <div className="bg-surface-900/90 rounded-lg p-3 border border-surface-800 space-y-2 font-mono">
                <div>
                  <div className="text-[10px] uppercase font-semibold text-slate-500">Qualified Name</div>
                  <div className="text-slate-200 break-all text-[11px] mt-0.5">
                    {selectedNode.qualified_name || selectedNode.label}
                  </div>
                </div>

                {selectedNode.file_path && (
                  <div>
                    <div className="text-[10px] uppercase font-semibold text-slate-500">File Path</div>
                    <div className="text-slate-300 break-all text-[11px] mt-0.5 flex items-center gap-1.5">
                      <FileCode size={13} className="text-brand-400 flex-shrink-0" />
                      <span>{selectedNode.file_path}</span>
                    </div>
                  </div>
                )}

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

              {/* Incoming Relationships */}
              <div>
                <div className="flex items-center justify-between mb-1.5 font-mono">
                  <span className="font-semibold text-slate-300 flex items-center gap-1 text-xs">
                    <CornerDownRight size={13} className="text-emerald-400" />
                    Incoming ({selectedNodeRelations.incoming.length})
                  </span>
                  <span className="text-[10px] text-slate-500">Referenced by</span>
                </div>

                {selectedNodeRelations.incoming.length === 0 ? (
                  <div className="p-2 rounded bg-surface-900/40 border border-surface-800/60 text-slate-500 text-[11px] italic">
                    No incoming relationships recorded
                  </div>
                ) : (
                  <div className="space-y-1.5 max-h-36 overflow-y-auto pr-1">
                    {selectedNodeRelations.incoming.map((item: any, i: number) => (
                      <button
                        key={i}
                        onClick={() => item.node && handleSelectNode(String(item.node.id))}
                        className="w-full text-left p-2 rounded bg-emerald-950/20 border border-emerald-800/40 hover:border-emerald-500/60 text-emerald-200 flex items-center justify-between group transition-colors font-mono"
                      >
                        <div className="min-w-0 pr-2">
                          <div className="font-bold truncate text-[11px]">
                            {item.node?.label || 'External/Unknown'}
                          </div>
                          <div className="text-[9px] text-emerald-400/80 truncate">
                            {item.edge.relationship_type}
                          </div>
                        </div>
                        <ChevronRight size={13} className="text-emerald-400/50 group-hover:text-emerald-300 flex-shrink-0" />
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {/* Outgoing Relationships */}
              <div>
                <div className="flex items-center justify-between mb-1.5 font-mono">
                  <span className="font-semibold text-slate-300 flex items-center gap-1 text-xs">
                    <ArrowRight size={13} className="text-amber-400" />
                    Outgoing ({selectedNodeRelations.outgoing.length})
                  </span>
                  <span className="text-[10px] text-slate-500">Dependencies</span>
                </div>

                {selectedNodeRelations.outgoing.length === 0 ? (
                  <div className="p-2 rounded bg-surface-900/40 border border-surface-800/60 text-slate-500 text-[11px] italic">
                    No outgoing relationships recorded
                  </div>
                ) : (
                  <div className="space-y-1.5 max-h-36 overflow-y-auto pr-1">
                    {selectedNodeRelations.outgoing.map((item: any, i: number) => (
                      <button
                        key={i}
                        onClick={() => item.node && handleSelectNode(String(item.node.id))}
                        className="w-full text-left p-2 rounded bg-amber-950/20 border border-amber-800/40 hover:border-amber-500/60 text-amber-200 flex items-center justify-between group transition-colors font-mono"
                      >
                        <div className="min-w-0 pr-2">
                          <div className="font-bold truncate text-[11px]">
                            {item.node?.label || 'External/Unknown'}
                          </div>
                          <div className="text-[9px] text-amber-400/80 truncate">
                            {item.edge.relationship_type}
                          </div>
                        </div>
                        <ChevronRight size={13} className="text-amber-400/50 group-hover:text-amber-300 flex-shrink-0" />
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>

            {/* Drawer Footer Actions */}
            <div className="pt-3 border-t border-surface-800 space-y-2">
              {selectedNode.file_path && (
                <button
                  onClick={() => {
                    navigate(
                      `/analysis/${project.id}/code?file=${encodeURIComponent(
                        selectedNode.file_path
                      )}&line=${selectedNode.line_start || 1}`
                    )
                  }}
                  className="btn-primary w-full text-xs py-2 flex items-center justify-center gap-2"
                >
                  <Code2 size={14} />
                  Inspect in Code Explorer
                </button>
              )}

              {['FUNCTION', 'METHOD'].includes(selectedNode.node_type) && (
                <button
                  onClick={() => {
                    navigate(
                      `/analysis/${project.id}/call-graph?root=${encodeURIComponent(
                        selectedNode.id
                      )}`
                    )
                  }}
                  className="btn-secondary w-full text-xs py-2 flex items-center justify-center gap-2 text-slate-300 hover:text-white"
                >
                  <GitGraph size={14} />
                  Open in Call Graph Explorer
                </button>
              )}
            </div>
          </div>
        )}
      </div>

      {/* ── Visual Legend ──────────────────────────────────────────────────── */}
      <div className="card p-3 border-surface-700/60 bg-surface-900/40 flex flex-wrap items-center justify-between gap-3 text-xs">
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-slate-400 font-semibold flex items-center gap-1">
            <Info size={13} className="text-slate-500" />
            Entity Legend:
          </span>
          {Object.entries(NODE_CONFIG).slice(0, 7).map(([type, cfg]) => {
            const Icon = cfg.icon
            return (
              <div key={type} className="flex items-center gap-1.5 font-mono text-[11px]">
                <div className={`p-0.5 rounded ${cfg.bg} ${cfg.border} ${cfg.text} border`}>
                  <Icon size={10} />
                </div>
                <span className="text-slate-300">{cfg.label}</span>
              </div>
            )
          })}
        </div>

        <div className="flex flex-wrap items-center gap-3 font-mono text-[11px]">
          <span className="text-slate-400 font-semibold">Relationships:</span>
          <div className="flex items-center gap-1.5 text-cyan-400">
            <span className="w-3 h-0.5 bg-cyan-400 border-dashed inline-block" /> CONTAINS / DEFINES
          </div>
          <div className="flex items-center gap-1.5 text-pink-400">
            <span className="w-3 h-0.5 bg-pink-400 inline-block" /> INSTANTIATES
          </div>
          <div className="flex items-center gap-1.5 text-emerald-400">
            <span className="w-3 h-0.5 bg-emerald-400 inline-block" /> IMPORTS
          </div>
          <div className="flex items-center gap-1.5 text-indigo-400">
            <span className="w-3 h-0.5 bg-indigo-400 inline-block" /> CALLS
          </div>
          <div className="flex items-center gap-1.5 text-amber-400">
            <span className="w-3 h-0.5 bg-amber-400 inline-block" /> INHERITS
          </div>
          <div className="flex items-center gap-1.5 text-purple-400">
            <span className="w-3 h-0.5 bg-purple-400 inline-block" /> DEPENDS_ON
          </div>
        </div>
      </div>
    </div>
  )
}

export default function ArchitecturePage() {
  return (
    <ReactFlowProvider>
      <ArchitectureFlow />
    </ReactFlowProvider>
  )
}
