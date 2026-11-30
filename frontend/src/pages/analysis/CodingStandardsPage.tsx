import React, { useState, useMemo } from 'react'
import { useOutletContext, Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import {
  FileCheck2,
  AlertCircle,
  AlertTriangle,
  Info,
  ChevronDown,
  ChevronRight,
  ExternalLink,
  Loader2,
  ShieldAlert,
} from 'lucide-react'
import { getCodingStandards } from '../../api/client'
import type { Project } from '../../store/appStore'

const SEV_BADGES: Record<string, { bg: string; text: string; border: string }> = {
  ERROR: { bg: 'bg-rose-950/40', text: 'text-rose-400', border: 'border-rose-800/60' },
  WARNING: { bg: 'bg-amber-950/40', text: 'text-amber-400', border: 'border-amber-800/60' },
  INFO: { bg: 'bg-blue-950/40', text: 'text-blue-400', border: 'border-blue-800/60' },
}

export default function CodingStandardsPage() {
  const project = useOutletContext<Project>()
  const [selectedLang, setSelectedLang] = useState<string>('ALL')
  const [expandedIdx, setExpandedIdx] = useState<Record<number, boolean>>({})

  const { data, isLoading, error } = useQuery({
    queryKey: ['coding-standards', project.id, selectedLang],
    queryFn: () => getCodingStandards(project.id, selectedLang === 'ALL' ? undefined : selectedLang),
    enabled: !!project.id,
  })

  const violations = data?.violations || []
  const summary = data?.severity_summary || { ERROR: 0, WARNING: 0, INFO: 0 }

  const toggleExpand = (idx: number) => {
    setExpandedIdx(prev => ({ ...prev, [idx]: !prev[idx] }))
  }

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Header */}
      <div>
        <h1 className="text-2xl font-bold text-slate-100 flex items-center gap-2">
          <FileCheck2 size={24} className="text-sky-400" />
          Coding Standard & Maintainability Verification
        </h1>
        <p className="text-xs text-slate-400 mt-1">
          Automated multi-language code rule verification, maintainability checks, and MISRA-inspired static heuristics.
        </p>
      </div>

      {/* Standards Disclaimer Banner */}
      <div className="card p-3.5 border border-amber-800/50 bg-amber-950/20 flex items-center gap-3 text-xs text-amber-300">
        <AlertTriangle size={18} className="shrink-0 text-amber-400" />
        <div>
          <span className="font-semibold block">Standards Verification Notice:</span>
          <span>
            C/C++ checks are static heuristics inspired by MISRA guidelines. This is NOT certified MISRA compliance tool output and does not claim formal certification.
          </span>
        </div>
      </div>

      {/* Summary Cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <div className="card p-4 border border-surface-700/60 bg-surface-900/60">
          <span className="text-xs text-slate-400 font-medium">Total Violations</span>
          <p className="text-2xl font-bold text-slate-100 mt-1">{data?.total_violations ?? 0}</p>
        </div>
        <div className="card p-4 border border-rose-800/40 bg-rose-950/20">
          <span className="text-xs text-rose-400 font-medium">Errors</span>
          <p className="text-2xl font-bold text-rose-300 mt-1">{summary.ERROR || 0}</p>
        </div>
        <div className="card p-4 border border-amber-800/40 bg-amber-950/20">
          <span className="text-xs text-amber-400 font-medium">Warnings</span>
          <p className="text-2xl font-bold text-amber-300 mt-1">{summary.WARNING || 0}</p>
        </div>
        <div className="card p-4 border border-blue-800/40 bg-blue-950/20">
          <span className="text-xs text-blue-400 font-medium">Informational</span>
          <p className="text-2xl font-bold text-blue-300 mt-1">{summary.INFO || 0}</p>
        </div>
      </div>

      {/* Language Filter */}
      <div className="flex items-center gap-2 pt-1 flex-wrap">
        <span className="text-xs text-slate-400 mr-2">Language:</span>
        {['ALL', 'Python', 'C', 'C++', 'Java', 'JavaScript', 'TypeScript', 'VHDL'].map(lang => (
          <button
            key={lang}
            onClick={() => setSelectedLang(lang)}
            className={`px-3 py-1 rounded text-xs font-medium transition ${
              selectedLang === lang
                ? 'bg-sky-500 text-white'
                : 'bg-surface-800 text-slate-400 hover:bg-surface-700'
            }`}
          >
            {lang}
          </button>
        ))}
      </div>

      {/* Content */}
      {isLoading ? (
        <div className="card p-12 flex flex-col items-center justify-center text-slate-400 gap-3">
          <Loader2 size={24} className="animate-spin text-sky-400" />
          <span className="text-sm">Verifying coding standards across source files...</span>
        </div>
      ) : error ? (
        <div className="card p-6 border border-rose-800/60 bg-rose-950/20 text-rose-300 text-sm">
          Failed to load coding standards: {(error as Error).message}
        </div>
      ) : violations.length === 0 ? (
        <div className="card p-12 flex flex-col items-center justify-center text-slate-400 gap-2 border border-surface-700/60">
          <FileCheck2 size={36} className="text-emerald-400 mb-1" />
          <span className="text-sm font-semibold text-slate-200">No Standard Violations Found</span>
          <span className="text-xs text-slate-500">
            All scanned files adhere to configured rules for {selectedLang === 'ALL' ? 'all languages' : selectedLang}.
          </span>
        </div>
      ) : (
        <div className="card overflow-hidden border border-surface-700/60">
          <div className="divide-y divide-surface-700/50">
            {violations.map((item: any, idx: number) => {
              const badge = SEV_BADGES[item.severity] || SEV_BADGES.INFO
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
                            className={`px-2 py-0.5 rounded text-[11px] font-semibold border ${badge.bg} ${badge.text} ${badge.border}`}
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
                          <span className="text-sm font-semibold text-slate-200">
                            {item.rule_name}
                          </span>
                        </div>
                        <p className="text-xs text-slate-400">{item.explanation}</p>
                      </div>
                    </div>

                    {/* Code Link */}
                    <Link
                      to={`/analysis/${project.id}/code?file=${encodeURIComponent(item.file)}&line=${item.line}`}
                      className="flex items-center gap-1 text-xs text-sky-400 hover:text-sky-300 font-mono shrink-0 px-2 py-1 bg-surface-900 rounded border border-surface-700/60"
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
                        <span className="text-slate-400 font-semibold block mb-1">Evidence Code:</span>
                        <pre className="p-2.5 rounded bg-surface-950 font-mono text-slate-300 border border-surface-800 overflow-x-auto">
                          {item.evidence}
                        </pre>
                      </div>
                      <div className="p-2.5 rounded bg-surface-900/80 border border-surface-800 text-slate-300 space-y-1">
                        <span className="text-sky-400 font-semibold flex items-center gap-1">
                          <Info size={12} /> Remediation:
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
