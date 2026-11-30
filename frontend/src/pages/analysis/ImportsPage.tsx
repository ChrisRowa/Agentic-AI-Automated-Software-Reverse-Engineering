import React, { useState, useMemo } from 'react'
import { useOutletContext } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import {
  Boxes, FileCode, Package, Library, HelpCircle, Search, Filter,
  Layers, ArrowRight, CornerDownRight, ExternalLink, Network,
  Table, RefreshCw, ChevronRight, Hash, Info, CheckCircle2,
  Copy, Check, AlertTriangle, AlertCircle
} from 'lucide-react'
import ReactFlow, { Background, Controls, MiniMap } from 'reactflow'
import type { Node, Edge } from 'reactflow'
import 'reactflow/dist/style.css'
import { getProjectImports, type ImportRecord } from '../../api/client'
import type { Project } from '../../store/appStore'

const CATEGORY_COLORS: Record<string, { bg: string; text: string; border: string; hex: string }> = {
  INTERNAL: { bg: 'bg-emerald-500/10', text: 'text-emerald-400', border: 'border-emerald-500/30', hex: '#10b981' },
  EXTERNAL: { bg: 'bg-purple-500/10', text: 'text-purple-400', border: 'border-purple-500/30', hex: '#a855f7' },
  STANDARD_LIBRARY: { bg: 'bg-sky-500/10', text: 'text-sky-400', border: 'border-sky-500/30', hex: '#0284c7' },
  UNRESOLVED: { bg: 'bg-amber-500/10', text: 'text-amber-400', border: 'border-amber-500/30', hex: '#f59e0b' },
}

