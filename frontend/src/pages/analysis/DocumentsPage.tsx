import React, { useState } from 'react'
import { useParams, Link } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  BookOpen,
  FileText,
  Download,
  RefreshCw,
  Eye,
  CheckCircle2,
  AlertCircle,
  Clock,
  Layers,
  ShieldAlert,
  FileCode,
  X,
  Sparkles,
  ExternalLink,
  ChevronRight,
  Info,
  Trash2,
  AlertTriangle,
} from 'lucide-react'
import {
  listDocumentTypes,
  listDocuments,
  generateDocument,
  generateMultipleDocuments,
  getDocumentPreview,
  regenerateDocument,
  exportDocumentBlob,
  deleteDocument,
  clearDocuments,
  getProject,
  type DocumentSummary,
  type DocumentTypeInfo,
} from '../../api/client'

export default function DocumentsPage() {
  const { projectId } = useParams<{ projectId: string }>()
  const queryClient = useQueryClient()

  // Generation options state
  const [selectedTypes, setSelectedTypes] = useState<string[]>(['SRS'])
  const [audience, setAudience] = useState<'technical' | 'management' | 'stakeholder' | 'developer' | 'executive'>('technical')
  const [detailLevel, setDetailLevel] = useState<'summary' | 'standard' | 'detailed' | 'comprehensive' | 'brief'>('standard')
  const [format, setFormat] = useState<'markdown' | 'json' | 'docx' | 'pdf'>('markdown')
  const [includeEvidence, setIncludeEvidence] = useState(true)

  // Preview modal state
  const [previewDocId, setPreviewDocId] = useState<string | null>(null)
  const [previewDocTitle, setPreviewDocTitle] = useState<string>('')

  // Deletion modals & notification state
  const [deleteTarget, setDeleteTarget] = useState<DocumentSummary | null>(null)
  const [showClearConfirm, setShowClearConfirm] = useState(false)
  const [notification, setNotification] = useState<{ type: 'success' | 'error'; message: string } | null>(null)

  // Query: Project Info
  const { data: projectData } = useQuery({
    queryKey: ['project', projectId],
    queryFn: () => getProject(projectId!),
    enabled: !!projectId,
  })

  // Query: Document Types metadata
  const { data: typesData } = useQuery({
    queryKey: ['docTypes', projectId],
    queryFn: () => listDocumentTypes(projectId!),
    enabled: !!projectId,
  })

  // Query: Generated Documents list
  const {
    data: docsData,
    isLoading: docsLoading,
    error: docsError,
    refetch: refetchDocs,
  } = useQuery({
    queryKey: ['generatedDocs', projectId],
    queryFn: () => listDocuments(projectId!),
    enabled: !!projectId,
    refetchInterval: 5000,
  })

  // Query: Document Preview content
  const { data: previewData, isLoading: previewLoading } = useQuery({
    queryKey: ['docPreview', projectId, previewDocId],
    queryFn: () => getDocumentPreview(projectId!, previewDocId!),
    enabled: !!projectId && !!previewDocId,
  })

  // Mutation: Generate Document (single or multiple)
  const generateMutation = useMutation({
    mutationFn: async () => {
      if (selectedTypes.length === 1) {
        return generateDocument(projectId!, {
          document_type: selectedTypes[0],
          config: {
            audience,
            detail_level: detailLevel,
            format,
            include_evidence: includeEvidence,
          },
        })
      } else {
        return generateMultipleDocuments(projectId!, {
          document_types: selectedTypes,
          config: {
            audience,
            detail_level: detailLevel,
            format,
            include_evidence: includeEvidence,
          },
        })
      }
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['generatedDocs', projectId] })
    },
  })

  // Mutation: Regenerate
  const regenerateMutation = useMutation({
    mutationFn: (docId: string) => regenerateDocument(projectId!, docId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['generatedDocs', projectId] })
    },
  })

  // Mutation: Delete Single Document
  const deleteMutation = useMutation({
    mutationFn: (docId: string) => deleteDocument(projectId!, docId),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ['generatedDocs', projectId] })
      setDeleteTarget(null)
      setNotification({
        type: 'success',
        message: data.message || 'Document version deleted successfully.',
      })
      setTimeout(() => setNotification(null), 5000)
    },
    onError: (err: any) => {
      const msg = err?.response?.data?.detail || err?.response?.data?.message || err?.message || 'Failed to delete document.'
      setNotification({
        type: 'error',
        message: typeof msg === 'string' ? msg : JSON.stringify(msg),
      })
      setTimeout(() => setNotification(null), 8000)
    },
  })

  // Mutation: Clear All Documents
  const clearMutation = useMutation({
    mutationFn: () => clearDocuments(projectId!),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ['generatedDocs', projectId] })
      setShowClearConfirm(false)
      setNotification({
        type: 'success',
        message: data.message || 'All generated documents cleared successfully.',
      })
      setTimeout(() => setNotification(null), 5000)
    },
    onError: (err: any) => {
      const msg = err?.response?.data?.detail || err?.response?.data?.message || err?.message || 'Failed to clear documents.'
      setNotification({
        type: 'error',
        message: typeof msg === 'string' ? msg : JSON.stringify(msg),
      })
      setTimeout(() => setNotification(null), 8000)
    },
  })

  // Export handler
  const handleExport = async (docId: string, docType: string, version: number, targetFormat: 'markdown' | 'json' | 'docx' | 'pdf') => {
    try {
      const blob = await exportDocumentBlob(projectId!, docId, targetFormat)
      const ext = targetFormat === 'markdown' ? 'md' : targetFormat
      const filename = `${docType.toLowerCase()}_v${version}.${ext}`
      const url = window.URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = filename
      document.body.appendChild(a)
      a.click()
      window.URL.revokeObjectURL(url)
      document.body.removeChild(a)
    } catch (err) {
      console.error('Export failed:', err)
    }
  }

  const toggleDocType = (typeId: string) => {
    if (selectedTypes.includes(typeId)) {
      if (selectedTypes.length > 1) {
        setSelectedTypes(selectedTypes.filter((t) => t !== typeId))
      }
    } else {
      setSelectedTypes([...selectedTypes, typeId])
    }
  }

  const getStatusBadge = (status: string) => {
    switch (status) {
      case 'COMPLETED':
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium bg-emerald-950 text-emerald-400 border border-emerald-800/60">
            <CheckCircle2 size={12} /> Completed
          </span>
        )
      case 'GENERATING':
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium bg-blue-950 text-blue-400 border border-blue-800/60">
            <RefreshCw size={12} className="animate-spin" /> Generating
          </span>
        )
      case 'FAILED':
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium bg-rose-950 text-rose-400 border border-rose-800/60">
            <AlertCircle size={12} /> Failed
          </span>
        )
      default:
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium bg-slate-800 text-slate-400 border border-slate-700">
            <Clock size={12} /> {status}
          </span>
        )
    }
  }

  const getGroundednessBadge = (gStatus?: string) => {
    if (!gStatus) return null
    switch (gStatus) {
      case 'FULLY_GROUNDED':
        return (
          <span className="inline-flex items-center px-1.5 py-0.5 rounded text-[11px] font-medium bg-cyan-950 text-cyan-300 border border-cyan-800/50">
            Grounded
          </span>
        )
      case 'PARTIAL':
        return (
          <span className="inline-flex items-center px-1.5 py-0.5 rounded text-[11px] font-medium bg-amber-950 text-amber-300 border border-amber-800/50">
            Partial
          </span>
        )
      default:
        return (
          <span className="inline-flex items-center px-1.5 py-0.5 rounded text-[11px] font-medium bg-slate-800 text-slate-400 border border-slate-700">
            Inferred
          </span>
        )
    }
  }

  return (
    <div className="p-6 max-w-7xl mx-auto space-y-6">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4 border-b border-surface-700/60 pb-5">
        <div>
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-lg bg-brand-500/10 border border-brand-500/20 text-brand-400">
              <BookOpen size={22} />
            </div>
            <div>
              <h1 className="text-xl font-bold text-slate-100 flex items-center gap-2">
                Requirements & Document Generation
                <span className="text-xs px-2 py-0.5 rounded-full bg-brand-500/10 text-brand-400 border border-brand-500/30">
                  Phase 7
                </span>
              </h1>
              <p className="text-xs text-slate-400 mt-0.5">
                Deterministic, evidence-grounded reverse engineering specifications (SRS, FRD, SRD, ADD, V-Model)
              </p>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => refetchDocs()}
            className="flex items-center gap-1.5 px-3 py-1.5 text-xs rounded-lg bg-surface-800 hover:bg-surface-700 text-slate-300 border border-surface-700 transition"
          >
            <RefreshCw size={13} />
            Refresh
          </button>
        </div>
      </div>

      {/* Disclaimers & Principles Banner */}
      <div className="p-3.5 rounded-lg bg-surface-800/80 border border-surface-700/80 flex items-start gap-3 text-xs text-slate-300">
        <Info size={16} className="text-cyan-400 shrink-0 mt-0.5" />
        <div className="space-y-1">
          <p className="font-semibold text-slate-200">
            Evidence-Grounded Extraction & Traceability Notice
          </p>
          <p className="text-slate-400 leading-relaxed">
            All requirements and structural diagrams are derived via static analysis of the Program Knowledge Graph, AST, and symbols.
            Requirements labelled <span className="text-amber-400 font-mono">SOURCE_INFERRED</span> represent reverse-engineered system behavior and require stakeholder confirmation.
            Unverified testing relationships are reported strictly as <span className="text-rose-400 font-mono">TEST_NOT_FOUND</span> or <span className="text-slate-400 font-mono">UNRESOLVED</span>.
          </p>
        </div>
      </div>

      {/* Error / Success Notifications */}
      {generateMutation.isError && (
        <div className="p-3.5 rounded-lg bg-rose-950/80 border border-rose-800 text-rose-300 text-xs flex items-start gap-2.5">
          <AlertCircle size={16} className="shrink-0 mt-0.5 text-rose-400" />
          <div className="space-y-0.5">
            <p className="font-semibold text-rose-200">Document Generation Failed</p>
            <p className="text-rose-300/90 leading-relaxed">
              {((generateMutation.error as any)?.response?.data?.detail) ||
                generateMutation.error?.message ||
                'An unexpected error occurred while communicating with the document generation service.'}
            </p>
          </div>
        </div>
      )}

      {docsError && (
        <div className="p-3.5 rounded-lg bg-amber-950/80 border border-amber-800 text-amber-300 text-xs flex items-start gap-2.5">
          <AlertCircle size={16} className="shrink-0 mt-0.5 text-amber-400" />
          <div className="space-y-0.5">
            <p className="font-semibold text-amber-200">Failed to Load Documents</p>
            <p className="text-amber-300/90 leading-relaxed">
              {((docsError as any)?.response?.data?.detail) ||
                (docsError as Error)?.message ||
                'Could not load previously generated documents.'}
            </p>
          </div>
        </div>
      )}

      {generateMutation.isSuccess && (
        <div className="p-3.5 rounded-lg bg-emerald-950/80 border border-emerald-800 text-emerald-300 text-xs flex items-center justify-between gap-2.5">
          <div className="flex items-center gap-2">
            <CheckCircle2 size={16} className="shrink-0 text-emerald-400" />
            <span>Document(s) successfully generated and added to the repository below.</span>
          </div>
          <button
            onClick={() => generateMutation.reset()}
            className="text-[11px] underline text-emerald-400 hover:text-emerald-300"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Generation Configuration Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left: Document Types Selection */}
        <div className="lg:col-span-2 space-y-4">
          <div className="p-4 rounded-xl bg-surface-800/60 border border-surface-700/60 space-y-3">
            <h2 className="text-sm font-semibold text-slate-200 flex items-center justify-between">
              <span>Select Document Types to Generate</span>
              <span className="text-xs font-normal text-slate-400">
                {selectedTypes.length} selected
              </span>
            </h2>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
              {(typesData?.document_types || [
                { type_id: 'SRS', label: 'Software Requirements Specification', description: 'Functional & non-functional requirements with traceability matrix.' },
                { type_id: 'FRD', label: 'Functional Requirements Document', description: 'Detailed inputs, processing, outputs, and acceptance criteria.' },
                { type_id: 'SRD', label: 'Software Requirements Document', description: 'Interface specifications, data schemas, and quality attributes.' },
                { type_id: 'ADD', label: 'Algorithm Design Document', description: 'Extracted algorithms, pseudocode, and Mermaid flowcharts.' },
                { type_id: 'VMODEL', label: 'V-Model Traceability Documentation', description: 'Lifecycle mapping with TEST_NOT_FOUND resolution policies.' },
              ]).map((dt) => {
                const isSelected = selectedTypes.includes(dt.type_id)
                return (
                  <div
                    key={dt.type_id}
                    onClick={() => toggleDocType(dt.type_id)}
                    className={`p-3 rounded-lg border cursor-pointer transition flex flex-col justify-between ${
                      isSelected
                        ? 'bg-brand-500/10 border-brand-500/50 shadow-sm shadow-brand-500/5'
                        : 'bg-surface-900/60 border-surface-700/40 hover:border-surface-600'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span
                          className={`w-4 h-4 rounded flex items-center justify-center text-[10px] border ${
                            isSelected
                              ? 'bg-brand-500 text-slate-950 border-brand-400 font-bold'
                              : 'border-surface-600 bg-surface-800'
                          }`}
                        >
                          {isSelected && '✓'}
                        </span>
                        <span className="text-xs font-semibold text-slate-200">
                          {dt.type_id}
                        </span>
                      </div>
                      <span className="text-[10px] px-1.5 py-0.2 rounded bg-surface-800 text-slate-400 border border-surface-700/60">
                        {dt.label.split(' ')[0]}
                      </span>
                    </div>
                    <p className="text-[11px] text-slate-400 mt-2 line-clamp-2">
                      {dt.description}
                    </p>
                  </div>
                )
              })}
            </div>
          </div>
        </div>

        {/* Right: Generation Options & Action */}
        <div className="space-y-4">
          <div className="p-4 rounded-xl bg-surface-800/60 border border-surface-700/60 space-y-4">
            <h2 className="text-sm font-semibold text-slate-200">Generation Options</h2>

            {/* Audience */}
            <div className="space-y-1.5">
              <label className="text-xs text-slate-400">Target Audience</label>
              <select
                value={audience}
                onChange={(e) => setAudience(e.target.value as any)}
                className="w-full text-xs px-2.5 py-1.5 rounded-lg bg-surface-900 border border-surface-700 text-slate-200 focus:outline-none focus:border-brand-500"
              >
                <option value="technical">Technical / Engineering</option>
                <option value="developer">Developer</option>
                <option value="management">Executive / Management</option>
                <option value="stakeholder">Stakeholder</option>
              </select>
            </div>

            {/* Detail Level */}
            <div className="space-y-1.5">
              <label className="text-xs text-slate-400">Detail Level</label>
              <select
                value={detailLevel}
                onChange={(e) => setDetailLevel(e.target.value as any)}
                className="w-full text-xs px-2.5 py-1.5 rounded-lg bg-surface-900 border border-surface-700 text-slate-200 focus:outline-none focus:border-brand-500"
              >
                <option value="standard">Standard</option>
                <option value="detailed">Detailed / Comprehensive</option>
                <option value="summary">Summary / Brief</option>
              </select>
            </div>

            {/* Primary / Default Export Format */}
            <div className="space-y-1.5">
              <div className="flex items-center justify-between">
                <label className="text-xs text-slate-400">Primary / Default Export Format</label>
                <span className="text-[10px] text-slate-500 font-normal">Flexible Mode</span>
              </div>
              <div className="grid grid-cols-4 gap-1.5">
                {(['markdown', 'json', 'docx', 'pdf'] as const).map((fmt) => (
                  <button
                    key={fmt}
                    type="button"
                    onClick={() => setFormat(fmt)}
                    className={`px-2 py-1.5 rounded text-xs uppercase font-mono font-medium border transition ${
                      format === fmt
                        ? 'bg-brand-500 text-slate-950 border-brand-400 font-bold'
                        : 'bg-surface-900 text-slate-400 border-surface-700 hover:border-surface-600'
                    }`}
                  >
                    {fmt === 'markdown' ? 'MD' : fmt}
                  </button>
                ))}
              </div>
              <p className="text-[10px] text-slate-500 mt-1">
                Sets preferred default download format. All 4 formats remain accessible on demand.
              </p>
            </div>

            {/* Evidence Checkbox */}
            <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer pt-1">
              <input
                type="checkbox"
                checked={includeEvidence}
                onChange={(e) => setIncludeEvidence(e.target.checked)}
                className="rounded bg-surface-900 border-surface-700 text-brand-500 focus:ring-0"
              />
              Include Source Evidence Citations
            </label>

            {/* Submit Button */}
            <button
              onClick={() => generateMutation.mutate()}
              disabled={generateMutation.isPending || selectedTypes.length === 0}
              className="w-full flex items-center justify-center gap-2 py-2 px-4 rounded-lg bg-brand-500 hover:bg-brand-400 text-slate-950 font-semibold text-xs shadow-md shadow-brand-500/20 disabled:opacity-50 disabled:cursor-not-allowed transition"
            >
              {generateMutation.isPending ? (
                <>
                  <RefreshCw size={14} className="animate-spin" />
                  Generating {selectedTypes.join(', ')}...
                </>
              ) : (
                <>
                  <Sparkles size={14} />
                  Generate {selectedTypes.length > 1 ? `${selectedTypes.length} Documents` : selectedTypes[0]}
                </>
              )}
            </button>
          </div>
        </div>
      </div>

      {/* Generated Documents History Table */}
      <div className="space-y-3">
        {notification && (
          <div
            className={`p-3 rounded-lg border text-xs flex items-center justify-between transition-all ${
              notification.type === 'success'
                ? 'bg-emerald-950/60 border-emerald-800/80 text-emerald-300'
                : 'bg-rose-950/60 border-rose-800/80 text-rose-300'
            }`}
          >
            <div className="flex items-center gap-2">
              {notification.type === 'success' ? (
                <CheckCircle2 size={15} className="text-emerald-400 shrink-0" />
              ) : (
                <AlertCircle size={15} className="text-rose-400 shrink-0" />
              )}
              <span>{notification.message}</span>
            </div>
            <button
              onClick={() => setNotification(null)}
              className="text-slate-400 hover:text-slate-200 p-0.5"
            >
              <X size={14} />
            </button>
          </div>
        )}

        <h2 className="text-sm font-semibold text-slate-200 flex items-center justify-between">
          <span>Generated Documents Repository</span>
          <div className="flex items-center gap-3">
            <span className="text-xs text-slate-400 font-normal">
              Total: {docsData?.total || 0}
            </span>
            {docsData?.documents && docsData.documents.length > 0 && (
              <button
                type="button"
                onClick={() => setShowClearConfirm(true)}
                disabled={clearMutation.isPending || deleteMutation.isPending}
                className="px-2.5 py-1 rounded bg-rose-500/10 hover:bg-rose-500/20 text-rose-300 hover:text-rose-200 border border-rose-500/30 text-xs font-medium inline-flex items-center gap-1.5 transition disabled:opacity-40 disabled:cursor-not-allowed shadow-sm"
                title="Clear all generated documents for this project"
              >
                <Trash2 size={12} className={clearMutation.isPending ? 'animate-spin' : ''} />
                Clear Documents
              </button>
            )}
          </div>
        </h2>

        <div className="rounded-xl border border-surface-700/60 bg-surface-800/40 overflow-hidden">
          {docsLoading ? (
            <div className="p-8 text-center text-xs text-slate-400 flex items-center justify-center gap-2">
              <RefreshCw size={14} className="animate-spin text-brand-400" />
              Loading generated documents...
            </div>
          ) : !docsData?.documents || docsData.documents.length === 0 ? (
            <div className="p-8 text-center text-xs text-slate-400 space-y-2">
              <FileCode size={28} className="mx-auto text-slate-500 opacity-60" />
              <p>No documents generated yet for this project.</p>
              <p className="text-[11px] text-slate-500">
                Select one or more document types above and click &quot;Generate&quot;.
              </p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-surface-800/80 text-slate-400 uppercase tracking-wider text-[10px] border-b border-surface-700/60">
                  <tr>
                    <th className="py-2.5 px-4">Document Type</th>
                    <th className="py-2.5 px-4">Version</th>
                    <th className="py-2.5 px-4">Status</th>
                    <th className="py-2.5 px-4">Requirements</th>
                    <th className="py-2.5 px-4">Groundedness</th>
                    <th className="py-2.5 px-4">Format</th>
                    <th className="py-2.5 px-4">Generated At</th>
                    <th className="py-2.5 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-surface-700/40 text-slate-300">
                  {docsData.documents.map((doc: DocumentSummary) => (
                    <tr key={doc.id} className="hover:bg-surface-800/50 transition">
                      <td className="py-3 px-4 font-medium text-slate-100 flex items-center gap-2">
                        <FileText size={14} className="text-brand-400" />
                        <div>
                          <span className="font-semibold">{doc.document_type}</span>
                          {doc.title && (
                            <span className="block text-[11px] text-slate-400 font-normal">
                              {doc.title}
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="py-3 px-4 font-mono text-[11px] text-slate-300">
                        v{doc.version}
                      </td>
                      <td className="py-3 px-4">{getStatusBadge(doc.status)}</td>
                      <td className="py-3 px-4 font-mono text-[11px]">
                        {doc.requirement_count}
                      </td>
                      <td className="py-3 px-4">
                        {getGroundednessBadge(doc.generation_status)}
                      </td>
                      <td className="py-3 px-4 uppercase font-mono text-[11px] text-slate-400">
                        {doc.format}
                      </td>
                      <td className="py-3 px-4 text-slate-400 text-[11px]">
                        {doc.created_at ? new Date(doc.created_at).toLocaleString() : '—'}
                      </td>
                      <td className="py-3 px-4 text-right space-x-1.5">
                        {/* Preview */}
                        <button
                          onClick={() => {
                            setPreviewDocId(doc.id)
                            setPreviewDocTitle(`${doc.document_type} v${doc.version}`)
                          }}
                          className="px-2 py-1 rounded bg-surface-700/60 hover:bg-surface-700 text-slate-200 text-xs inline-flex items-center gap-1 transition"
                          title="Preview Document"
                        >
                          <Eye size={12} />
                          Preview
                        </button>

                        {/* Regenerate */}
                        <button
                          onClick={() => regenerateMutation.mutate(doc.id)}
                          disabled={regenerateMutation.isPending}
                          className="px-2 py-1 rounded bg-surface-700/60 hover:bg-surface-700 text-slate-200 text-xs inline-flex items-center gap-1 transition disabled:opacity-50"
                          title="Regenerate Document"
                        >
                          <RefreshCw size={12} className={regenerateMutation.isPending ? 'animate-spin' : ''} />
                          Regen
                        </button>

                        {/* Export Menu */}
                        {(['markdown', 'json', 'docx', 'pdf'] as const).map((fmt) => {
                          const isPrimary = (doc.format || 'markdown').toLowerCase() === fmt || (fmt === 'markdown' && doc.format === 'md')
                          return (
                            <button
                              key={fmt}
                              onClick={() => handleExport(doc.id, doc.document_type, doc.version, fmt)}
                              className={`px-1.5 py-1 rounded text-[10px] uppercase font-mono transition border ${
                                isPrimary
                                  ? 'bg-brand-500/20 text-brand-300 border-brand-500/50 font-bold shadow-sm shadow-brand-500/10'
                                  : 'bg-surface-700/30 hover:bg-surface-700/80 text-slate-400 hover:text-slate-200 border-surface-700/40'
                              }`}
                              title={isPrimary ? `Download as ${fmt.toUpperCase()} (Primary Format)` : `Download as ${fmt.toUpperCase()}`}
                            >
                              {isPrimary ? `★ ${fmt === 'markdown' ? 'MD' : fmt}` : (fmt === 'markdown' ? 'MD' : fmt)}
                            </button>
                          )
                        })}

                        {/* Delete Single Version */}
                        <button
                          type="button"
                          onClick={() => setDeleteTarget(doc)}
                          disabled={deleteMutation.isPending || clearMutation.isPending}
                          className="px-1.5 py-1 rounded bg-rose-500/10 hover:bg-rose-500/25 text-rose-300 hover:text-rose-200 border border-rose-500/25 text-[11px] inline-flex items-center gap-1 transition disabled:opacity-40"
                          title={`Delete ${doc.document_type} v${doc.version}`}
                        >
                          <Trash2 size={12} />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* Preview Modal */}
      {previewDocId && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4">
          <div className="bg-surface-900 border border-surface-700 rounded-xl max-w-4xl w-full max-h-[85vh] flex flex-col shadow-2xl">
            {/* Modal Header */}
            <div className="p-4 border-b border-surface-700/60 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <FileText size={18} className="text-brand-400" />
                <h3 className="text-sm font-semibold text-slate-100">
                  {previewDocTitle} — Document Preview
                </h3>
              </div>
              <button
                onClick={() => setPreviewDocId(null)}
                className="p-1 rounded-lg text-slate-400 hover:text-slate-200 hover:bg-surface-800 transition"
              >
                <X size={16} />
              </button>
            </div>

            {/* Modal Content */}
            <div className="p-5 overflow-y-auto flex-1 font-mono text-xs text-slate-300 leading-relaxed select-text bg-surface-950/60">
              {previewLoading ? (
                <div className="p-12 text-center text-slate-400 flex items-center justify-center gap-2">
                  <RefreshCw size={16} className="animate-spin text-brand-400" />
                  Loading preview...
                </div>
              ) : previewData?.content ? (
                <div className="space-y-0.5 whitespace-pre-wrap">
                  {previewData.content.split('\n').map((line, idx) => {
                    const fileRegex = /`([a-zA-Z0-9_\-\./\\]+\.[a-zA-Z0-9]+)(?::(\d+)(?:-\d+)?)?`/g
                    const parts: React.ReactNode[] = []
                    let lastIdx = 0
                    let match: RegExpExecArray | null

                    while ((match = fileRegex.exec(line)) !== null) {
                      if (match.index > lastIdx) {
                        parts.push(line.substring(lastIdx, match.index))
                      }
                      const full = match[0]
                      const file = match[1]
                      const lineNum = match[2] ? parseInt(match[2], 10) : 1

                      if (projectId) {
                        parts.push(
                          <Link
                            key={`${idx}-${match.index}`}
                            to={`/analysis/${projectId}/code?file=${encodeURIComponent(file)}&line=${lineNum}`}
                            className="text-cyan-400 hover:text-cyan-300 underline font-mono text-[11px] inline-flex items-center gap-0.5 bg-surface-800/80 px-1 py-0.2 rounded border border-cyan-800/40 hover:border-cyan-600 transition"
                            title={`Open in Code Explorer: ${file} (line ${lineNum})`}
                          >
                            {full.replace(/`/g, '')}
                            <ExternalLink size={9} />
                          </Link>
                        )
                      } else {
                        parts.push(full)
                      }
                      lastIdx = match.index + full.length
                    }
                    if (lastIdx < line.length) {
                      parts.push(line.substring(lastIdx))
                    }
                    return (
                      <div key={idx} className="min-h-[1.2rem]">
                        {parts.length > 0 ? parts : line || ' '}
                      </div>
                    )
                  })}
                </div>
              ) : (
                <div className="p-8 text-center text-slate-400">
                  No preview content available.
                </div>
              )}
            </div>

            {/* Modal Footer */}
            <div className="p-3 border-t border-surface-700/60 flex items-center justify-between bg-surface-900">
              <span className="text-[11px] text-slate-400">
                Markdown / Text Content Representation
              </span>
              <button
                onClick={() => setPreviewDocId(null)}
                className="px-3 py-1.5 rounded-lg bg-surface-800 hover:bg-surface-700 text-slate-300 text-xs transition"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Individual Document Delete Modal */}
      {deleteTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4 animate-in fade-in duration-200">
          <div className="bg-surface-900 border border-rose-500/40 rounded-xl max-w-lg w-full p-6 shadow-2xl space-y-4">
            <div className="flex items-center gap-3 text-rose-400">
              <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/20">
                <Trash2 size={22} />
              </div>
              <div>
                <h3 className="text-base font-semibold text-slate-100">
                  Delete Document Version
                </h3>
                <p className="text-xs text-rose-300/80">Permanent Deletion Confirmation</p>
              </div>
            </div>

            <div className="space-y-2 text-xs text-slate-300 bg-surface-800/70 p-3.5 rounded-lg border border-surface-700/60">
              <p>
                <strong className="text-slate-100">Project:</strong>{' '}
                <span className="text-brand-300">{projectData?.name || projectId}</span>
              </p>
              <p>
                <strong className="text-slate-100">Document Type:</strong>{' '}
                <span className="font-semibold text-slate-200">{deleteTarget.document_type}</span>
              </p>
              <p>
                <strong className="text-slate-100">Version:</strong>{' '}
                <span className="font-mono text-amber-300">v{deleteTarget.version}</span>
              </p>
              {deleteTarget.title && (
                <p>
                  <strong className="text-slate-100">Title:</strong> {deleteTarget.title}
                </p>
              )}
            </div>

            <p className="text-xs text-slate-400 leading-relaxed">
              This specific document version (<strong className="text-slate-200">{deleteTarget.document_type} v{deleteTarget.version}</strong>) and its stored export files will be permanently deleted from the database. Other versions and project analysis remain intact.
            </p>

            {deleteMutation.isError && (
              <div className="p-3 bg-rose-500/15 border border-rose-500/40 rounded-lg text-xs text-rose-300 flex items-start gap-2">
                <AlertTriangle size={16} className="text-rose-400 shrink-0 mt-0.5" />
                <div>
                  <p className="font-semibold text-rose-200">Deletion Failed</p>
                  <p className="mt-0.5">
                    {String((deleteMutation.error as any)?.response?.data?.detail || (deleteMutation.error as any)?.message || 'Server error deleting document version.')}
                  </p>
                </div>
              </div>
            )}

            <div className="flex items-center justify-end gap-2.5 pt-2 border-t border-surface-700/60">
              <button
                type="button"
                onClick={() => setDeleteTarget(null)}
                disabled={deleteMutation.isPending}
                className="px-3 py-1.5 rounded-lg bg-surface-700/60 hover:bg-surface-700 text-slate-300 text-xs font-medium transition"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => deleteMutation.mutate(deleteTarget.id)}
                disabled={deleteMutation.isPending}
                className="px-3.5 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-white text-xs font-medium inline-flex items-center gap-1.5 shadow-lg shadow-rose-950/40 transition disabled:opacity-50"
              >
                {deleteMutation.isPending ? (
                  <>
                    <RefreshCw size={12} className="animate-spin" /> Deleting...
                  </>
                ) : (
                  <>
                    <Trash2 size={12} /> Confirm Delete Version
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Clear All Generated Documents Modal */}
      {showClearConfirm && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4 animate-in fade-in duration-200">
          <div className="bg-surface-900 border border-rose-500/50 rounded-xl max-w-lg w-full p-6 shadow-2xl space-y-4">
            <div className="flex items-center gap-3 text-rose-400">
              <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/20">
                <AlertTriangle size={22} />
              </div>
              <div>
                <h3 className="text-base font-semibold text-slate-100">
                  Clear All Generated Documents
                </h3>
                <p className="text-xs text-rose-300/80">Bulk Repository Deletion</p>
              </div>
            </div>

            <div className="space-y-2 text-xs text-slate-300 bg-surface-800/70 p-3.5 rounded-lg border border-surface-700/60">
              <p>
                <strong className="text-slate-100">Project:</strong>{' '}
                <span className="text-brand-300">{projectData?.name || projectId}</span>
              </p>
              <p>
                <strong className="text-slate-100">Total Documents to Delete:</strong>{' '}
                <span className="font-mono font-bold text-rose-300">
                  {docsData?.total || docsData?.documents?.length || 0} document record(s)
                </span>
              </p>
            </div>

            <div className="p-3 bg-amber-500/10 border border-amber-500/30 rounded-lg text-[11px] text-amber-200 leading-relaxed space-y-1">
              <p className="font-semibold text-amber-100 flex items-center gap-1.5">
                <ShieldAlert size={14} className="text-amber-400" /> Safe Scope Guarantee:
              </p>
              <p>
                Uploaded source code, AST symbols, Program Knowledge Graph (PKG), SysML diagrams, and extracted requirements will <strong>remain completely untouched</strong>.
              </p>
            </div>

            <p className="text-xs text-slate-400 leading-relaxed">
              Are you sure you want to proceed? All generated document versions (SRS, FRD, SRD, ADD, V-Model) and export artifacts for this project will be deleted.
            </p>

            {clearMutation.isError && (
              <div className="p-3 bg-rose-500/15 border border-rose-500/40 rounded-lg text-xs text-rose-300 flex items-start gap-2">
                <AlertTriangle size={16} className="text-rose-400 shrink-0 mt-0.5" />
                <div>
                  <p className="font-semibold text-rose-200">Clear Documents Failed</p>
                  <p className="mt-0.5">
                    {String((clearMutation.error as any)?.response?.data?.detail || (clearMutation.error as any)?.message || 'Server error clearing documents.')}
                  </p>
                </div>
              </div>
            )}

            <div className="flex items-center justify-end gap-2.5 pt-2 border-t border-surface-700/60">
              <button
                type="button"
                onClick={() => setShowClearConfirm(false)}
                disabled={clearMutation.isPending}
                className="px-3 py-1.5 rounded-lg bg-surface-700/60 hover:bg-surface-700 text-slate-300 text-xs font-medium transition"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => clearMutation.mutate()}
                disabled={clearMutation.isPending}
                className="px-3.5 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-white text-xs font-medium inline-flex items-center gap-1.5 shadow-lg shadow-rose-950/40 transition disabled:opacity-50"
              >
                {clearMutation.isPending ? (
                  <>
                    <RefreshCw size={12} className="animate-spin" /> Clearing Documents...
                  </>
                ) : (
                  <>
                    <Trash2 size={12} /> Confirm Clear All Documents
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
