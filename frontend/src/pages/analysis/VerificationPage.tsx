import React, { useState, useMemo } from 'react'
import { useOutletContext, Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import {
  ShieldCheck, ShieldAlert, ShieldX, Shield,
  FileCode, CheckCircle2, AlertCircle, HelpCircle, XCircle,
  RefreshCw, Info, ChevronDown, ChevronUp, ChevronRight,
  ExternalLink, Loader2, Filter, Layers, SlidersHorizontal
} from 'lucide-react'
import { getVerification, getEvidence, getVerificationReport } from '../../api/client'
import type { Project } from '../../store/appStore'

const STATUS_CONFIG = {
  VERIFIED:    { icon: CheckCircle2,  cls: 'badge-verified',    iconCls: 'text-emerald-400', label: 'Verified',     bg: 'bg-emerald-500/10 border-emerald-500/20' },
  INFERRED:    { icon: Info,          cls: 'badge-inferred',    iconCls: 'text-blue-400',    label: 'Inferred',     bg: 'bg-blue-500/10 border-blue-500/20' },
  UNCERTAIN:   { icon: HelpCircle,    cls: 'badge-uncertain',   iconCls: 'text-amber-400',   label: 'Uncertain',    bg: 'bg-amber-500/10 border-amber-500/20' },
  UNSUPPORTED: { icon: XCircle,       cls: 'badge-unsupported', iconCls: 'text-red-400',     label: 'Unsupported',  bg: 'bg-red-500/10 border-red-500/20' },
}

const SEV_STYLES: Record<string, { bg: string; text: string; border: string }> = {
  CRITICAL: { bg: 'bg-rose-950/40', text: 'text-rose-400', border: 'border-rose-800/60' },
  HIGH:     { bg: 'bg-orange-950/40', text: 'text-orange-400', border: 'border-orange-800/60' },
  MEDIUM:   { bg: 'bg-amber-950/40', text: 'text-amber-400', border: 'border-amber-800/60' },
  LOW:      { bg: 'bg-blue-950/40', text: 'text-blue-400', border: 'border-blue-800/60' },
  INFO:     { bg: 'bg-slate-900', text: 'text-slate-400', border: 'border-slate-800' },
}

function ClaimCard({ claim }: { claim: any }) {
  const [expanded, setExpanded] = useState(false)
  const cfg = STATUS_CONFIG[claim.verification_status as keyof typeof STATUS_CONFIG] || STATUS_CONFIG.UNCERTAIN
  const Icon = cfg.icon

  return (
    <div className={`card p-4 border ${cfg.bg} transition-all`}>
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-3 flex-1 min-w-0">
          <Icon size={16} className={`${cfg.iconCls} flex-shrink-0 mt-0.5`} />
          <div className="flex-1 min-w-0">
            <p className="text-sm text-slate-200 leading-relaxed">{claim.claim_text}</p>
            <div className="flex items-center gap-3 mt-2">
              <span className={cfg.cls}>{cfg.label}</span>
              {claim.claim_type && <span className="tag">{claim.claim_type}</span>}
              {claim.agent_source && <span className="text-xs text-slate-500">by {claim.agent_source}</span>}
            </div>
          </div>
        </div>
        <div className="flex items-center gap-3 flex-shrink-0">
          <div className="text-right">
            <div className="text-sm font-bold text-slate-100">
              {claim.confidence ? `${Math.round(claim.confidence * 100)}%` : '—'}
            </div>
            <div className="text-xs text-slate-500">confidence</div>
          </div>
          <button
            onClick={() => setExpanded(!expanded)}
            className="btn-ghost p-1 rounded-lg"
          >
            {expanded ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
          </button>
        </div>
      </div>

      {expanded && claim.evidence_ids?.length > 0 && (
        <div className="mt-3 pt-3 border-t border-surface-700/50">
          <p className="text-xs text-slate-500 mb-2">Evidence IDs:</p>
          <div className="flex flex-wrap gap-1">
            {claim.evidence_ids.map((id: string) => (
              <span key={id} className="tag text-xs font-mono">{id?.slice(0, 8)}…</span>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

export default function VerificationPage() {
  const project = useOutletContext<Project>()
  const [activeTab, setActiveTab] = useState<'audit' | 'claims'>('audit')
  const [claimFilter, setClaimFilter] = useState<string>('ALL')

  // Phase 3 Multi-Language Verification Filters
  const [profile, setProfile] = useState<string>('all')
  const [selectedLang, setSelectedLang] = useState<string>('ALL')
  const [selectedSev, setSelectedSev] = useState<string>('ALL')
  const [expandedFindings, setExpandedFindings] = useState<Record<number, boolean>>({})

  // Phase 3 Unified Verification Query
  const {
    data: auditData,
    isLoading: loadingAudit,
    error: auditError,
    refetch: refetchAudit,
  } = useQuery({
    queryKey: ['verification-report', project.id, profile, selectedLang],
    queryFn: () => getVerificationReport(project.id, {
      profile: profile === 'all' ? undefined : profile,
      language: selectedLang === 'ALL' ? undefined : selectedLang,
    }),
    enabled: !!project.id,
  })

  // Phase 1/2 Claim Verification Queries
  const { data: summary, isLoading: loadingSum, refetch: refetchSum } = useQuery({
    queryKey: ['verification', project.id],
    queryFn: () => getVerification(project.id),
    enabled: ['COMPLETED', 'PARTIAL'].includes(project.status),
  })

  const { data: evidenceData, isLoading: loadingEv } = useQuery({
    queryKey: ['evidence', project.id, claimFilter],
    queryFn: () => getEvidence(project.id),
    enabled: ['COMPLETED', 'PARTIAL'].includes(project.status),
  })

  const claims: any[] = evidenceData?.claims || []
  const filteredClaims = claimFilter === 'ALL' ? claims : claims.filter((c: any) => c.verification_status === claimFilter)

  const allFindings = auditData?.findings || []
  const filteredFindings = useMemo(() => {
    if (selectedSev === 'ALL') return allFindings
    return allFindings.filter((f: any) => f.severity === selectedSev)
  }, [allFindings, selectedSev])

  const sevSummary = auditData?.severity_summary || { CRITICAL: 0, HIGH: 0, MEDIUM: 0, LOW: 0, INFO: 0 }

  const toggleFinding = (idx: number) => {
    setExpandedFindings(prev => ({ ...prev, [idx]: !prev[idx] }))
  }

  const claimStats = [
    { key: 'VERIFIED',    label: 'Verified',    count: summary?.verified || 0,    icon: CheckCircle2, color: 'text-emerald-400', bg: 'bg-emerald-500/10' },
    { key: 'INFERRED',    label: 'Inferred',    count: summary?.inferred || 0,    icon: Info,         color: 'text-blue-400',    bg: 'bg-blue-500/10' },
    { key: 'UNCERTAIN',   label: 'Uncertain',   count: summary?.uncertain || 0,   icon: HelpCircle,   color: 'text-amber-400',   bg: 'bg-amber-500/10' },
    { key: 'UNSUPPORTED', label: 'Unsupported', count: summary?.unsupported || 0, icon: XCircle,      color: 'text-red-400',     bg: 'bg-red-500/10' },
  ]

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-100 flex items-center gap-2">
            <ShieldCheck size={24} className="text-brand-400" />
            Verification & Audit Hub
          </h1>
          <p className="text-slate-400 text-xs mt-1">
            Multi-language code safety verification, maintainability auditing, and evidence-grounded AI claim verification.
          </p>
        </div>
        <button
          onClick={() => { refetchAudit(); refetchSum(); }}
          className="btn-secondary"
          disabled={loadingAudit || loadingSum}
        >
          <RefreshCw size={14} className={loadingAudit ? 'animate-spin' : ''} />
          Refresh
        </button>
      </div>

      {/* Tab Switcher */}
      <div className="flex items-center gap-2 border-b border-surface-700/60 pb-3">
        <button
          onClick={() => setActiveTab('audit')}
          className={`flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-semibold transition ${
            activeTab === 'audit'
              ? 'bg-brand-500 text-white shadow-sm'
              : 'bg-surface-800 text-slate-400 hover:bg-surface-700'
          }`}
        >
          <SlidersHorizontal size={14} />
          Multi-Language Code Audit (Phase 3)
        </button>
        <button
          onClick={() => setActiveTab('claims')}
          className={`flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-semibold transition ${
            activeTab === 'claims'
              ? 'bg-brand-500 text-white shadow-sm'
              : 'bg-surface-800 text-slate-400 hover:bg-surface-700'
          }`}
        >
          <Shield size={14} />
          AI Claim Grounding
        </button>
      </div>

      {/* ─── TAB 1: Multi-Language Code Audit ─── */}
      {activeTab === 'audit' && (
        <div className="space-y-5">
          {/* Disclaimer */}
          <div className="card p-3 border border-amber-800/40 bg-amber-950/20 text-xs text-amber-300 flex items-center gap-2.5">
            <AlertCircle size={16} className="text-amber-400 shrink-0" />
            <span>
              <strong>Verification Standard Notice:</strong> Checks are generated by static pattern heuristics and AST extractions. C/C++ checks are MISRA-inspired heuristics; this is not a certified MISRA compliance tool.
            </span>
          </div>

          {/* Metric Summary Cards */}
          <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
            <div className="card p-4 border border-surface-700/60 bg-surface-900/60">
              <span className="text-xs text-slate-400 font-medium">Total Findings</span>
              <p className="text-2xl font-bold text-slate-100 mt-1">{auditData?.total_findings ?? 0}</p>
            </div>
            <div className="card p-4 border border-rose-800/40 bg-rose-950/20">
              <span className="text-xs text-rose-400 font-medium">Critical</span>
              <p className="text-2xl font-bold text-rose-300 mt-1">{sevSummary.CRITICAL || 0}</p>
            </div>
            <div className="card p-4 border border-orange-800/40 bg-orange-950/20">
              <span className="text-xs text-orange-400 font-medium">High</span>
              <p className="text-2xl font-bold text-orange-300 mt-1">{sevSummary.HIGH || 0}</p>
            </div>
            <div className="card p-4 border border-amber-800/40 bg-amber-950/20">
              <span className="text-xs text-amber-400 font-medium">Medium</span>
              <p className="text-2xl font-bold text-amber-300 mt-1">{sevSummary.MEDIUM || 0}</p>
            </div>
            <div className="card p-4 border border-blue-800/40 bg-blue-950/20">
              <span className="text-xs text-blue-400 font-medium">Low / Info</span>
              <p className="text-2xl font-bold text-blue-300 mt-1">{(sevSummary.LOW || 0) + (sevSummary.INFO || 0)}</p>
            </div>
          </div>

          {/* Controls: Profile, Language, Severity */}
          <div className="card p-4 border border-surface-700/60 bg-surface-900/40 space-y-3">
            {/* Profile Selection */}
            <div className="flex items-center gap-2 flex-wrap">
              <span className="text-xs text-slate-400 font-medium mr-2">Audit Profile:</span>
              {[
                { id: 'all', label: 'All Profiles' },
                { id: 'security_focused', label: 'Security Focused' },
                { id: 'general_quality', label: 'General Quality' },
                { id: 'misra_inspired', label: 'MISRA-Inspired Heuristics' },
              ].map(p => (
                <button
                  key={p.id}
                  onClick={() => setProfile(p.id)}
                  className={`px-3 py-1 rounded text-xs font-medium transition ${
                    profile === p.id
                      ? 'bg-brand-500 text-white'
                      : 'bg-surface-800 text-slate-400 hover:bg-surface-700'
                  }`}
                >
                  {p.label}
                </button>
              ))}
            </div>

            {/* Language Selection */}
            <div className="flex items-center gap-2 flex-wrap pt-1 border-t border-surface-700/40">
              <span className="text-xs text-slate-400 font-medium mr-2">Language:</span>
              {['ALL', 'Python', 'C', 'C++', 'Java', 'JavaScript', 'TypeScript', 'Ada', 'VHDL'].map(lang => (
                <button
                  key={lang}
                  onClick={() => setSelectedLang(lang)}
                  className={`px-2.5 py-0.5 rounded text-xs font-medium transition ${
                    selectedLang === lang
                      ? 'bg-sky-500 text-white'
                      : 'bg-surface-800 text-slate-400 hover:bg-surface-700'
                  }`}
                >
                  {lang}
                </button>
              ))}
            </div>

            {/* Severity Selection */}
            <div className="flex items-center gap-2 flex-wrap pt-1 border-t border-surface-700/40">
              <span className="text-xs text-slate-400 font-medium mr-2">Severity:</span>
              {['ALL', 'CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'INFO'].map(sev => (
                <button
                  key={sev}
                  onClick={() => setSelectedSev(sev)}
                  className={`px-2.5 py-0.5 rounded text-xs font-medium transition ${
                    selectedSev === sev
                      ? 'bg-indigo-500 text-white'
                      : 'bg-surface-800 text-slate-400 hover:bg-surface-700'
                  }`}
                >
                  {sev}
                </button>
              ))}
            </div>
          </div>

          {/* Findings List */}
          {loadingAudit ? (
            <div className="card p-12 flex flex-col items-center justify-center text-slate-400 gap-3">
              <Loader2 size={24} className="animate-spin text-brand-400" />
              <span className="text-sm">Running multi-language code verification...</span>
            </div>
          ) : auditError ? (
            <div className="card p-6 border border-rose-800/60 bg-rose-950/20 text-rose-300 text-sm">
              Failed to load verification report: {(auditError as Error).message}
            </div>
          ) : filteredFindings.length === 0 ? (
            <div className="card p-12 flex flex-col items-center justify-center text-slate-400 gap-2 border border-surface-700/60">
              <CheckCircle2 size={36} className="text-emerald-400 mb-1" />
              <span className="text-sm font-semibold text-slate-200">No Findings Detected</span>
              <span className="text-xs text-slate-500">
                No rule violations found matching the selected profile, language, and severity filter.
              </span>
            </div>
          ) : (
            <div className="card overflow-hidden border border-surface-700/60">
              <div className="divide-y divide-surface-700/50">
                {filteredFindings.map((item: any, idx: number) => {
                  const sevConf = SEV_STYLES[item.severity] || SEV_STYLES.INFO
                  const isExpanded = !!expandedFindings[idx]

                  return (
                    <div key={idx} className="p-4 hover:bg-surface-800/40 transition">
                      <div className="flex items-start justify-between gap-4">
                        <div
                          className="flex items-start gap-3 flex-1 cursor-pointer"
                          onClick={() => toggleFinding(idx)}
                        >
                          <button className="text-slate-500 mt-0.5">
                            {isExpanded ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
                          </button>
                          <div className="space-y-1">
                            <div className="flex items-center gap-2 flex-wrap">
                              <span
                                className={`px-2 py-0.5 rounded text-[11px] font-semibold border ${sevConf.bg} ${sevConf.text} ${sevConf.border}`}
                              >
                                {item.severity}
                              </span>
                              <span className="text-xs font-mono text-slate-400 bg-surface-900 px-1.5 py-0.5 rounded border border-surface-700">
                                {item.rule_id}
                              </span>
                              {item.is_misra_inspired && (
                                <span className="text-[10px] font-semibold text-amber-400 bg-amber-950/40 px-1.5 py-0.5 rounded border border-amber-800/60">
                                  MISRA-INSPIRED
                                </span>
                              )}
                              <span className="text-xs text-slate-500 bg-surface-900 px-1.5 py-0.5 rounded border border-surface-800">
                                {item.category}
                              </span>
                              <span className="text-sm font-semibold text-slate-200">
                                {item.rule_name}
                              </span>
                            </div>
                            <p className="text-xs text-slate-400">{item.explanation}</p>
                          </div>
                        </div>

                        {/* Code Explorer Deep Link */}
                        <Link
                          to={`/analysis/${project.id}/code?file=${encodeURIComponent(item.file)}&line=${item.line_start}`}
                          className="flex items-center gap-1 text-xs text-brand-400 hover:text-brand-300 font-mono shrink-0 px-2.5 py-1 bg-surface-900 rounded border border-surface-700/60"
                          title="View in Code Explorer"
                        >
                          <span>{item.file}:{item.line_start}</span>
                          <ExternalLink size={12} />
                        </Link>
                      </div>

                      {/* Expandable Evidence & Remediation */}
                      {isExpanded && (
                        <div className="mt-3 ml-7 space-y-3 pt-3 border-t border-surface-700/40 text-xs">
                          <div>
                            <span className="text-slate-400 font-semibold block mb-1">Source Evidence:</span>
                            <pre className="p-2.5 rounded bg-surface-950 font-mono text-slate-300 border border-surface-800 overflow-x-auto">
                              {item.evidence}
                            </pre>
                          </div>
                          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                            <div className="p-2.5 rounded bg-surface-900/80 border border-surface-800 text-slate-300 space-y-1">
                              <span className="text-amber-400 font-semibold flex items-center gap-1">
                                <Info size={12} /> Why It Matters:
                              </span>
                              <p className="text-slate-400">{item.why_it_matters}</p>
                            </div>
                            <div className="p-2.5 rounded bg-surface-900/80 border border-surface-800 text-slate-300 space-y-1">
                              <span className="text-emerald-400 font-semibold flex items-center gap-1">
                                <CheckCircle2 size={12} /> Suggested Remediation:
                              </span>
                              <p className="text-slate-400">{item.recommendation}</p>
                            </div>
                          </div>
                        </div>
                      )}
                    </div>
                  )
                })}
              </div>
            </div>
          )}
        </div>
      )}

      {/* ─── TAB 2: AI Claim Grounding ─── */}
      {activeTab === 'claims' && (
        <div className="space-y-5">
          {/* Evidence Model Legend */}
          <div className="card p-4 border-brand-600/20">
            <h3 className="text-sm font-semibold text-slate-300 mb-3">Evidence Status Model</h3>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              {claimStats.map(({ key, label, icon: Icon, color, bg }) => (
                <div key={key} className={`flex items-center gap-2 px-3 py-2 rounded-lg ${bg}`}>
                  <Icon size={14} className={color} />
                  <div>
                    <div className={`text-xs font-semibold ${color}`}>{label}</div>
                    <div className="text-xs text-slate-500 leading-tight">
                      {key === 'VERIFIED' ? 'Direct source evidence' :
                       key === 'INFERRED' ? 'Multi-evidence derived' :
                       key === 'UNCERTAIN' ? 'Insufficient evidence' :
                       'No evidence found'}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Claim Filter Pills */}
          <div className="flex items-center gap-2">
            {['ALL', 'VERIFIED', 'INFERRED', 'UNCERTAIN', 'UNSUPPORTED'].map((status) => (
              <button
                key={status}
                onClick={() => setClaimFilter(status)}
                className={`btn-ghost text-xs ${claimFilter === status ? 'bg-surface-700 text-slate-100 font-semibold' : 'text-slate-400'}`}
              >
                {status}
              </button>
            ))}
          </div>

          {/* Claims List */}
          {loadingEv ? (
            <div className="flex items-center justify-center p-8 text-slate-500">
              <RefreshCw size={16} className="animate-spin mr-2" /> Loading claims...
            </div>
          ) : filteredClaims.length === 0 ? (
            <div className="card p-8 text-center text-slate-500">
              No claims found matching this status filter.
            </div>
          ) : (
            <div className="space-y-3">
              {filteredClaims.map((claim: any) => (
                <ClaimCard key={claim.id || claim.claim_text} claim={claim} />
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
