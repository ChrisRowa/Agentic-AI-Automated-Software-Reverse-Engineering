import React from 'react'
import { useOutletContext, Link, useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { 
  Code2, Layers, GitGraph, Network, 
  BarChart3, FileCode, CheckCircle2, Clock, Zap, AlertCircle,
  Boxes, ArrowRight, ShieldAlert, Sparkles, ExternalLink, Check,
  AlertTriangle, Info, ShieldCheck
} from 'lucide-react'
import { 
  getOverview, getVerification
} from '../../api/client'
import { SDLCWorkbench } from '../../components/sdlc/SDLCWorkbench'
import { useAppStore } from '../../store/appStore'
import type { Project } from '../../store/appStore'
import { PieChart, Pie, Cell, ResponsiveContainer, Tooltip } from 'recharts'

const LANG_COLORS: Record<string, string> = {
  Python: '#3b82f6', JavaScript: '#f59e0b', TypeScript: '#6366f1',
  Java: '#f97316', 'C#': '#8b5cf6', Go: '#06b6d4',
  Rust: '#ef4444', HTML: '#ec4899', CSS: '#10b981', default: '#64748b',
}

const MODE_ICON_MAP: Record<string, React.ReactNode> = {
  'reverse_engineering': <Network size={16} className="text-cyan-400" />,
  'development':         <Code2 size={16} className="text-emerald-400" />,
  'maintenance':         <Zap size={16} className="text-amber-400" />,
  'modernization':       <Layers size={16} className="text-purple-400" />,
  'security_reliability': <ShieldAlert size={16} className="text-rose-400" />,
}

function StatCard({ icon, label, value, sub, color = 'brand' }: {
  icon: React.ReactNode; label: string; value: string | number; sub?: string; color?: string
}) {
  return (
    <div className="stat-card group hover:border-brand-600/30 transition-colors">
      <div className={`w-8 h-8 rounded-lg flex items-center justify-center mb-3
        ${color === 'green' ? 'bg-emerald-500/15 text-emerald-400' :
          color === 'blue' ? 'bg-blue-500/15 text-blue-400' :
          color === 'orange' ? 'bg-orange-500/15 text-orange-400' :
          color === 'purple' ? 'bg-purple-500/15 text-purple-400' :
          'bg-brand-500/15 text-brand-400'}`}>
        {icon}
      </div>
      <div className="stat-value">{typeof value === 'number' ? value.toLocaleString() : value}</div>
      <div className="stat-label">{label}</div>
      {sub && <div className="text-xs text-slate-500 mt-0.5">{sub}</div>}
    </div>
  )
}

function AnalysisRunning({ project }: { project: Project }) {
  const steps = [
    { label: 'Extract archive', done: project.analysis_progress >= 15 },
    { label: 'Discover repository structure', done: project.analysis_progress >= 35 },
    { label: 'Parse AST and symbols', done: project.analysis_progress >= 55 },
    { label: 'Build knowledge graphs', done: project.analysis_progress >= 72 },
    { label: 'Semantic chunking & vector indexing', done: project.analysis_progress >= 82 },
    { label: 'Multi-agent analysis & claims', done: project.analysis_progress >= 92 },
    { label: 'Evidence verification', done: project.analysis_progress >= 98 },
  ]

  return (
    <div className="max-w-xl mx-auto py-16 text-center space-y-6">
      <div className="w-16 h-16 rounded-2xl bg-brand-600/20 border border-brand-500/30 flex items-center justify-center mx-auto animate-pulse">
        <Zap size={28} className="text-brand-400 animate-spin" />
      </div>
      <div>
        <h2 className="text-xl font-bold text-slate-100">Analyzing Repository...</h2>
        <p className="text-sm text-slate-400 mt-1">Status: {project.status.replace(/_/g, ' ')}</p>
      </div>

      <div className="card p-4 space-y-2 text-left">
        <div className="flex justify-between text-xs text-slate-400 mb-1">
          <span>Overall Progress</span>
          <span>{Math.round(project.analysis_progress)}%</span>
        </div>
        <div className="progress-bar">
          <div className="progress-fill" style={{ width: `${project.analysis_progress}%` }} />
        </div>
      </div>

      <div className="card p-4 space-y-2 text-left">
        {steps.map((s, i) => (
          <div key={i} className="flex items-center gap-2.5 text-xs">
            {s.done ? (
              <CheckCircle2 size={14} className="text-emerald-400 flex-shrink-0" />
            ) : (
              <div className="w-3.5 h-3.5 rounded-full border border-slate-600 flex-shrink-0" />
            )}
            <span className={s.done ? 'text-slate-300' : 'text-slate-500'}>{s.label}</span>
          </div>
        ))}
      </div>
    </div>
  )
}

function SDLCModesHub({ project }: { project: Project }) {
  return <SDLCWorkbench project={project} />
}

export default function DashboardPage() {
  const project = useOutletContext<Project>()

  const { data: overview } = useQuery({
    queryKey: ['overview', project.id],
    queryFn: () => getOverview(project.id),
    enabled: ['COMPLETED', 'PARTIAL'].includes(project.status),
  })

  const { data: verification } = useQuery({
    queryKey: ['verification', project.id],
    queryFn: () => getVerification(project.id),
    enabled: ['COMPLETED', 'PARTIAL'].includes(project.status),
  })

  if (['PENDING', 'EXTRACTING', 'DISCOVERING', 'PARSING', 'BUILDING_GRAPHS',
       'INDEXING', 'AGENT_ANALYSIS', 'VERIFYING'].includes(project.status)) {
    return <AnalysisRunning project={project} />
  }

  const langData = Object.entries(project.detected_languages || {}).map(([name, pct]) => ({
    name, value: pct as number, color: LANG_COLORS[name] || LANG_COLORS.default
  }))

  const verSummary = verification || {}
  const depCount = project.total_dependencies || overview?.dependencies?.length || 0
  const apiCount = project.total_api_endpoints || overview?.api_endpoints?.length || 0

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Header */}
      <div>
        <h1 className="text-2xl font-bold text-slate-100">{project.name}</h1>
        <div className="flex items-center gap-3 mt-1">
          {project.status === 'COMPLETED' && (
            <span className="badge-completed"><CheckCircle2 size={10}/>Analysis Complete</span>
          )}
          {project.status === 'FAILED' && (
            <span className="badge-failed"><AlertCircle size={10}/>Analysis Failed</span>
          )}
          {project.status === 'PARTIAL' && (
            <span className="badge-uncertain"><AlertCircle size={10}/>Partial Analysis</span>
          )}
          {project.project_type && <span className="tag">{project.project_type}</span>}
          {project.primary_language && <span className="tag">{project.primary_language}</span>}
        </div>
      </div>

      {/* Failure Banner */}
      {project.status === 'FAILED' && (
        <div className="p-4 bg-red-500/10 border border-red-500/30 rounded-xl text-red-400 space-y-1">
          <div className="flex items-center gap-2 font-semibold">
            <AlertCircle size={18} />
            Analysis Failed / Validation Error
          </div>
          <p className="text-sm text-red-300">
            {project.error_message || 'Analysis could not be completed. Zero supported source files were detected in the uploaded archive or folder.'}
          </p>
        </div>
      )}

      {/* SDLC Modes Workbench Hub */}
      {['COMPLETED', 'PARTIAL'].includes(project.status) && (
        <SDLCModesHub project={project} />
      )}

      {/* Executive summary */}
      {overview?.executive_summary && (
        <div className="card p-5 border-brand-600/20">
          <h3 className="section-title mb-2"><Zap size={16} className="text-brand-400"/>Executive Summary</h3>
          <p className="text-slate-300 text-sm leading-relaxed">{overview.executive_summary}</p>
        </div>
      )}

      {/* Stats */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4">
        <StatCard icon={<FileCode size={16}/>} label="Files" value={project.total_files} color="blue"/>
        <StatCard icon={<Layers size={16}/>} label="Classes" value={project.total_classes} color="purple"/>
        <StatCard icon={<Code2 size={16}/>} label="Functions" value={project.total_functions} color="brand"/>
        <StatCard icon={<GitGraph size={16}/>} label="Dependencies" value={depCount} color="orange"/>
        <StatCard icon={<Network size={16}/>} label="APIs" value={apiCount} color="green"/>
        <StatCard icon={<BarChart3 size={16}/>} label="Lines" value={project.total_lines_of_code} color="blue"/>
      </div>

      {/* Charts row */}
      <div className="grid md:grid-cols-2 gap-5">
        {/* Language distribution */}
        {langData.length > 0 && (
          <div className="card p-5">
            <h3 className="section-title mb-4">Language Distribution</h3>
            <div className="flex items-center gap-6">
              <ResponsiveContainer width={120} height={120}>
                <PieChart>
                  <Pie data={langData} cx={60} cy={60} innerRadius={35} outerRadius={55}
                       dataKey="value" paddingAngle={2}>
                    {langData.map((entry, i) => (
                      <Cell key={i} fill={entry.color} />
                    ))}
                  </Pie>
                  <Tooltip formatter={(v) => [`${v}%`, 'Share']} />
                </PieChart>
              </ResponsiveContainer>
              <div className="flex-1 space-y-2">
                {langData.map((lang) => (
                  <div key={lang.name} className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <div className="w-2.5 h-2.5 rounded-full" style={{ background: lang.color }} />
                      <span className="text-sm text-slate-300">{lang.name}</span>
                    </div>
                    <span className="text-sm font-medium text-slate-200">{lang.value}%</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}

        {/* Verification summary */}
        <div className="card p-5">
          <h3 className="section-title mb-4"><CheckCircle2 size={16} className="text-emerald-400"/>Claim Verification</h3>
          {(verSummary.total || 0) === 0 ? (
            <div className="flex items-center gap-2 text-slate-400 text-sm py-4">
              <Clock size={14}/>
              No claims generated yet
            </div>
          ) : (
            <div className="space-y-3">
              {[
                { key: 'verified',    label: 'Verified',    cls: 'badge-verified',    pct: verSummary.verified || 0 },
                { key: 'inferred',    label: 'Inferred',    cls: 'badge-inferred',    pct: verSummary.inferred || 0 },
                { key: 'uncertain',   label: 'Uncertain',   cls: 'badge-uncertain',   pct: verSummary.uncertain || 0 },
                { key: 'unsupported', label: 'Unsupported', cls: 'badge-unsupported', pct: verSummary.unsupported || 0 },
              ].map((s) => (
                <div key={s.key}>
                  <div className="flex justify-between text-xs mb-1">
                    <span className={s.cls}>{s.label}</span>
                    <span className="text-slate-400">{s.pct}</span>
                  </div>
                  <div className="progress-bar">
                    <div className="progress-fill" 
                         style={{ width: `${verSummary.total ? (s.pct / verSummary.total) * 100 : 0}%` }} />
                  </div>
                </div>
              ))}
              <p className="text-xs text-slate-500 pt-1">Total: {verSummary.total} claims</p>
            </div>
          )}
        </div>
      </div>

      {/* APIs & Dependencies Breakdown Row */}
      <div className="grid md:grid-cols-2 gap-5">
        {/* API Endpoints */}
        <div className="card p-5">
          <div className="flex items-center justify-between mb-4">
            <h3 className="section-title flex items-center gap-2">
              <Network size={16} className="text-emerald-400" />
              Exposed API Endpoints ({apiCount})
            </h3>
            <span className="text-xs text-slate-500 font-mono">REST / Web Routes</span>
          </div>

          {!overview?.api_endpoints || overview.api_endpoints.length === 0 ? (
            <div className="text-slate-500 text-xs py-4 text-center">
              No web route decorators detected in analyzed source files.
            </div>
          ) : (
            <div className="space-y-2 max-h-72 overflow-y-auto pr-1 no-scrollbar">
              {overview.api_endpoints.map((ep: any, idx: number) => {
                const methodColor =
                  ep.method === 'GET'
                    ? 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30'
                    : ep.method === 'POST'
                    ? 'bg-blue-500/15 text-blue-400 border-blue-500/30'
                    : ep.method === 'DELETE'
                    ? 'bg-rose-500/15 text-rose-400 border-rose-500/30'
                    : 'bg-amber-500/15 text-amber-400 border-amber-500/30'

                return (
                  <div
                    key={ep.id || idx}
                    className="p-2.5 rounded-lg bg-surface-900/60 border border-surface-700/60 flex items-center justify-between text-xs hover:border-surface-600 transition-colors"
                  >
                    <div className="flex items-center gap-2.5 overflow-hidden">
                      <span className={`px-2 py-0.5 rounded text-[10px] font-mono font-bold border ${methodColor}`}>
                        {ep.method}
                      </span>
                      <span className="font-mono text-slate-200 truncate">{ep.path}</span>
                    </div>
                    <div className="flex items-center gap-2 flex-shrink-0 text-slate-400 font-mono text-[11px]">
                      {ep.handler && <span className="text-brand-300">{ep.handler}()</span>}
                      {ep.file_path && (
                        <>
                          <span className="text-slate-600">·</span>
                          <span className="text-slate-500 text-[10px] truncate max-w-[120px]">
                            {ep.file_path.split('/').pop()}
                          </span>
                        </>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>

        {/* Project Dependencies */}
        <div className="card p-5">
          <div className="flex items-center justify-between mb-4">
            <h3 className="section-title flex items-center gap-2">
              <GitGraph size={16} className="text-orange-400" />
              Software Dependencies ({depCount})
            </h3>
            <span className="text-xs text-slate-500 font-mono">Manifests & Imports</span>
          </div>

          {!overview?.dependencies || overview.dependencies.length === 0 ? (
            <div className="text-slate-500 text-xs py-4 text-center">
              No external package dependencies recorded.
            </div>
          ) : (
            <div className="flex flex-wrap gap-2 max-h-72 overflow-y-auto pr-1 no-scrollbar content-start">
              {overview.dependencies.map((dep: any, idx: number) => (
                <div
                  key={dep.id || idx}
                  className="px-2.5 py-1.5 rounded-md bg-surface-900/70 border border-surface-700/70 text-xs flex items-center gap-2 hover:border-orange-500/40 transition-colors"
                >
                  <span className="w-1.5 h-1.5 rounded-full bg-orange-400" />
                  <span className="font-mono font-medium text-slate-200">{dep.name}</span>
                  {dep.version && dep.version !== 'imported' && dep.version !== 'any' && (
                    <span className="text-[10px] text-orange-300/80 font-mono bg-orange-500/10 px-1 rounded">
                      {dep.version}
                    </span>
                  )}
                  <span className="text-[9px] uppercase tracking-wider text-slate-500 font-semibold">
                    {dep.ecosystem}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Import Analysis Overview */}
      {overview?.import_summary && (
        <div className="card p-5 border-brand-500/20 bg-surface-900/30">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-2">
              <Boxes size={18} className="text-brand-400" />
              <h3 className="section-title">Import Detection & Module Relationships</h3>
            </div>
            <Link
              to={`/analysis/${project.id}/imports`}
              className="text-xs text-brand-400 hover:text-brand-300 flex items-center gap-1 font-medium transition-colors"
            >
              Explore Full Import Graph & Table <ArrowRight size={13} />
            </Link>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 mb-4">
            <div className="p-3 rounded-lg bg-surface-900/80 border border-surface-800">
              <div className="text-xs text-slate-400 mb-1">Total Imports</div>
              <div className="text-lg font-bold text-slate-100 font-mono">
                {overview.import_summary.total_imports ?? 0}
              </div>
            </div>
            <div className="p-3 rounded-lg bg-emerald-500/5 border border-emerald-500/20">
              <div className="text-xs text-emerald-400 mb-1">Internal Project</div>
              <div className="text-lg font-bold text-emerald-400 font-mono">
                {overview.import_summary.internal_imports ?? 0}
              </div>
            </div>
            <div className="p-3 rounded-lg bg-purple-500/5 border border-purple-500/20">
              <div className="text-xs text-purple-400 mb-1">External Packages</div>
              <div className="text-lg font-bold text-purple-400 font-mono">
                {overview.import_summary.external_imports ?? 0}
              </div>
            </div>
            <div className="p-3 rounded-lg bg-sky-500/5 border border-sky-500/20">
              <div className="text-xs text-sky-400 mb-1">Standard Library</div>
              <div className="text-lg font-bold text-sky-400 font-mono">
                {overview.import_summary.stdlib_imports ?? 0}
              </div>
            </div>
            <div className="p-3 rounded-lg bg-amber-500/5 border border-amber-500/20">
              <div className="text-xs text-amber-400 mb-1">Unresolved</div>
              <div className="text-lg font-bold text-amber-400 font-mono">
                {overview.import_summary.unresolved_imports ?? 0}
              </div>
            </div>
          </div>

          {overview.import_summary.top_imported_modules?.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-surface-800/80">
              <span className="text-xs text-slate-400 font-medium mr-1">Most Referenced:</span>
              {overview.import_summary.top_imported_modules.slice(0, 6).map((tm: any) => (
                <span
                  key={tm.module}
                  className="px-2 py-0.5 rounded bg-surface-800 text-xs font-mono text-slate-300 border border-surface-700 flex items-center gap-1.5"
                >
                  <span className="text-brand-300">{tm.module}</span>
                  <span className="text-[10px] text-slate-500">×{tm.count}</span>
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Frameworks */}
      {(project.detected_frameworks || []).length > 0 && (
        <div className="card p-5">
          <h3 className="section-title mb-3">Detected Frameworks & Technologies</h3>
          <div className="flex flex-wrap gap-2">
            {project.detected_frameworks!.map((fw) => (
              <span key={fw} className="tag px-3 py-1">{fw}</span>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
