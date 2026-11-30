import React, { useState, useMemo } from 'react'
import { useOutletContext, Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import {
  ShieldAlert,
  ShieldCheck,
  AlertTriangle,
  Info,
  ChevronDown,
  ChevronRight,
  ExternalLink,
  Loader2,
  Filter,
} from 'lucide-react'
import { getSecurityAnalysis } from '../../api/client'
import type { Project } from '../../store/appStore'

const SEV_COLORS: Record<string, { bg: string; text: string; border: string }> = {
  CRITICAL: { bg: 'bg-rose-950/40', text: 'text-rose-400', border: 'border-rose-800/60' },
  HIGH: { bg: 'bg-orange-950/40', text: 'text-orange-400', border: 'border-orange-800/60' },
  MEDIUM: { bg: 'bg-amber-950/40', text: 'text-amber-400', border: 'border-amber-800/60' },
  LOW: { bg: 'bg-blue-950/40', text: 'text-blue-400', border: 'border-blue-800/60' },
  INFO: { bg: 'bg-slate-900', text: 'text-slate-400', border: 'border-slate-800' },
}

export default function SecurityPage() {
  const project = useOutletContext<Project>()
  const [selectedSev, setSelectedSev] = useState<string>('ALL')
  const [expandedIdx, setExpandedIdx] = useState<Record<number, boolean>>({})

  const { data, isLoading, error } = useQuery({
    queryKey: ['security', project.id],
    queryFn: () => getSecurityAnalysis(project.id),
    enabled: !!project.id,
  })

  const findings = data?.findings || []
  const summary = data?.severity_summary || { CRITICAL: 0, HIGH: 0, MEDIUM: 0, LOW: 0, INFO: 0 }

  const filtered = useMemo(() => {
    if (selectedSev === 'ALL') return findings
    return findings.filter((f: any) => f.severity === selectedSev)
  }, [findings, selectedSev])

  const toggleExpand = (idx: number) => {
    setExpandedIdx(prev => ({ ...prev, [idx]: !prev[idx] }))
  }

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-100 flex items-center gap-2">
            <ShieldAlert size={24} className="text-rose-400" />
            Security & Vulnerability Analysis
          </h1>
          <p className="text-xs text-slate-400 mt-1">
            Static evidence-based vulnerability and risk checks across multi-language source repositories.
          </p>
        </div>
      </div>

      {/* Summary Cards */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
        <div className="card p-4 border border-surface-700/60 bg-surface-900/60">
          <span className="text-xs text-slate-400 font-medium">Total Findings</span>
          <p className="text-2xl font-bold text-slate-100 mt-1">{data?.total_findings ?? 0}</p>
        </div>
        <div className="card p-4 border border-rose-800/40 bg-rose-950/20">
          <span className="text-xs text-rose-400 font-medium">Critical</span>
          <p className="text-2xl font-bold text-rose-300 mt-1">{summary.CRITICAL || 0}</p>
        </div>
        <div className="card p-4 border border-orange-800/40 bg-orange-950/20">
          <span className="text-xs text-orange-400 font-medium">High</span>
          <p className="text-2xl font-bold text-orange-300 mt-1">{summary.HIGH || 0}</p>
        </div>
        <div className="card p-4 border border-amber-800/40 bg-amber-950/20">
          <span className="text-xs text-amber-400 font-medium">Medium</span>
          <p className="text-2xl font-bold text-amber-300 mt-1">{summary.MEDIUM || 0}</p>
        </div>
        <div className="card p-4 border border-blue-800/40 bg-blue-950/20">
          <span className="text-xs text-blue-400 font-medium">Low / Info</span>
          <p className="text-2xl font-bold text-blue-300 mt-1">{(summary.LOW || 0) + (summary.INFO || 0)}</p>
        </div>
      </div>

      {/* Severity Filter */}
      <div className="flex items-center gap-2 pt-2">
        <Filter size={14} className="text-slate-400" />
        <span className="text-xs text-slate-400 mr-2">Filter Severity:</span>
        {['ALL', 'CRITICAL', 'HIGH', 'MEDIUM', 'LOW'].map(sev => (
          <button
            key={sev}
            onClick={() => setSelectedSev(sev)}
            className={`px-3 py-1 rounded text-xs font-medium transition ${
              selectedSev === sev
                ? 'bg-brand-500 text-white'
                : 'bg-surface-800 text-slate-400 hover:bg-surface-700'
            }`}
          >
            {sev}
          </button>
        ))}
      </div>

      {/* Content Body */}
      {isLoading ? (
        <div className="card p-12 flex flex-col items-center justify-center text-slate-400 gap-3">
          <Loader2 size={24} className="animate-spin text-brand-400" />
          <span className="text-sm">Running security analysis on repository files...</span>
        </div>
      ) : error ? (
        <div className="card p-6 border border-rose-800/60 bg-rose-950/20 text-rose-300 text-sm">
          Failed to load security analysis: {(error as Error).message}
        </div>
      ) : filtered.length === 0 ? (
        <div className="card p-12 flex flex-col items-center justify-center text-slate-400 gap-2 border border-surface-700/60">
          <ShieldCheck size={36} className="text-emerald-400 mb-1" />
          <span className="text-sm font-semibold text-slate-200">No Security Issues Found</span>
          <span className="text-xs text-slate-500">
            No matching vulnerability patterns detected in the analyzed files for the selected filter.
          </span>
        </div>
      ) : (
        <div className="card overflow-hidden border border-surface-700/60">
          <div className="divide-y divide-surface-700/50">
            {filtered.map((item: any, idx: number) => {
              const sevConf = SEV_COLORS[item.severity] || SEV_COLORS.INFO
              const isExpanded = !!expandedIdx[idx]

              return (
                <div key={idx} className="p-4 hover:bg-surface-800/40 transition">
                  <div className="flex items-start justify-between gap-4">
                    <div
                      className="flex items-start gap-3 flex-1 cursor-pointer"
                      onClick={() => toggleExpand(idx)}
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
                          <span className="text-sm font-semibold text-slate-200">
                            {item.rule_name}
                          </span>
                        </div>
                        <p className="text-xs text-slate-400">{item.description}</p>
                      </div>
                    </div>

                    {/* Code Link */}
                    <Link
                      to={`/analysis/${project.id}/code?file=${encodeURIComponent(item.file)}&line=${item.line}`}
                      className="flex items-center gap-1 text-xs text-brand-400 hover:text-brand-300 font-mono shrink-0 px-2 py-1 bg-surface-900 rounded border border-surface-700/60"
                      title="View in Code Explorer"
                    >
                      <span>{item.file}:{item.line}</span>
                      <ExternalLink size={12} />
                    </Link>
                  </div>

                  {/* Expanded Evidence & Guidance */}
                  {isExpanded && (
                    <div className="mt-3 ml-7 space-y-3 pt-3 border-t border-surface-700/40 text-xs">
                      <div>
                        <span className="text-slate-400 font-semibold block mb-1">Matched Evidence:</span>
                        <pre className="p-2.5 rounded bg-surface-950 font-mono text-slate-300 border border-surface-800 overflow-x-auto">
                          {item.evidence}
                        </pre>
                      </div>
                      <div className="p-2.5 rounded bg-surface-900/80 border border-surface-800 text-slate-300 space-y-1">
                        <span className="text-brand-400 font-semibold flex items-center gap-1">
                          <Info size={12} /> Remediation Guidance:
                        </span>
                        <p className="text-slate-400">{item.recommendation}</p>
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
  )
}
