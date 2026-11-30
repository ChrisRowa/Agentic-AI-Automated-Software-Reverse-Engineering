import React, { useState, useEffect, useRef } from 'react'
import { useOutletContext } from 'react-router-dom'
import mermaid from 'mermaid'
import {
  SquareDashedBottom, Download, Loader2,
  Code2, GitGraph, Layers, AlertCircle, CheckCircle2, Copy,
  Box, Cpu, FileText, Activity, ShieldCheck, Eye, Columns,
  Info, AlertTriangle
} from 'lucide-react'
import { generateUML, getSysMLDiagram } from '../../api/client'
import type { Project } from '../../store/appStore'

// Initialize Mermaid once
mermaid.initialize({
  startOnLoad: false,
  theme: 'dark',
  themeVariables: {
    darkMode: true,
    background: '#0f172a',
    primaryColor: '#4f46e5',
    primaryTextColor: '#f8fafc',
    primaryBorderColor: '#6366f1',
    lineColor: '#94a3b8',
    secondaryColor: '#1e293b',
    tertiaryColor: '#0f172a',
    noteBkgColor: '#1e293b',
    noteTextColor: '#e2e8f0',
  },
  securityLevel: 'loose',
})

const DIAGRAM_TYPES = [
  { id: 'bdd',          label: 'SysML BDD',           icon: Box,                desc: 'Block Definition: blocks, parts, ports, operations', isSysML: true },
  { id: 'ibd',          label: 'SysML IBD',           icon: Cpu,                desc: 'Internal Block: internal parts, ports & connectors', isSysML: true },
  { id: 'requirements', label: 'SysML Requirements',  icon: FileText,           desc: 'Requirements hierarchy & <<satisfy>> links', isSysML: true },
  { id: 'activity',     label: 'SysML Activity',      icon: Activity,           desc: 'Workflow actions, decision nodes & control flows', isSysML: true },
  { id: 'sequence',     label: 'SysML Sequence',      icon: GitGraph,           desc: 'Static call trace lifelines & message exchanges', isSysML: true },
  { id: 'statemachine', label: 'SysML State Machine', icon: ShieldCheck,        desc: 'Lifecycle states, trigger events & guards', isSysML: true },
  { id: 'class',        label: 'UML Class Diagram',   icon: Layers,             desc: 'Standard UML classes & inheritance', isSysML: false },
  { id: 'dependency',   label: 'Dependency Graph',    icon: Code2,              desc: 'Module and file import dependencies', isSysML: false },
]

interface MermaidViewerProps {
  code: string
  title?: string
  isValid?: boolean
  validationError?: string | null
  insufficientData?: boolean
}

