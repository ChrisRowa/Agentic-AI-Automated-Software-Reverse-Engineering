import React, { useEffect, useState } from 'react'
import { Outlet, useParams, useNavigate, NavLink } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  Brain, LayoutDashboard, GitGraph, Code2, Network, Scissors,
  GitBranch, SquareDashedBottom, ShieldCheck, ShieldAlert, FileCheck2, MessageSquare,
  FileText, Zap, ChevronLeft, AlertCircle, Loader2, Boxes, Layers, ChevronDown,
  Sparkles, Check
} from 'lucide-react'
import { getProject, getSDLCModes, setProjectSDLCMode } from '../api/client'
import type { SDLCModeInfo } from '../api/client'
import { useAppStore } from '../store/appStore'
import type { Project } from '../store/appStore'

const NAV_ITEMS_MAP: Record<string, { path: string; icon: React.ReactNode; label: string }> = {
  'dashboard':    { path: 'dashboard',    icon: <LayoutDashboard size={15}/>, label: 'Dashboard' },
  'architecture': { path: 'architecture', icon: <Network size={15}/>,         label: 'Architecture' },
  'imports':      { path: 'imports',      icon: <Boxes size={15}/>,           label: 'Import Analysis' },
  'code':         { path: 'code',         icon: <Code2 size={15}/>,           label: 'Code Explorer' },
  'call-graph':   { path: 'call-graph',   icon: <GitGraph size={15}/>,        label: 'Call Graph' },
  'slicing':      { path: 'slicing',      icon: <Scissors size={15}/>,        label: 'Program Slicing' },
  'tracing':      { path: 'tracing',      icon: <GitBranch size={15}/>,       label: 'Traceability' },
  'impact':       { path: 'impact',       icon: <Zap size={15}/>,             label: 'Change Impact' },
  'uml':          { path: 'uml',          icon: <SquareDashedBottom size={15}/>, label: 'UML Diagrams' },
  'verification': { path: 'verification', icon: <ShieldCheck size={15}/>,     label: 'Verification' },
  'security':     { path: 'security',     icon: <ShieldAlert size={15}/>,     label: 'Security' },
  'standards':    { path: 'standards',    icon: <FileCheck2 size={15}/>,      label: 'Coding Standards' },
  'ask':          { path: 'ask',          icon: <MessageSquare size={15}/>,   label: 'Ask AI' },
  'documents':    { path: 'documents',    icon: <FileText size={15}/>,        label: 'Documents' },
}

const MODE_ICON_MAP: Record<string, React.ReactNode> = {
  'reverse_engineering': <Network size={14} className="text-cyan-400" />,
  'development':         <Code2 size={14} className="text-emerald-400" />,
  'maintenance':         <Zap size={14} className="text-amber-400" />,
  'modernization':       <Layers size={14} className="text-purple-400" />,
  'security_reliability': <ShieldAlert size={14} className="text-rose-400" />,
}

function ProgressBar({ progress, status }: { progress: number; status: string }) {
  const isRunning = !['COMPLETED', 'FAILED', 'PARTIAL', 'QUEUED'].includes(status)
  if (!isRunning) return null
  return (
    <div className="px-4 py-2 border-b border-surface-700/50">
      <div className="flex justify-between text-xs text-slate-400 mb-1">
        <span>{status.replace(/_/g, ' ')}</span>
        <span>{progress.toFixed(0)}%</span>
      </div>
      <div className="progress-bar">
        <div className="progress-fill" style={{ width: `${progress}%` }} />
      </div>
    </div>
  )
}