export default function ImportsPage() {
  const project = useOutletContext<Project>()

  const [activeCategory, setActiveCategory] = useState<string>('ALL')
  const [selectedType, setSelectedType] = useState<string>('ALL')
  const [searchQuery, setSearchQuery] = useState<string>('')
  const [selectedFile, setSelectedFile] = useState<string>('ALL')
  const [viewMode, setViewMode] = useState<'both' | 'table' | 'graph'>('both')
  const [selectedNode, setSelectedNode] = useState<string | null>(null)
  const [copiedId, setCopiedId] = useState<string | null>(null)

  const isCompletedOrPartial = ['COMPLETED', 'PARTIAL'].includes(project.status)

  const { data: importData, isLoading, error, refetch } = useQuery({
    queryKey: ['imports', project.id],
    queryFn: () => getProjectImports(project.id),
    enabled: isCompletedOrPartial,
    refetchInterval: isCompletedOrPartial ? false : 3000,
  })

  // Normalize record attributes for uniform access across schemas
  const allImports = useMemo(() => {
    const raw = importData?.imports || []
    return raw.map((imp, idx) => {
      const cat = (imp.category || imp.dependency_category || 'UNRESOLVED').toUpperCase()
      const mod = imp.module_name || imp.imported_module || 'unknown'
      const sym = imp.symbol_name || imp.imported_symbol || null
      const target = imp.target_file || imp.resolved_target || null
      const recId = imp.id || `${imp.source_file}:${imp.line_number || idx}:${mod}:${sym || ''}`
      return {
        ...imp,
        id: recId,
        category: cat,
        module_name: mod,
        symbol_name: sym,
        target_file: target,
      } as ImportRecord
    })
  }, [importData])

  const summary = importData?.summary
  const graphData = importData?.graph

  // Distinct import types and files for dropdowns
  const availableTypes = useMemo(() => {
    const s = new Set<string>()
    allImports.forEach((imp) => {
      if (imp.import_type) s.add(imp.import_type)
    })
    return Array.from(s).sort()
  }, [allImports])

  const availableFiles = useMemo(() => {
    const s = new Set<string>()
    allImports.forEach((imp) => {
      if (imp.source_file) s.add(imp.source_file)
    })
    return Array.from(s).sort()
  }, [allImports])

  // Filtered imports for table
  const filteredImports = useMemo(() => {
    return allImports.filter((imp) => {
      const cat = imp.category.toUpperCase()
      const mod = imp.module_name.toLowerCase()
      const sym = (imp.symbol_name || '').toLowerCase()
      const src = imp.source_file.toLowerCase()
      const alias = (imp.alias || '').toLowerCase()

      if (activeCategory !== 'ALL' && cat !== activeCategory.toUpperCase()) return false
      if (selectedType !== 'ALL' && imp.import_type !== selectedType) return false
      if (selectedFile !== 'ALL' && imp.source_file !== selectedFile) return false
      if (selectedNode && imp.source_file !== selectedNode && mod !== selectedNode.toLowerCase()) {
        return false
      }
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase()
        const matchesModule = mod.includes(q)
        const matchesSymbol = sym.includes(q)
        const matchesSource = src.includes(q)
        const matchesAlias = alias.includes(q)
        if (!matchesModule && !matchesSymbol && !matchesSource && !matchesAlias) return false
      }
      return true
    })
  }, [allImports, activeCategory, selectedType, selectedFile, selectedNode, searchQuery])

  // High coupling files (most imports per file)
  const highCouplingFiles = useMemo(() => {
    const counts: Record<string, number> = {}
    allImports.forEach((i) => {
      counts[i.source_file] = (counts[i.source_file] || 0) + 1
    })
    return Object.entries(counts)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 5)
      .map(([file, count]) => ({ file, count }))
  }, [allImports])

  // ReactFlow nodes & edges
  const [flowNodes, flowEdges] = useMemo(() => {
    if (!graphData) return [[], []]

    const nodes: Node[] = []
    const edges: Edge[] = []

    // Group nodes by category or node_type for layout
    const sourceFiles: any[] = []
    const internalMods: any[] = []
    const externalPkgs: any[] = []
    const stdlibs: any[] = []
    const unresolveds: any[] = []

    graphData.nodes.forEach((n) => {
      const cat = (n.category || (
        n.node_type === 'FILE' ? 'INTERNAL' :
        n.node_type === 'DEPENDENCY' ? 'EXTERNAL' :
        n.node_type === 'PACKAGE' ? 'STANDARD_LIBRARY' : 'UNRESOLVED'
      )).toUpperCase()

      const nodeWithCat = { ...n, category: cat }
      if (n.node_type === 'FILE') sourceFiles.push(nodeWithCat)
      else if (cat === 'INTERNAL') internalMods.push(nodeWithCat)
      else if (cat === 'EXTERNAL') externalPkgs.push(nodeWithCat)
      else if (cat === 'STANDARD_LIBRARY') stdlibs.push(nodeWithCat)
      else unresolveds.push(nodeWithCat)
    })

    const addNodesColumn = (group: any[], colIndex: number, defaultHex: string) => {
      group.slice(0, 50).forEach((n, rowIndex) => {
        const hex = CATEGORY_COLORS[n.category || '']?.hex || defaultHex
        const isSelected = selectedNode === n.id
        nodes.push({
          id: n.id,
          position: { x: colIndex * 260, y: rowIndex * 65 },
          data: { label: n.label, ...n },
          style: {
            background: isSelected ? '#1e1b4b' : '#0f172a',
            color: '#f8fafc',
            border: `1.5px solid ${isSelected ? '#38bdf8' : hex}`,
            borderRadius: '8px',
            padding: '8px 12px',
            fontSize: '11px',
            fontFamily: 'monospace',
            boxShadow: isSelected ? '0 0 15px rgba(56, 189, 248, 0.4)' : '0 2px 6px rgba(0,0,0,0.5)',
            width: '210px',
            cursor: 'pointer',
          },
        })
      })
    }

    addNodesColumn(sourceFiles, 0, '#3b82f6')
    addNodesColumn(internalMods, 1, '#10b981')
    addNodesColumn(externalPkgs, 2, '#a855f7')
    addNodesColumn(stdlibs, 3, '#0284c7')
    addNodesColumn(unresolveds, 4, '#f59e0b')

    graphData.edges.slice(0, 150).forEach((e, idx) => {
      const src = e.source || e.source_id || ''
      const tgt = e.target || e.target_id || ''
      const edgeType = e.edge_type || e.relationship_type || 'IMPORTS'
      const isInternal = edgeType === 'IMPORTS'
      const edgeColor = isInternal ? '#10b981' : '#a855f7'
      const isConnected = selectedNode ? src === selectedNode || tgt === selectedNode : false

      edges.push({
        id: e.id || `e-${idx}-${src}-${tgt}`,
        source: src,
        target: tgt,
        animated: isConnected,
        style: {
          stroke: isConnected ? '#38bdf8' : edgeColor,
          strokeWidth: isConnected ? 2.5 : 1.2,
          opacity: selectedNode && !isConnected ? 0.2 : 0.8,
        },
      })
    })

    return [nodes, edges]
  }, [graphData, selectedNode])

  const copyToClipboard = (text: string, id: string) => {
    navigator.clipboard.writeText(text)
    setCopiedId(id)
    setTimeout(() => setCopiedId(null), 2000)
  }

  // 1. Handling Failed Analysis
  if (project.status === 'FAILED') {
    return (
      <div className="max-w-xl mx-auto py-16 text-center space-y-4">
        <div className="w-16 h-16 rounded-2xl bg-red-500/20 border border-red-500/30 flex items-center justify-center mx-auto text-red-400">
          <AlertCircle size={28} />
        </div>
        <h2 className="text-xl font-bold text-slate-100">Analysis Failed</h2>
        <p className="text-sm text-slate-400">
          The reverse engineering analysis for this project could not be completed.
        </p>
        {project.error_message && (
          <div className="text-left font-mono text-xs text-red-400/90 bg-red-950/40 p-3 rounded-lg border border-red-900/40">
            {project.error_message}
          </div>
        )}
      </div>
    )
  }

  // 2. Handling In-Progress Analysis (Prevent silent 0-metrics screen)
  if (!isCompletedOrPartial) {
    return (
      <div className="max-w-xl mx-auto py-16 text-center space-y-6">
        <div className="w-16 h-16 rounded-2xl bg-brand-600/20 border border-brand-500/30 flex items-center justify-center mx-auto animate-pulse">
          <RefreshCw size={28} className="text-brand-400 animate-spin" />
        </div>
        <div>
          <h2 className="text-xl font-bold text-slate-100">Analyzing Project Imports...</h2>
          <p className="text-sm text-slate-400 mt-1">
            Current Status: <span className="font-mono text-brand-300 font-semibold">{project.status.replace(/_/g, ' ')}</span>
          </p>
          <p className="text-xs text-slate-500 mt-2">
            Extracting AST symbols, resolving internal module boundaries, and classifying dependencies.
          </p>
        </div>
      </div>
    )
  }

  // 3. Handling Query Loading
  if (isLoading) {
    return (
      <div className="max-w-xl mx-auto py-16 text-center space-y-4">
        <div className="w-12 h-12 rounded-xl bg-surface-800 border border-surface-700 flex items-center justify-center mx-auto text-brand-400">
          <RefreshCw size={24} className="animate-spin" />
        </div>
        <p className="text-sm text-slate-400">Loading import analysis records & dependency graph...</p>
      </div>
    )
  }

  // 4. Handling Query Error
  if (error) {
    return (
      <div className="max-w-xl mx-auto py-16 text-center space-y-4">
        <div className="w-12 h-12 rounded-xl bg-amber-500/20 border border-amber-500/30 flex items-center justify-center mx-auto text-amber-400">
          <AlertTriangle size={24} />
        </div>
        <h3 className="text-base font-semibold text-slate-200">Unable to Load Import Analysis</h3>
        <p className="text-xs text-slate-400">{(error as any)?.message || 'An error occurred fetching imports.'}</p>
        <button
          onClick={() => refetch()}
          className="px-4 py-1.5 bg-brand-600 hover:bg-brand-500 text-white rounded text-xs font-medium"
        >
          Retry
        </button>
      </div>
    )
  }

  return (
    <div className="space-y-6 animate-fade-in pb-10">
      {/* Top Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-brand-500/15 border border-brand-500/30 flex items-center justify-center text-brand-400">
              <Boxes size={20} />
            </div>
            <div>
              <h1 className="text-xl font-bold text-slate-100">Import Detection & Relationship Analysis</h1>
              <p className="text-xs text-slate-400 mt-0.5">
                AST-extracted module imports, 4-way dependency classification & directional relationship graph
              </p>
            </div>
          </div>
        </div>

        {/* View Mode Switcher */}
        <div className="flex items-center gap-2 bg-surface-900/80 p-1 rounded-lg border border-surface-700/60 self-start md:self-auto">
          <button
            onClick={() => setViewMode('both')}
            className={`px-3 py-1.5 rounded text-xs font-medium transition-colors flex items-center gap-1.5 ${
              viewMode === 'both' ? 'bg-brand-600 text-white' : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Layers size={14} /> Split View
          </button>
          <button
            onClick={() => setViewMode('table')}
            className={`px-3 py-1.5 rounded text-xs font-medium transition-colors flex items-center gap-1.5 ${
              viewMode === 'table' ? 'bg-brand-600 text-white' : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Table size={14} /> Details Table
          </button>
          <button
            onClick={() => setViewMode('graph')}
            className={`px-3 py-1.5 rounded text-xs font-medium transition-colors flex items-center gap-1.5 ${
              viewMode === 'graph' ? 'bg-brand-600 text-white' : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Network size={14} /> Import Graph
          </button>
          <button
            onClick={() => refetch()}
            title="Refresh Analysis"
            className="p-1.5 text-slate-400 hover:text-slate-200 hover:bg-surface-800 rounded transition-colors"
          >
            <RefreshCw size={14} className={isLoading ? 'animate-spin' : ''} />
          </button>
        </div>
      </div>

      {/* Zero Imports Notice if project genuinely has 0 imports */}
      {summary?.total_imports === 0 && (
        <div className="p-4 rounded-xl bg-surface-900/60 border border-surface-700/60 flex items-start gap-3">
          <Info size={18} className="text-blue-400 mt-0.5 shrink-0" />
          <div className="text-xs text-slate-300">
            <span className="font-semibold text-slate-100">No import statements detected.</span>
            <p className="text-slate-400 mt-0.5">
              The project files either contain standalone scripts without imports, or non-code documentation files.
            </p>
          </div>
        </div>
      )}

      {/* Summary KPI Cards */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
        <div className="stat-card border-brand-500/20">
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs text-slate-400 font-medium">Total Imports</span>
            <Boxes size={16} className="text-brand-400" />
          </div>
          <div className="text-2xl font-bold text-slate-100 font-mono">
            {summary?.total_imports ?? 0}
          </div>
          <div className="text-[11px] text-slate-500 mt-1">
            {summary?.files_with_imports ?? 0} files importing
          </div>
        </div>

        <div className="stat-card border-emerald-500/20">
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs text-emerald-400 font-medium">Internal Imports</span>
            <FileCode size={16} className="text-emerald-400" />
          </div>
          <div className="text-2xl font-bold text-emerald-400 font-mono">
            {summary?.internal_imports ?? 0}
          </div>
          <div className="text-[11px] text-slate-500 mt-1">Grounded to project</div>
        </div>

        <div className="stat-card border-purple-500/20">
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs text-purple-400 font-medium">External Packages</span>
            <Package size={16} className="text-purple-400" />
          </div>
          <div className="text-2xl font-bold text-purple-400 font-mono">
            {summary?.external_imports ?? 0}
          </div>
          <div className="text-[11px] text-slate-500 mt-1">Third-party libraries</div>
        </div>

        <div className="stat-card border-sky-500/20">
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs text-sky-400 font-medium">Standard Library</span>
            <Library size={16} className="text-sky-400" />
          </div>
          <div className="text-2xl font-bold text-sky-400 font-mono">
            {summary?.stdlib_imports ?? 0}
          </div>
          <div className="text-[11px] text-slate-500 mt-1">Built-in modules</div>
        </div>

        <div className="stat-card border-amber-500/20">
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs text-amber-400 font-medium">Unresolved</span>
            <HelpCircle size={16} className="text-amber-400" />
          </div>
          <div className="text-2xl font-bold text-amber-400 font-mono">
            {summary?.unresolved_imports ?? 0}
          </div>
          <div className="text-[11px] text-slate-500 mt-1">Not in local repo</div>
        </div>

        <div className="stat-card border-surface-700">
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs text-slate-400 font-medium">Unique Modules</span>
            <Hash size={16} className="text-indigo-400" />
          </div>
          <div className="text-2xl font-bold text-slate-200 font-mono">
            {summary?.unique_modules ?? 0}
          </div>
          <div className="text-[11px] text-slate-500 mt-1">Distinct packages</div>
        </div>
      </div>

      {/* Top Modules & High Coupling Insights Bar */}
      {summary && summary.top_imported_modules && summary.top_imported_modules.length > 0 && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="card p-4 border-surface-700/60 bg-surface-900/40">
            <div className="flex items-center justify-between mb-3">
              <span className="text-xs font-semibold text-slate-300 uppercase tracking-wider flex items-center gap-1.5">
                <Boxes size={14} className="text-brand-400" /> Top Imported Modules
              </span>
              <span className="text-[11px] text-slate-500 font-mono">Reference Frequency</span>
            </div>
            <div className="flex flex-wrap gap-2">
              {summary.top_imported_modules.slice(0, 8).map((tm) => (
                <button
                  key={tm.module}
                  onClick={() => setSearchQuery(tm.module)}
                  className="px-2.5 py-1 rounded bg-surface-800/80 border border-surface-700 hover:border-brand-500/40 text-xs flex items-center gap-2 transition-colors"
                >
                  <span className="font-mono text-slate-200">{tm.module}</span>
                  <span className="px-1.5 py-0.2 rounded-full bg-brand-500/20 text-brand-300 text-[10px] font-mono">
                    {tm.count}
                  </span>
                </button>
              ))}
            </div>
          </div>

          <div className="card p-4 border-surface-700/60 bg-surface-900/40">
            <div className="flex items-center justify-between mb-3">
              <span className="text-xs font-semibold text-slate-300 uppercase tracking-wider flex items-center gap-1.5">
                <Network size={14} className="text-emerald-400" /> High-Coupling Source Files
              </span>
              <span className="text-[11px] text-slate-500 font-mono">Imports Count</span>
            </div>
            <div className="flex flex-wrap gap-2">
              {highCouplingFiles.map((hf) => (
                <button
                  key={hf.file}
                  onClick={() => setSelectedFile(hf.file)}
                  className="px-2.5 py-1 rounded bg-surface-800/80 border border-surface-700 hover:border-emerald-500/40 text-xs flex items-center gap-2 transition-colors"
                >
                  <span className="font-mono text-slate-300 truncate max-w-[140px]" title={hf.file}>
                    {hf.file.split('/').pop()}
                  </span>
                  <span className="px-1.5 py-0.2 rounded-full bg-emerald-500/20 text-emerald-300 text-[10px] font-mono">
                    {hf.count}
                  </span>
                </button>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Main Graph View if enabled */}
      {(viewMode === 'graph' || viewMode === 'both') && (
        <div className="card p-4 border-surface-700/70 space-y-3">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-surface-800 pb-3">
            <div className="flex items-center gap-2">
              <Network size={16} className="text-brand-400" />
              <h3 className="font-semibold text-slate-200 text-sm">Import Relationship Graph</h3>
              <span className="text-xs text-slate-500 font-mono">
                ({flowNodes.length} nodes, {flowEdges.length} edges)
              </span>
            </div>

            {/* Graph Legend */}
            <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-400">
              <div className="flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-full bg-blue-500" /> Source File
              </div>
              <div className="flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-full bg-emerald-500" /> Internal Module
              </div>
              <div className="flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-full bg-purple-500" /> External Package
              </div>
              <div className="flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-full bg-sky-500" /> Stdlib
              </div>
              <div className="flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-full bg-amber-500" /> Unresolved
              </div>
            </div>
          </div>

          <div className="relative w-full h-[380px] bg-surface-950 rounded-lg overflow-hidden border border-surface-800">
            {flowNodes.length === 0 ? (
              <div className="h-full flex flex-col items-center justify-center text-slate-500 text-xs">
                <Boxes size={28} className="mb-2 opacity-50" />
                No import relationships available for this project.
              </div>
            ) : (
              <ReactFlow
                nodes={flowNodes}
                edges={flowEdges}
                onNodeClick={(_, node) => {
                  setSelectedNode(selectedNode === node.id ? null : node.id)
                }}
                fitView
              >
                <Background color="#334155" gap={16} />
                <Controls />
                <MiniMap
                  nodeColor={(n) => n.style?.border?.toString() || '#64748b'}
                  maskColor="rgba(15, 23, 42, 0.7)"
                  style={{ background: '#0f172a' }}
                />
              </ReactFlow>
            )}

            {selectedNode && (
              <div className="absolute top-3 right-3 bg-surface-900/95 border border-brand-500/50 p-3 rounded-lg shadow-xl text-xs max-w-xs z-10 backdrop-blur-md">
                <div className="flex items-center justify-between mb-2">
                  <span className="font-semibold text-brand-300 font-mono truncate">{selectedNode}</span>
                  <button
                    onClick={() => setSelectedNode(null)}
                    className="text-slate-400 hover:text-slate-100 text-xs ml-2"
                  >
                    ✕
                  </button>
                </div>
                <p className="text-[11px] text-slate-400">
                  Filtering details table to entries connected to this node.
                </p>
                <button
                  onClick={() => setSelectedNode(null)}
                  className="mt-2 w-full py-1 bg-surface-800 hover:bg-surface-700 text-slate-200 rounded text-[11px]"
                >
                  Clear Node Filter
                </button>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Filter and Search Controls */}
      {(viewMode === 'table' || viewMode === 'both') && (
        <div className="space-y-4">
          <div className="card p-4 border-surface-700/60 space-y-3">
            {/* Category Pills & Filters */}
            <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
              {/* Category Pills */}
              <div className="flex flex-wrap items-center gap-1.5">
                {[
                  { id: 'ALL', label: 'All Categories', count: allImports.length },
                  { id: 'INTERNAL', label: 'Internal', count: summary?.internal_imports ?? 0 },
                  { id: 'EXTERNAL', label: 'External', count: summary?.external_imports ?? 0 },
                  { id: 'STANDARD_LIBRARY', label: 'Stdlib', count: summary?.stdlib_imports ?? 0 },
                  { id: 'UNRESOLVED', label: 'Unresolved', count: summary?.unresolved_imports ?? 0 },
                ].map((cat) => (
                  <button
                    key={cat.id}
                    onClick={() => setActiveCategory(cat.id)}
                    className={`px-3 py-1.5 rounded-md text-xs font-medium transition-all flex items-center gap-2 ${
                      activeCategory === cat.id
                        ? 'bg-brand-600 text-white shadow-md shadow-brand-600/20'
                        : 'bg-surface-800 text-slate-400 hover:text-slate-200 hover:bg-surface-700'
                    }`}
                  >
                    <span>{cat.label}</span>
                    <span className="px-1.5 py-0.2 rounded-full bg-black/20 text-[10px] font-mono">
                      {cat.count}
                    </span>
                  </button>
                ))}
              </div>

              {/* Reset All Filters */}
              {(activeCategory !== 'ALL' || selectedType !== 'ALL' || selectedFile !== 'ALL' || searchQuery || selectedNode) && (
                <button
                  onClick={() => {
                    setActiveCategory('ALL')
                    setSelectedType('ALL')
                    setSelectedFile('ALL')
                    setSearchQuery('')
                    setSelectedNode(null)
                  }}
                  className="text-xs text-brand-400 hover:text-brand-300 font-medium self-end lg:self-auto"
                >
                  Reset Filters
                </button>
              )}
            </div>

            {/* Dropdowns and Search Bar */}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-1">
              {/* Search Bar */}
              <div className="relative">
                <Search size={14} className="absolute left-3 top-2.5 text-slate-500" />
                <input
                  type="text"
                  placeholder="Search module, symbol, or file..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  className="w-full pl-9 pr-3 py-1.5 bg-surface-900 border border-surface-700 rounded-md text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:border-brand-500"
                />
              </div>

              {/* File Filter Dropdown */}
              <div className="relative">
                <select
                  value={selectedFile}
                  onChange={(e) => setSelectedFile(e.target.value)}
                  className="w-full px-3 py-1.5 bg-surface-900 border border-surface-700 rounded-md text-xs text-slate-200 focus:outline-none focus:border-brand-500 font-mono"
                >
                  <option value="ALL">All Source Files ({availableFiles.length})</option>
                  {availableFiles.map((f) => (
                    <option key={f} value={f}>
                      {f}
                    </option>
                  ))}
                </select>
              </div>

              {/* Import Type Dropdown */}
              <div className="relative">
                <select
                  value={selectedType}
                  onChange={(e) => setSelectedType(e.target.value)}
                  className="w-full px-3 py-1.5 bg-surface-900 border border-surface-700 rounded-md text-xs text-slate-200 focus:outline-none focus:border-brand-500 font-mono"
                >
                  <option value="ALL">All Import Types ({availableTypes.length})</option>
                  {availableTypes.map((t) => (
                    <option key={t} value={t}>
                      {t}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          </div>

          {/* Details Table */}
          <div className="card overflow-hidden border-surface-700/60">
            <div className="px-4 py-3 border-b border-surface-800 flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-300 uppercase tracking-wider flex items-center gap-1.5">
                <Table size={14} className="text-brand-400" /> Import Details ({filteredImports.length})
              </span>
              <span className="text-[11px] text-slate-500 font-mono">
                Showing {filteredImports.length} of {allImports.length} imports
              </span>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-surface-900/80 text-slate-400 border-b border-surface-800 font-medium">
                  <tr>
                    <th className="px-4 py-2.5">Source File</th>
                    <th className="px-4 py-2.5">Imported Module / Package</th>
                    <th className="px-4 py-2.5">Symbol</th>
                    <th className="px-4 py-2.5">Type</th>
                    <th className="px-4 py-2.5">Category</th>
                    <th className="px-4 py-2.5">Line</th>
                    <th className="px-4 py-2.5">Target / Resolution</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-surface-800/60 font-mono">
                  {filteredImports.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="px-4 py-8 text-center text-slate-500 font-sans">
                        No imports matching the current filter criteria.
                      </td>
                    </tr>
                  ) : (
                    filteredImports.map((imp) => {
                      const catStyle = CATEGORY_COLORS[imp.category] || CATEGORY_COLORS.UNRESOLVED

                      return (
                        <tr
                          key={imp.id}
                          className="hover:bg-surface-800/40 transition-colors group"
                        >
                          {/* Source File */}
                          <td className="px-4 py-2 text-slate-300 max-w-[200px] truncate" title={imp.source_file}>
                            <div className="flex items-center gap-1.5">
                              <span className="text-slate-400 group-hover:text-slate-200">
                                {imp.source_file}
                              </span>
                              <button
                                onClick={() => copyToClipboard(imp.source_file, `${imp.id}-src`)}
                                className="opacity-0 group-hover:opacity-100 text-slate-500 hover:text-slate-300"
                                title="Copy source path"
                              >
                                {copiedId === `${imp.id}-src` ? <Check size={12} className="text-emerald-400" /> : <Copy size={12} />}
                              </button>
                            </div>
                          </td>

                          {/* Imported Module */}
                          <td className="px-4 py-2 font-semibold text-slate-100">
                            <div className="flex items-center gap-1.5">
                              <span className="text-brand-300">{imp.module_name}</span>
                              {imp.alias && (
                                <span className="text-slate-400 text-[10px] font-normal">
                                  as <span className="text-amber-300">{imp.alias}</span>
                                </span>
                              )}
                            </div>
                          </td>

                          {/* Symbol */}
                          <td className="px-4 py-2">
                            {imp.symbol_name ? (
                              <span className="px-1.5 py-0.5 rounded bg-surface-800 text-slate-200 text-[11px] border border-surface-700">
                                {imp.symbol_name}
                              </span>
                            ) : (
                              <span className="text-slate-600 text-[11px]">—</span>
                            )}
                          </td>

                          {/* Type */}
                          <td className="px-4 py-2">
                            <span className="px-2 py-0.5 rounded text-[10px] font-semibold bg-surface-800/90 text-slate-300 border border-surface-700">
                              {imp.import_type}
                            </span>
                          </td>

                          {/* Category Badge */}
                          <td className="px-4 py-2">
                            <span
                              className={`px-2 py-0.5 rounded text-[10px] font-bold border ${catStyle.bg} ${catStyle.text} ${catStyle.border}`}
                            >
                              {imp.category}
                            </span>
                          </td>

                          {/* Line Number */}
                          <td className="px-4 py-2 text-slate-400 text-[11px]">
                            {imp.line_number ? `L${imp.line_number}` : '—'}
                          </td>

                          {/* Target / Resolution */}
                          <td className="px-4 py-2 text-slate-400 max-w-[220px] truncate" title={imp.target_file || ''}>
                            {imp.category === 'INTERNAL' && imp.target_file ? (
                              <div className="flex items-center gap-1 text-emerald-400 text-[11px]">
                                <CornerDownRight size={12} />
                                <span className="truncate">{imp.target_file}</span>
                              </div>
                            ) : imp.category === 'STANDARD_LIBRARY' ? (
                              <span className="text-sky-400/80 text-[11px]">Standard Library</span>
                            ) : imp.category === 'EXTERNAL' ? (
                              <span className="text-purple-400/80 text-[11px]">External Manifest</span>
                            ) : (
                              <span className="text-amber-500/80 text-[11px]">Unresolved Module</span>
                            )}
                          </td>
                        </tr>
                      )
                    })
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