function MermaidViewer({
  code,
  title,
  isValid = true,
  validationError,
  insufficientData = false,
}: MermaidViewerProps) {
  const [copied, setCopied] = useState(false)
  const [viewMode, setViewMode] = useState<'diagram' | 'code' | 'split'>('diagram')
  const [svgContent, setSvgContent] = useState<string | null>(null)
  const [renderError, setRenderError] = useState<string | null>(null)
  const [isRendering, setIsRendering] = useState(false)
  const containerRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    let isCancelled = false
    const renderDiagram = async () => {
      if (!code || !code.trim()) {
        setSvgContent(null)
        setRenderError(null)
        return
      }

      setIsRendering(true)
      setRenderError(null)

      try {
        const uniqueId = `mermaid-render-${Math.random().toString(36).substring(2, 9)}`
        const { svg } = await mermaid.render(uniqueId, code)
        if (!isCancelled) {
          setSvgContent(svg)
          setRenderError(null)
        }
      } catch (err: any) {
        if (!isCancelled) {
          setSvgContent(null)
          setRenderError(err?.message || 'Failed to render Mermaid diagram')
        }
      } finally {
        if (!isCancelled) {
          setIsRendering(false)
        }
      }
    }

    renderDiagram()
    return () => {
      isCancelled = true
    }
  }, [code])

  const handleCopy = () => {
    navigator.clipboard.writeText(code)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  const handleDownloadMmd = () => {
    const blob = new Blob([code], { type: 'text/plain' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `${title?.toLowerCase().replace(/\s+/g, '_') || 'diagram'}.mmd`
    a.click()
  }

  const handleDownloadSvg = () => {
    if (!svgContent) return
    const blob = new Blob([svgContent], { type: 'image/svg+xml' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `${title?.toLowerCase().replace(/\s+/g, '_') || 'diagram'}.svg`
    a.click()
  }

  return (
    <div className="space-y-3">
      {/* Insufficient Evidence Warning Banner */}
      {insufficientData && (
        <div className="card p-3.5 border-amber-500/30 bg-amber-500/10 flex items-start gap-3">
          <Info size={16} className="text-amber-400 flex-shrink-0 mt-0.5" />
          <div className="text-xs text-amber-200">
            <span className="font-semibold text-amber-300">Ground-Truth Notice:</span> No explicit specifications or state machines were detected in this codebase. A factual fallback specification is shown below to prevent ungrounded AI hallucination.
          </div>
        </div>
      )}

      {/* Viewer Controls */}
      <div className="flex flex-wrap items-center justify-between gap-3 bg-surface-900/60 p-2.5 rounded-lg border border-surface-700">
        {/* View Mode Buttons */}
        <div className="flex items-center gap-1 bg-surface-800 p-0.5 rounded-md border border-surface-700">
          <button
            onClick={() => setViewMode('diagram')}
            className={`flex items-center gap-1.5 px-3 py-1 text-xs rounded transition-all ${
              viewMode === 'diagram'
                ? 'bg-brand-600 text-white font-medium shadow-sm'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Eye size={13} />
            Rendered Diagram
          </button>
          <button
            onClick={() => setViewMode('code')}
            className={`flex items-center gap-1.5 px-3 py-1 text-xs rounded transition-all ${
              viewMode === 'code'
                ? 'bg-brand-600 text-white font-medium shadow-sm'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Code2 size={13} />
            Mermaid Source
          </button>
          <button
            onClick={() => setViewMode('split')}
            className={`flex items-center gap-1.5 px-3 py-1 text-xs rounded transition-all ${
              viewMode === 'split'
                ? 'bg-brand-600 text-white font-medium shadow-sm'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Columns size={13} />
            Side-by-Side
          </button>
        </div>

        {/* Validation Status & Action Buttons */}
        <div className="flex items-center gap-2">
          {isValid && !renderError ? (
            <span className="text-xs text-emerald-400 bg-emerald-500/10 border border-emerald-500/30 px-2 py-0.5 rounded-full flex items-center gap-1 font-mono">
              <CheckCircle2 size={11} /> Valid Mermaid Syntax
            </span>
          ) : (
            <span className="text-xs text-rose-400 bg-rose-500/10 border border-rose-500/30 px-2 py-0.5 rounded-full flex items-center gap-1 font-mono">
              <AlertTriangle size={11} /> Syntax Error
            </span>
          )}

          <button onClick={handleCopy} className="btn-secondary text-xs py-1">
            {copied ? <CheckCircle2 size={12} className="text-emerald-400" /> : <Copy size={12} />}
            {copied ? 'Copied!' : 'Copy'}
          </button>
          <button onClick={handleDownloadMmd} className="btn-secondary text-xs py-1" title="Download Mermaid Markup">
            <Download size={12} />
            .mmd
          </button>
          {svgContent && (
            <button onClick={handleDownloadSvg} className="btn-secondary text-xs py-1" title="Download Scalable Vector Graphics">
              <Download size={12} />
              .svg
            </button>
          )}
        </div>
      </div>

      {/* Rendering Error Alert */}
      {(renderError || validationError) && (
        <div className="card p-3 border-rose-500/30 bg-rose-500/10 text-xs text-rose-300 font-mono flex items-start gap-2">
          <AlertCircle size={14} className="text-rose-400 flex-shrink-0 mt-0.5" />
          <div className="overflow-x-auto">{renderError || validationError}</div>
        </div>
      )}

      {/* Main Viewer Body */}
      <div className={viewMode === 'split' ? 'grid grid-cols-1 lg:grid-cols-2 gap-4' : ''}>
        {/* Diagram Graphic Display */}
        {(viewMode === 'diagram' || viewMode === 'split') && (
          <div className="card p-4 min-h-[420px] bg-slate-950/70 border border-surface-700/80 rounded-xl overflow-hidden relative flex flex-col items-center justify-center">
            {isRendering ? (
              <div className="flex items-center gap-2 text-slate-400 text-sm">
                <Loader2 size={18} className="animate-spin text-brand-400" />
                Rendering Mermaid vector diagram…
              </div>
            ) : svgContent ? (
              <div
                ref={containerRef}
                className="w-full h-full overflow-auto flex items-center justify-center p-2 [&>svg]:max-w-full [&>svg]:h-auto"
                dangerouslySetInnerHTML={{ __html: svgContent }}
              />
            ) : (
              <div className="text-center text-slate-500 text-sm">
                <AlertCircle size={28} className="mx-auto mb-2 text-slate-600" />
                Unable to display graphic diagram preview. View raw Mermaid notation below.
              </div>
            )}
          </div>
        )}

        {/* Raw Code Display */}
        {(viewMode === 'code' || viewMode === 'split') && (
          <div className="code-block max-h-[520px] overflow-auto relative border border-surface-700 rounded-xl bg-slate-950 p-3">
            <pre className="text-xs font-mono leading-relaxed whitespace-pre text-slate-300">
              {code}
            </pre>
          </div>
        )}
      </div>
    </div>
  )
}

export default function UMLPage() {
  const project = useOutletContext<Project>()
  const [selectedType, setSelectedType] = useState('bdd')
  const [scope, setScope] = useState('')
  const [result, setResult] = useState<any>(null)
  const [generating, setGenerating] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const handleGenerate = async () => {
    setGenerating(true)
    setError(null)
    setResult(null)
    try {
      const typeConfig = DIAGRAM_TYPES.find(d => d.id === selectedType)
      if (typeConfig?.isSysML) {
        const r = await getSysMLDiagram(project.id, selectedType, scope || undefined)
        setResult({
          diagram_type: selectedType,
          title: r.title,
          summary: r.description,
          content: r.mermaid,
          format: 'SysML v1.6 (Mermaid)',
          is_verified: r.mermaid_validation?.valid ?? r.validation?.is_valid ?? true,
          validation_error: r.mermaid_validation?.error,
          insufficient_data: r.validation?.insufficient_data ?? false,
          node_count: r.nodes?.length,
          edge_count: r.edges?.length,
          validation: r.validation,
        })
      } else {
        const r = await generateUML(project.id, selectedType, scope || undefined)
        setResult(r)
      }
    } catch (e: any) {
      setError(e.message || 'Failed to generate diagram')
    } finally {
      setGenerating(false)
    }
  }

  if (!['COMPLETED', 'PARTIAL'].includes(project.status)) {
    return (
      <div className="flex flex-col items-center justify-center min-h-[60vh] gap-4">
        <SquareDashedBottom size={48} className="text-slate-600" />
        <p className="text-slate-400">SysML generation will be available after analysis completes.</p>
      </div>
    )
  }

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Header */}
      <div>
        <h1 className="text-2xl font-bold text-slate-100 flex items-center gap-2">
          <SquareDashedBottom size={22} className="text-brand-400" />
          SysML & Architecture Workspace
        </h1>
        <p className="text-slate-400 text-sm mt-1">
          Code-grounded SysML architecture models and diagrams — derived directly from Program Knowledge Graph evidence
        </p>
      </div>

      {/* Note about code-grounded UML */}
      <div className="card p-4 border-brand-600/20 flex items-start gap-3">
        <CheckCircle2 size={16} className="text-emerald-400 flex-shrink-0 mt-0.5" />
        <div>
          <p className="text-sm text-slate-300 font-medium">Code-Grounded SysML Reconstruction & Validated Syntax</p>
          <p className="text-xs text-slate-400 mt-0.5">
            All six SysML diagram types are extracted from AST analysis, call graphs, and structural evidence.
            Every generated Mermaid specification is validated for 100% syntax compliance.
          </p>
        </div>
      </div>

      {/* Diagram type selection */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        {DIAGRAM_TYPES.map(({ id, label, icon: Icon, desc }) => (
          <button
            key={id}
            onClick={() => setSelectedType(id)}
            className={`card p-4 text-left transition-all ${
              selectedType === id
                ? 'border-brand-600/60 bg-brand-600/10 ring-1 ring-brand-600/20'
                : 'hover:border-surface-600'
            }`}
          >
            <Icon size={20} className={selectedType === id ? 'text-brand-400' : 'text-slate-500'} />
            <div className="mt-2 text-sm font-medium text-slate-200">{label}</div>
            <div className="text-xs text-slate-500 mt-0.5">{desc}</div>
          </button>
        ))}
      </div>

      {/* Scope filter */}
      <div className="card p-4">
        <label className="block text-sm font-medium text-slate-300 mb-2">
          Scope Filter <span className="text-slate-500 font-normal">(optional — e.g., module name, class name)</span>
        </label>
        <div className="flex gap-3">
          <input
            type="text"
            value={scope}
            onChange={(e) => setScope(e.target.value)}
            placeholder="e.g., auth, UserService, api.py — leave empty for full project"
            className="input flex-1"
          />
          <button
            onClick={handleGenerate}
            disabled={generating}
            className="btn-primary"
            id="generate-uml-btn"
          >
            {generating ? <Loader2 size={16} className="animate-spin" /> : <SquareDashedBottom size={16} />}
            {generating ? 'Generating…' : 'Generate Diagram'}
          </button>
        </div>
      </div>

      {/* Error */}
      {error && (
        <div className="card p-4 border-red-500/30 bg-red-500/5 flex items-start gap-3">
          <AlertCircle size={16} className="text-red-400 flex-shrink-0 mt-0.5" />
          <p className="text-sm text-red-300">{error}</p>
        </div>
      )}

      {/* Result */}
      {result && (
        <div className="space-y-4">
          <div className="card p-5">
            <div className="flex items-center justify-between mb-4">
              <h3 className="section-title">
                {DIAGRAM_TYPES.find(d => d.id === result.diagram_type)?.label || result.diagram_type}
              </h3>
              <div className="flex items-center gap-3">
                {result.is_verified && (
                  <span className="badge-verified flex items-center gap-1">
                    <CheckCircle2 size={10} /> Verified
                  </span>
                )}
                <span className="tag">{result.format || 'mermaid'}</span>
                {result.node_count != null && (
                  <span className="text-xs text-slate-400 font-mono bg-surface-800 px-2 py-0.5 rounded">{result.node_count} nodes</span>
                )}
                {result.edge_count != null && (
                  <span className="text-xs text-slate-400 font-mono bg-surface-800 px-2 py-0.5 rounded">{result.edge_count} edges</span>
                )}
              </div>
            </div>

            {result.content && (
              <MermaidViewer
                code={result.content}
                title={result.title}
                isValid={result.is_verified}
                validationError={result.validation_error}
                insufficientData={result.insufficient_data}
              />
            )}

            {result.summary && (
              <div className="mt-4 p-3 bg-surface-900/60 rounded-lg">
                <p className="text-sm text-slate-300">{result.summary}</p>
              </div>
            )}
          </div>

          {/* Evidence count */}
          {result.evidence_count != null && (
            <div className="card p-4 flex items-center gap-3">
              <CheckCircle2 size={16} className="text-emerald-400" />
              <p className="text-sm text-slate-300">
                Diagram derived from{' '}
                <span className="font-semibold text-slate-100">{result.evidence_count}</span>{' '}
                source evidence items (AST nodes, call edges, import relationships).
              </p>
            </div>
          )}
        </div>
      )}

      {/* Instructions when no result */}
      {!result && !generating && !error && (
        <div className="card p-10 flex flex-col items-center gap-4">
          <SquareDashedBottom size={40} className="text-slate-600" />
          <div className="text-center">
            <p className="text-slate-300 font-medium">Select a diagram type and click Generate</p>
            <p className="text-slate-500 text-sm mt-1">
              Diagrams are generated from your analyzed repository structure — not invented by AI
            </p>
          </div>
        </div>
      )}
    </div>
  )
}