export default function AnalysisLayout() {
  const { projectId } = useParams<{ projectId: string }>()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { activeSDLCMode, setActiveSDLCMode } = useAppStore()
  const [modeDropdownOpen, setModeDropdownOpen] = useState(false)

  // 1. Fetch Project
  const { data: project, isLoading, error } = useQuery<Project>({
    queryKey: ['project', projectId],
    queryFn: () => getProject(projectId!),
    refetchInterval: (query) => {
      const p = query.state.data
      if (!p) return 1000
      const done = ['COMPLETED', 'FAILED', 'PARTIAL']
      return done.includes(p.status) ? false : 1000
    },
    enabled: !!projectId,
  })

  // 2. Fetch SDLC Modes Catalog
  const { data: sdlcData } = useQuery({
    queryKey: ['sdlcModes', projectId],
    queryFn: () => getSDLCModes(projectId!),
    enabled: !!projectId,
  })

  // Sync mode from project or catalog
  useEffect(() => {
    if (project?.current_sdlc_mode) {
      setActiveSDLCMode(project.current_sdlc_mode)
    } else if (sdlcData?.current_mode) {
      setActiveSDLCMode(sdlcData.current_mode)
    }
  }, [project?.current_sdlc_mode, sdlcData?.current_mode, setActiveSDLCMode])

  // Mutation to persist mode selection
  const modeMutation = useMutation({
    mutationFn: (newMode: string) => setProjectSDLCMode(projectId!, newMode),
    onSuccess: (data) => {
      setActiveSDLCMode(data.current_mode)
      queryClient.invalidateQueries({ queryKey: ['sdlcAnalysis', projectId] })
      queryClient.invalidateQueries({ queryKey: ['sdlcModes', projectId] })
      queryClient.invalidateQueries({ queryKey: ['project', projectId] })
    },
  })

  const currentModeInfo: SDLCModeInfo | undefined = sdlcData?.modes?.find(
    (m) => m.id === activeSDLCMode
  ) || sdlcData?.modes?.[0]

  const handleSelectMode = (modeId: string) => {
    setActiveSDLCMode(modeId)
    setModeDropdownOpen(false)
    modeMutation.mutate(modeId)
  }

  // Dynamic Navigation Reorganization based on active mode's primary workflow
  const basePages = (currentModeInfo?.primary_pages ? [...currentModeInfo.primary_pages] : Object.keys(NAV_ITEMS_MAP))
    .filter((p) => p !== 'report')
  const orderedWorkflowPages = basePages.includes('documents')
    ? basePages
    : [...basePages, 'documents']
  const primaryKeys = orderedWorkflowPages.slice(0, 5)
  const secondaryKeys = orderedWorkflowPages.slice(5)

  if (isLoading) {
    return (
      <div className="min-h-screen bg-surface-950 flex items-center justify-center">
        <div className="flex items-center gap-3 text-slate-400">
          <Loader2 size={20} className="animate-spin text-brand-400" />
          Loading project...
        </div>
      </div>
    )
  }

  if (error || !project) {
    return (
      <div className="min-h-screen bg-surface-950 flex flex-col items-center justify-center gap-4">
        <AlertCircle size={40} className="text-red-400" />
        <p className="text-slate-300">Project not found</p>
        <button onClick={() => navigate('/projects')} className="btn-secondary">
          Back to Projects
        </button>
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-surface-950 flex flex-col">
      {/* Top header */}
      <header className="border-b border-surface-800 bg-surface-950/95 backdrop-blur-xl sticky top-0 z-30 h-14 flex items-center">
        <div className="flex items-center h-full w-full px-4 gap-4">
          <button
            onClick={() => navigate('/projects')}
            className="flex items-center gap-1 text-slate-400 hover:text-slate-200 transition-colors text-sm"
          >
            <ChevronLeft size={15} /> Projects
          </button>
          <div className="h-4 w-px bg-surface-700" />
          <div className="flex items-center gap-2 flex-1 min-w-0">
            <div className="w-7 h-7 rounded-md bg-gradient-to-br from-brand-500 to-purple-600 
                            flex items-center justify-center flex-shrink-0">
              <Brain size={14} className="text-white" />
            </div>
            <div className="min-w-0">
              <div className="text-sm font-semibold text-slate-100 truncate">{project.name}</div>
              <div className="text-xs text-slate-500 truncate">{project.project_type || 'Analyzing...'}</div>
            </div>
          </div>
          <div className="flex items-center gap-3">
            {/* Status badge */}
            <div className={`badge ${
              project.status === 'COMPLETED' ? 'badge-completed' :
              project.status === 'FAILED' ? 'badge-failed' :
              project.status === 'PARTIAL' ? 'badge-uncertain' :
              'badge-running'
            }`}>
              {['COMPLETED','FAILED','PARTIAL'].includes(project.status) ? null : 
                <Loader2 size={10} className="animate-spin" />
              }
              {project.status.replace(/_/g, ' ')}
            </div>
            {/* Quick stats */}
            <div className="hidden lg:flex items-center gap-4 text-xs text-slate-400">
              <span><span className="font-semibold text-slate-200">{project.total_files}</span> files</span>
              <span><span className="font-semibold text-slate-200">{project.total_classes}</span> classes</span>
              <span><span className="font-semibold text-slate-200">{project.total_functions}</span> functions</span>
            </div>
          </div>
        </div>
      </header>

      <div className="flex flex-1 overflow-hidden">
        {/* Sidebar */}
        <nav className="w-60 flex-shrink-0 border-r border-surface-800 bg-surface-900/50 
                        flex flex-col overflow-y-auto no-scrollbar">
          {/* Progress indicator */}
          <ProgressBar progress={project.analysis_progress} status={project.status} />

          {/* SDLC Mode Selector Widget */}
          <div className="p-3 border-b border-surface-800/80">
            <div className="flex items-center justify-between mb-1.5 px-1">
              <span className="text-[10px] font-semibold text-slate-400 uppercase tracking-wider flex items-center gap-1">
                <Sparkles size={11} className="text-brand-400" />
                SDLC Analysis Mode
              </span>
              {modeMutation.isPending && <Loader2 size={10} className="animate-spin text-brand-400" />}
            </div>

            <div className="relative">
              <button
                type="button"
                onClick={() => setModeDropdownOpen(!modeDropdownOpen)}
                className="w-full flex items-center justify-between p-2 rounded-lg bg-surface-800/80 hover:bg-surface-800 border border-surface-700 text-left transition-all"
              >
                <div className="flex items-center gap-2 min-w-0">
                  <div className="w-6 h-6 rounded bg-surface-900 flex items-center justify-center flex-shrink-0 border border-surface-700">
                    {MODE_ICON_MAP[activeSDLCMode] || <Network size={14} className="text-brand-400" />}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="text-xs font-semibold text-slate-200 truncate">
                      {currentModeInfo?.label || 'Reverse Engineering'}
                    </div>
                  </div>
                </div>
                <ChevronDown size={14} className={`text-slate-400 transition-transform ${modeDropdownOpen ? 'rotate-180' : ''}`} />
              </button>

              {/* Mode Dropdown Menu */}
              {modeDropdownOpen && (
                <div className="absolute top-full left-0 right-0 mt-1.5 bg-surface-900 border border-surface-700 rounded-lg shadow-2xl z-40 p-1 space-y-0.5">
                  {(sdlcData?.modes || []).map((m) => {
                    const isSelected = m.id === activeSDLCMode
                    return (
                      <button
                        key={m.id}
                        type="button"
                        onClick={() => handleSelectMode(m.id)}
                        className={`w-full flex items-start gap-2 p-2 rounded-md text-left transition-all ${
                          isSelected
                            ? 'bg-brand-600/15 border border-brand-500/30 text-slate-100'
                            : 'hover:bg-surface-800 text-slate-300'
                        }`}
                      >
                        <div className="mt-0.5">{MODE_ICON_MAP[m.id] || <Network size={13} />}</div>
                        <div className="flex-1 min-w-0">
                          <div className="text-xs font-medium flex items-center justify-between">
                            <span>{m.label}</span>
                            {isSelected && <Check size={12} className="text-brand-400" />}
                          </div>
                          <div className="text-[10px] text-slate-400 line-clamp-1">{m.short_desc}</div>
                        </div>
                      </button>
                    )
                  })}
                </div>
              )}
            </div>
          </div>

          {/* Navigation Sections */}
          <div className="p-3 flex-1 space-y-4">
            {/* Primary Mode Workflow */}
            <div>
              <p className="px-2 pt-1 pb-1 text-[10px] font-semibold text-brand-400 uppercase tracking-widest flex items-center justify-between">
                <span>{currentModeInfo?.label || 'Mode'} Workflow</span>
                <span className="text-[9px] text-slate-500 font-normal">Prioritized</span>
              </p>
              {primaryKeys.map((key) => {
                const item = NAV_ITEMS_MAP[key]
                if (!item) return null
                return (
                  <NavLink
                    key={item.path}
                    to={`/analysis/${projectId}/${item.path}`}
                    className={({ isActive }) =>
                      isActive ? 'nav-item-active mb-0.5 block' : 'nav-item-inactive mb-0.5 block'
                    }
                  >
                    {item.icon}
                    <span>{item.label}</span>
                  </NavLink>
                )
              })}
            </div>

            {/* Remaining Analysis Tools */}
            {secondaryKeys.length > 0 && (
              <div>
                <p className="px-2 pt-1 pb-1 text-[10px] font-semibold text-slate-500 uppercase tracking-widest">
                  Comprehensive Tools
                </p>
                {secondaryKeys.map((key) => {
                  const item = NAV_ITEMS_MAP[key]
                  if (!item) return null
                  return (
                    <NavLink
                      key={item.path}
                      to={`/analysis/${projectId}/${item.path}`}
                      className={({ isActive }) =>
                        isActive ? 'nav-item-active mb-0.5 block' : 'nav-item-inactive mb-0.5 block'
                      }
                    >
                      {item.icon}
                      <span>{item.label}</span>
                    </NavLink>
                  )
                })}
              </div>
            )}
          </div>

          {/* Footer */}
          <div className="p-4 border-t border-surface-700/50">
            <div className="text-xs text-slate-500">
              {project.primary_language && (
                <div className="flex items-center gap-1.5 mb-1">
                  <div className={`w-2 h-2 rounded-full ${
                    project.primary_language === 'Python' ? 'bg-blue-400' :
                    project.primary_language === 'JavaScript' ? 'bg-yellow-400' :
                    project.primary_language === 'TypeScript' ? 'bg-blue-500' :
                    project.primary_language === 'Java' ? 'bg-orange-500' : 'bg-slate-400'
                  }`} />
                  {project.primary_language}
                </div>
              )}
              <div className="text-slate-600 truncate text-[10px]">{project.id.slice(0, 8)}...</div>
            </div>
          </div>
        </nav>

        {/* Main content */}
        <main className="flex-1 overflow-y-auto">
          {/* Active SDLC Mode Context Banner */}
          {currentModeInfo && (
            <div className="bg-gradient-to-r from-surface-900/90 via-surface-900/50 to-surface-950 border-b border-surface-800 px-6 py-2.5 flex flex-wrap items-center justify-between gap-3 text-xs">
              <div className="flex items-center gap-2.5">
                <span className="flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-surface-800 border border-surface-700 text-slate-200 font-medium">
                  {MODE_ICON_MAP[activeSDLCMode]}
                  {currentModeInfo.label} Mode Active
                </span>
                <span className="text-slate-400 hidden md:inline">
                  {currentModeInfo.short_desc}
                </span>
              </div>
              <div className="flex items-center gap-1.5">
                {currentModeInfo.primary_focus.slice(0, 3).map((f) => (
                  <span key={f} className="text-[10px] bg-surface-800/80 text-slate-300 px-2 py-0.5 rounded border border-surface-700/60 font-mono">
                    {f}
                  </span>
                ))}
              </div>
            </div>
          )}

          <div className="min-h-full p-6">
            <Outlet context={project} />
          </div>
        </main>
      </div>
    </div>
  )
}
