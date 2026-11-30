import React, { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  Sparkles,
  Network,
  Code2,
  Zap,
  Layers,
  ShieldCheck,
  Check,
  ExternalLink,
  ChevronDown,
  ChevronUp,
  AlertTriangle,
  Info,
  Sliders,
  FileCode,
} from 'lucide-react'
import {
  getSDLCModes,
  getSDLCAnalysis,
  setProjectSDLCMode,
  type SDLCAnalysisResponse,
  type ModeRecommendation,
  type PrioritizedFinding,
} from '../../api/client'
import { useAppStore, type Project } from '../../store/appStore'

const MODE_ICON_MAP: Record<string, React.ReactNode> = {
  reverse_engineering: <Network size={16} className="text-brand-400" />,
  development: <Code2 size={16} className="text-emerald-400" />,
  maintenance: <Zap size={16} className="text-amber-400" />,
  modernization: <Layers size={16} className="text-purple-400" />,
  security_reliability: <ShieldCheck size={16} className="text-rose-400" />,
}

export function SDLCWorkbench({ project }: { project: Project }) {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const { activeSDLCMode, setActiveSDLCMode } = useAppStore()
  const [showAllFindings, setShowAllFindings] = useState(false)

  // 1. Fetch SDLC Modes Catalog
  const { data: sdlcData, isLoading: catalogLoading } = useQuery({
    queryKey: ['sdlcModes', project.id],
    queryFn: () => getSDLCModes(project.id),
    enabled: ['COMPLETED', 'PARTIAL'].includes(project.status),
  })

  // 2. Fetch mode-specific analysis for active mode
  const { data: analysis, isLoading: analysisLoading } = useQuery<SDLCAnalysisResponse>({
    queryKey: ['sdlcAnalysis', project.id, activeSDLCMode],
    queryFn: () => getSDLCAnalysis(project.id, activeSDLCMode),
    enabled: ['COMPLETED', 'PARTIAL'].includes(project.status),
  })

  // 3. Mutation to persist mode selection to backend
  const modeMutation = useMutation({
    mutationFn: (newMode: string) => setProjectSDLCMode(project.id, newMode),
    onSuccess: (data) => {
      setActiveSDLCMode(data.current_mode)
      queryClient.invalidateQueries({ queryKey: ['sdlcAnalysis', project.id] })
      queryClient.invalidateQueries({ queryKey: ['sdlcModes', project.id] })
      queryClient.invalidateQueries({ queryKey: ['project', project.id] })
    },
  })

  const modes = sdlcData?.modes || []

  return (
    <div className="space-y-4">
      {/* SDLC Modes Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-slate-100 flex items-center gap-2">
            <Sparkles size={18} className="text-brand-400" />
            SDLC Analysis Workbench & Mode Context
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Switch engineering perspective to adjust KPI calculations, prioritize findings, and surface mode-specific recommendations.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-[11px] text-slate-400">Persisted Project Mode:</span>
          <span className="tag font-mono text-[11px]">{sdlcData?.current_mode || 'reverse_engineering'}</span>
        </div>
      </div>

      {/* 5 Mode Selection Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
        {modes.map((m) => {
          const isSelected = m.id === activeSDLCMode
          return (
            <button
              key={m.id}
              type="button"
              onClick={() => {
                setActiveSDLCMode(m.id)
                modeMutation.mutate(m.id)
              }}
              className={`p-3 rounded-xl border text-left transition-all relative overflow-hidden flex flex-col justify-between ${
                isSelected
                  ? 'bg-brand-600/10 border-brand-500/70 shadow-lg ring-1 ring-brand-500/40'
                  : 'bg-surface-900/60 border-surface-700 hover:border-surface-600 hover:bg-surface-800/50'
              }`}
            >
              <div>
                <div className="flex items-center justify-between mb-2">
                  <div className="p-1.5 rounded-lg bg-surface-800 border border-surface-700/80">
                    {MODE_ICON_MAP[m.id] || <Network size={16} />}
                  </div>
                  {isSelected ? (
                    <span className="badge-verified text-[10px] py-0.5 px-1.5 flex items-center gap-1">
                      <Check size={10} /> Active
                    </span>
                  ) : (
                    <span className="text-[10px] text-slate-500">Select</span>
                  )}
                </div>
                <div className="text-xs font-bold text-slate-100">{m.label}</div>
                <div className="text-[10px] text-slate-400 mt-1 line-clamp-2 leading-relaxed">
                  {m.short_desc}
                </div>
              </div>

              <div className="mt-3 pt-2 border-t border-surface-800/80 flex flex-wrap gap-1">
                {m.primary_focus.slice(0, 2).map((focus) => (
                  <span key={focus} className="text-[9px] px-1.5 py-0.5 rounded bg-surface-800 text-slate-300 border border-surface-700/60">
                    {focus}
                  </span>
                ))}
              </div>
            </button>
          )
        })}
      </div>

      {/* Active Mode Details & Grounded Analysis */}
      {analysis && (
        <div className="card p-5 border-brand-500/30 bg-surface-900/50 space-y-5">
          {/* Active Mode Summary Bar */}
          <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-surface-800">
            <div>
              <div className="flex items-center gap-2">
                <span className="text-sm font-bold text-slate-100 flex items-center gap-1.5">
                  {MODE_ICON_MAP[analysis.mode]}
                  {analysis.mode_info.label} Perspective
                </span>
                <span className="text-xs text-slate-500 font-mono">({analysis.total_findings} findings evaluated)</span>
              </div>
              <p className="text-xs text-slate-400 mt-1">{analysis.summary}</p>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-xs text-rose-400 bg-rose-500/10 border border-rose-500/20 px-2 py-0.5 rounded font-mono">
                {analysis.critical_findings_count} Critical
              </span>
              <span className="text-xs text-amber-400 bg-amber-500/10 border border-amber-500/20 px-2 py-0.5 rounded font-mono">
                {analysis.high_findings_count} High
              </span>
              <span className="text-xs text-blue-400 bg-blue-500/10 border border-blue-500/20 px-2 py-0.5 rounded font-mono">
                {analysis.medium_findings_count} Medium
              </span>
            </div>
          </div>

          {/* Mode KPIs Row */}
          <div>
            <h4 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2.5">
              Mode Ground-Truth KPIs
            </h4>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              {analysis.kpis.map((kpi) => (
                <div key={kpi.key} className="p-3.5 rounded-lg bg-surface-900 border border-surface-700/80">
                  <div className="flex items-center justify-between text-xs text-slate-400 mb-1">
                    <span>{kpi.label}</span>
                    <span className={`w-2 h-2 rounded-full ${
                      kpi.status === 'healthy' ? 'bg-emerald-400' :
                      kpi.status === 'warning' ? 'bg-amber-400' :
                      kpi.status === 'critical' ? 'bg-rose-400' : 'bg-blue-400'
                    }`} />
                  </div>
                  <div className="text-lg font-bold text-slate-100 font-mono">
                    {kpi.value} {kpi.unit && <span className="text-xs font-normal text-slate-400 font-sans">{kpi.unit}</span>}
                  </div>
                  <div className="text-[10px] text-slate-500 mt-1 line-clamp-2">{kpi.description}</div>
                </div>
              ))}
            </div>
          </div>

          {/* Grounded Actionable Recommendations */}
          <div>
            <div className="flex items-center justify-between mb-2.5">
              <h4 className="text-xs font-semibold text-slate-400 uppercase tracking-wider">
                Mode-Grounded Recommendations ({analysis.recommendations.length})
              </h4>
              <span className="text-[11px] text-slate-500">Linked to AST nodes, call paths & findings</span>
            </div>

            {analysis.recommendations.length === 0 ? (
              <div className="p-4 rounded-lg bg-surface-900 border border-surface-800 text-center text-xs text-slate-500">
                No active recommendations required under this mode.
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {analysis.recommendations.map((rec) => (
                  <div key={rec.id} className="p-3.5 rounded-lg bg-surface-900/90 border border-surface-700/80 flex flex-col justify-between">
                    <div>
                      <div className="flex items-start justify-between gap-2 mb-1.5">
                        <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded border ${
                          rec.priority === 'CRITICAL' ? 'bg-rose-500/10 text-rose-400 border-rose-500/30' :
                          rec.priority === 'HIGH' ? 'bg-amber-500/10 text-amber-400 border-amber-500/30' :
                          'bg-blue-500/10 text-blue-400 border-blue-500/30'
                        }`}>
                          {rec.priority}
                        </span>
                        <span className="text-[10px] text-slate-500 font-mono">{rec.category}</span>
                      </div>
                      <div className="text-xs font-semibold text-slate-200">{rec.title}</div>
                      <p className="text-[11px] text-slate-400 mt-1 leading-relaxed">{rec.reason}</p>

                      {/* Evidence snippets */}
                      {(rec.supporting_evidence || rec.evidence || []).length > 0 && (
                        <div className="mt-2 p-2 rounded bg-surface-950/70 border border-surface-800 text-[10px] font-mono text-slate-400 space-y-0.5">
                          {(rec.supporting_evidence || rec.evidence || []).map((ev, i) => (
                            <div key={i} className="truncate">• {ev}</div>
                          ))}
                        </div>
                      )}

                      {/* Limitations notice if present */}
                      {rec.limitations && (
                        <div className="mt-1.5 text-[9px] text-slate-500 italic">
                          Heuristic scope: {rec.limitations}
                        </div>
                      )}
                    </div>

                    <div className="mt-3 pt-2.5 border-t border-surface-800 flex items-center justify-between text-xs">
                      <span className="text-[10px] text-slate-400 line-clamp-1 flex-1 mr-2">
                        <span className="font-semibold text-slate-300">Action:</span> {rec.actionable_next_step}
                      </span>
                      {rec.target_page && (
                        <button
                          type="button"
                          onClick={() => navigate(`/analysis/${project.id}/${rec.target_page}`)}
                          className="btn-secondary text-[11px] py-1 px-2 flex items-center gap-1 flex-shrink-0"
                        >
                          Inspect <ExternalLink size={11} />
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Mode-Prioritized Findings Table Preview */}
          {analysis.prioritized_findings.length > 0 && (
            <div className="pt-2 border-t border-surface-800">
              <div className="flex items-center justify-between mb-2">
                <div className="flex items-center gap-2">
                  <Sliders size={14} className="text-brand-400" />
                  <h4 className="text-xs font-semibold text-slate-400 uppercase tracking-wider">
                    Mode-Prioritized Findings
                  </h4>
                </div>
                <button
                  type="button"
                  onClick={() => setShowAllFindings(!showAllFindings)}
                  className="text-xs text-brand-400 hover:text-brand-300 flex items-center gap-1"
                >
                  {showAllFindings ? (
                    <>Show Top 5 <ChevronUp size={12} /></>
                  ) : (
                    <>View All ({analysis.prioritized_findings.length}) <ChevronDown size={12} /></>
                  )}
                </button>
              </div>

              <div className="overflow-x-auto rounded-lg border border-surface-800">
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="bg-surface-950/80 text-slate-400 border-b border-surface-800 text-[11px]">
                      <th className="py-2 px-3 font-semibold">Rank</th>
                      <th className="py-2 px-3 font-semibold">Mode Priority</th>
                      <th className="py-2 px-3 font-semibold">Raw Severity</th>
                      <th className="py-2 px-3 font-semibold">Finding</th>
                      <th className="py-2 px-3 font-semibold">Category</th>
                      <th className="py-2 px-3 font-semibold">Location</th>
                      <th className="py-2 px-3 font-semibold text-right">Priority Score</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-surface-800 text-slate-300">
                    {(showAllFindings
                      ? analysis.prioritized_findings
                      : analysis.prioritized_findings.slice(0, 5)
                    ).map((f) => (
                      <tr key={`${f.rule_id}-${f.file}-${f.line_start}`} className="hover:bg-surface-800/40">
                        <td className="py-2 px-3 font-mono text-slate-500 font-bold">
                          #{f.mode_priority_rank || 1}
                        </td>
                        <td className="py-2 px-3">
                          <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded border ${
                            f.mode_priority === 'CRITICAL' ? 'bg-rose-500/10 text-rose-400 border-rose-500/30' :
                            f.mode_priority === 'HIGH' ? 'bg-amber-500/10 text-amber-400 border-amber-500/30' :
                            f.mode_priority === 'MEDIUM' ? 'bg-blue-500/10 text-blue-400 border-blue-500/30' :
                            'bg-slate-700/20 text-slate-400 border-slate-700/30'
                          }`}>
                            {f.mode_priority}
                          </span>
                        </td>
                        <td className="py-2 px-3 text-[11px] text-slate-400 font-mono">
                          {f.original_severity}
                        </td>
                        <td className="py-2 px-3 font-medium text-slate-200">
                          {f.rule_name}
                          <div className="text-[10px] text-slate-500 truncate max-w-xs">{f.explanation || f.why_it_matters}</div>
                        </td>
                        <td className="py-2 px-3 text-[11px] text-slate-400">
                          {f.category}
                        </td>
                        <td className="py-2 px-3 font-mono text-[11px] text-brand-400">
                          {f.file ? `${f.file}:${f.line_start}` : 'global'}
                        </td>
                        <td className="py-2 px-3 text-right font-mono font-bold text-slate-200">
                          {f.mode_priority_score || f.mode_weight_score} pts
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Data Availability & Safe Boundaries Note */}
          <div className="p-3 rounded-lg bg-surface-950/60 border border-surface-800 text-[11px] text-slate-400 flex items-start gap-2">
            <Info size={14} className="text-slate-500 flex-shrink-0 mt-0.5" />
            <div>
              <span className="font-semibold text-slate-300">Phase 6 Non-Destructive Perspective Adaptation:</span> Switching modes reorganizes dashboard metrics, scoring weights, and navigation emphasis based on real persisted evidence without re-triggering expensive repository parsing or graph regeneration.
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
export default SDLCWorkbench
