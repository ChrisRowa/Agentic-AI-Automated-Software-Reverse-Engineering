import React, { useState, useCallback, useRef, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useDropzone } from 'react-dropzone'
import { 
  Plus, Upload, Brain, Trash2, ExternalLink, 
  Clock, CheckCircle2, AlertCircle, Loader2, 
  FileArchive, Code2, ChevronRight, RefreshCw,
  FolderOpen, BarChart3, Database, Layers,
  Files, FileText, X, Check, ArrowRight
} from 'lucide-react'
import { listProjects, createProject, uploadRepository, deleteProject } from '../api/client'
import type { Project } from '../store/appStore'

const STATUS_CONFIG: Record<string, { color: string; icon: React.ReactNode; label: string }> = {
  QUEUED:          { color: 'badge-queued',    icon: <Clock size={10}/>,       label: 'Queued' },
  EXTRACTING:      { color: 'badge-running',   icon: <Loader2 size={10} className="animate-spin"/>, label: 'Extracting' },
  DISCOVERING:     { color: 'badge-running',   icon: <Loader2 size={10} className="animate-spin"/>, label: 'Discovering' },
  PARSING:         { color: 'badge-running',   icon: <Loader2 size={10} className="animate-spin"/>, label: 'Parsing' },
  BUILDING_GRAPHS: { color: 'badge-running',   icon: <Loader2 size={10} className="animate-spin"/>, label: 'Building Graphs' },
  INDEXING:        { color: 'badge-running',   icon: <Loader2 size={10} className="animate-spin"/>, label: 'Indexing' },
  AGENT_ANALYSIS:  { color: 'badge-running',   icon: <Loader2 size={10} className="animate-spin"/>, label: 'AI Analysis' },
  VERIFYING:       { color: 'badge-running',   icon: <Loader2 size={10} className="animate-spin"/>, label: 'Verifying' },
  COMPLETED:       { color: 'badge-completed', icon: <CheckCircle2 size={10}/>, label: 'Completed' },
  FAILED:          { color: 'badge-failed',    icon: <AlertCircle size={10}/>, label: 'Failed' },
  PARTIAL:         { color: 'badge-uncertain', icon: <AlertCircle size={10}/>, label: 'Partial' },
}

type UploadMode = 'zip' | 'folder'

interface StagedFile {
  file: File
  relativePath: string
  name: string
  size: number
  extension: string
}

function UploadModal({ projectId, onClose, onComplete }: {
  projectId: string; onClose: () => void; onComplete: () => void
}) {
  const [uploadMode, setUploadMode] = useState<UploadMode>('zip')
  const [stagedFiles, setStagedFiles] = useState<StagedFile[]>([])
  const [folderName, setFolderName] = useState<string>('')
  const [uploadProgress, setUploadProgress] = useState(0)
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState('')

  const fileInputRef = useRef<HTMLInputElement>(null)
  const folderInputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (folderInputRef.current) {
      folderInputRef.current.setAttribute('webkitdirectory', '')
      folderInputRef.current.setAttribute('directory', '')
    }
  }, [])

  const formatBytes = (bytes: number) => {
    if (bytes === 0) return '0 B'
    const k = 1024
    const sizes = ['B', 'KB', 'MB', 'GB']
    const i = Math.floor(Math.log(bytes) / Math.log(k))
    return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i]
  }

  const addFilesToStaging = useCallback((rawItems: { file: File; relativePath?: string }[], mode: UploadMode) => {
    setError('')
    if (rawItems.length === 0) return

    if (mode === 'zip') {
      const zipItem = rawItems.find(item => item.file.name.toLowerCase().endsWith('.zip'))
      if (!zipItem) {
        setError('Please select a valid .zip archive file.')
        return
      }
      setFolderName('')
      setStagedFiles([{
        file: zipItem.file,
        relativePath: zipItem.file.name,
        name: zipItem.file.name,
        size: zipItem.file.size,
        extension: '.zip',
      }])
    } else {
      // Folder upload mode: normalize paths and detect folder name
      let items = rawItems.map(item => {
        const rel = item.relativePath || (item.file as any).webkitRelativePath || item.file.name
        const cleanRel = rel.replace(/\\/g, '/').replace(/^\/+/, '')
        const ext = item.file.name.includes('.') ? '.' + item.file.name.split('.').pop()!.toLowerCase() : ''
        return {
          file: item.file,
          relativePath: cleanRel,
          name: item.file.name,
          size: item.file.size,
          extension: ext,
        }
      })

      // Strip common root folder prefix if all files share it
      if (items.length > 0 && items[0].relativePath.includes('/')) {
        const rootDir = items[0].relativePath.split('/')[0]
        if (items.every(it => it.relativePath.startsWith(rootDir + '/'))) {
          setFolderName(rootDir)
          items = items.map(it => ({
            ...it,
            relativePath: it.relativePath.slice(rootDir.length + 1),
          }))
        } else {
          setFolderName(rootDir)
        }
      } else if (items.length > 0) {
        setFolderName('Project Files')
      }

      setStagedFiles(items)
    }
  }, [])

  const handleDrop = useCallback(async (e: React.DragEvent) => {
    e.preventDefault()
    e.stopPropagation()
    if (uploading) return

    setError('')
    const items = e.dataTransfer.items
    if (!items || items.length === 0) {
      if (e.dataTransfer.files.length > 0) {
        const raw = Array.from(e.dataTransfer.files).map(f => ({ file: f }))
        addFilesToStaging(raw, uploadMode)
      }
      return
    }

    const collected: { file: File; relativePath: string }[] = []

    const traverseEntry = async (entry: any, currentPath: string): Promise<void> => {
      if (entry.isFile) {
        await new Promise<void>((resolve) => {
          entry.file((file: File) => {
            const rel = currentPath ? `${currentPath}/${file.name}` : file.name
            collected.push({ file, relativePath: rel })
            resolve()
          }, () => resolve())
        })
      } else if (entry.isDirectory) {
        const reader = entry.createReader()
        const readEntries = async () => {
          const batch: any[] = await new Promise((resolve) => {
            reader.readEntries((res: any[]) => resolve(res || []), () => resolve([]))
          })
          if (batch.length > 0) {
            for (const child of batch) {
              await traverseEntry(child, currentPath ? `${currentPath}/${entry.name}` : entry.name)
            }
            await readEntries()
          }
        }
        await readEntries()
      }
    }

    const entries: any[] = []
    for (let i = 0; i < items.length; i++) {
      const entry = items[i].webkitGetAsEntry?.()
      if (entry) entries.push(entry)
    }

    if (entries.length > 0) {
      for (const entry of entries) {
        await traverseEntry(entry, '')
      }
      if (collected.length > 0) {
        if (uploadMode === 'zip') {
          const zip = collected.find(c => c.file.name.toLowerCase().endsWith('.zip'))
          if (zip) {
            addFilesToStaging([zip], 'zip')
          } else {
            setError('Please drop a valid .zip archive file in ZIP Archive mode.')
          }
        } else {
          addFilesToStaging(collected, 'folder')
        }
        return
      }
    }

    if (e.dataTransfer.files.length > 0) {
      const raw = Array.from(e.dataTransfer.files).map(f => ({ file: f }))
      addFilesToStaging(raw, uploadMode)
    }
  }, [uploading, uploadMode, addFilesToStaging])

  const removeFile = (index: number) => {
    setStagedFiles(prev => prev.filter((_, i) => i !== index))
  }

  const clearAll = () => {
    setStagedFiles([])
    setFolderName('')
    setError('')
  }

  const handleFileInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files.length > 0) {
      const raw = Array.from(e.target.files).map(f => ({ file: f }))
      addFilesToStaging(raw, 'zip')
    }
    e.target.value = ''
  }

  const handleFolderInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files.length > 0) {
      const raw = Array.from(e.target.files).map(f => ({
        file: f,
        relativePath: (f as any).webkitRelativePath || f.name,
      }))
      addFilesToStaging(raw, 'folder')
    }
    e.target.value = ''
  }

  const handleAnalyze = async () => {
    if (stagedFiles.length === 0) {
      setError(uploadMode === 'zip' ? 'Please select a ZIP archive.' : 'Please select a project folder.')
      return
    }

    setUploading(true)
    setError('')
    setUploadProgress(0)

    try {
      const rawFiles = stagedFiles.map(s => s.file)
      const relPaths = stagedFiles.map(s => s.relativePath)

      await uploadRepository(projectId, rawFiles, setUploadProgress, relPaths)
      onComplete()
    } catch (e: any) {
      setError(e.response?.data?.detail || e.message || 'Upload failed. Please try again.')
      setUploading(false)
    }
  }

  const totalSize = stagedFiles.reduce((acc, f) => acc + f.size, 0)

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
      <div className="card w-full max-w-2xl max-h-[90vh] flex flex-col p-6 animate-fade-in overflow-hidden">
        {/* Modal Header */}
        <div className="flex items-center justify-between pb-4 border-b border-surface-800">
          <div>
            <h2 className="text-xl font-bold text-slate-100">Upload Project Repository</h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Select a project folder or ZIP archive for automated reverse engineering
            </p>
          </div>
          {!uploading && (
            <button onClick={onClose} className="p-1 rounded-md text-slate-400 hover:text-slate-200 hover:bg-surface-800 transition-colors">
              <X size={18} />
            </button>
          )}
        </div>

        {/* Upload Mode Tabs: ONLY ZIP Archive and Project Upload */}
        {!uploading && (
          <div className="flex border-b border-surface-800 pt-3 gap-2">
            {[
              { id: 'zip', label: 'ZIP Archive', icon: <FileArchive size={14} /> },
              { id: 'folder', label: 'Project Upload', icon: <FolderOpen size={14} /> },
            ].map(tab => (
              <button
                key={tab.id}
                onClick={() => {
                  setUploadMode(tab.id as UploadMode)
                  setStagedFiles([])
                  setFolderName('')
                  setError('')
                }}
                className={`flex items-center gap-2 px-4 py-2.5 text-xs font-semibold border-b-2 transition-all -mb-px ${
                  uploadMode === tab.id
                    ? 'border-brand-500 text-brand-400 bg-brand-500/5'
                    : 'border-transparent text-slate-400 hover:text-slate-300'
                }`}
              >
                {tab.icon}
                {tab.label}
              </button>
            ))}
          </div>
        )}

        {/* Modal Body */}
        <div className="flex-1 overflow-y-auto py-4 space-y-4">
          {!uploading ? (
            <>
              {/* Drop / Selection Zone */}
              <div
                onClick={() => {
                  if (uploadMode === 'zip') {
                    fileInputRef.current?.click()
                  } else {
                    folderInputRef.current?.click()
                  }
                }}
                onDragOver={(e) => { e.preventDefault(); e.stopPropagation() }}
                onDrop={handleDrop}
                className="border-2 border-dashed rounded-xl p-6 text-center cursor-pointer transition-all border-surface-700 hover:border-brand-500/60 bg-surface-900/40 hover:bg-surface-900/70 group"
              >
                <div className="flex flex-col items-center gap-2.5">
                  <div className="w-14 h-14 rounded-2xl bg-surface-800 border border-surface-700 flex items-center justify-center text-brand-400 group-hover:scale-105 transition-transform">
                    {uploadMode === 'zip' ? <FileArchive size={28} /> : <FolderOpen size={28} />}
                  </div>

                  <div>
                    <p className="text-sm font-semibold text-slate-200">
                      {uploadMode === 'zip'
                        ? 'Click to browse or drag & drop a ZIP archive'
                        : 'Click to choose or drag & drop a Project Folder'}
                    </p>
                    <p className="text-xs text-slate-400 mt-1">
                      {uploadMode === 'zip'
                        ? 'Accepts .zip archives containing project source code'
                        : 'Select an entire project directory with source files'}
                    </p>
                    <p className="text-[11px] text-slate-500 mt-0.5">
                      Supported: Python, Java, JavaScript, TypeScript, C, C++, Ada, VHDL
                    </p>
                  </div>

                  {/* Explicit action button */}
                  <div className="mt-2">
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation()
                        if (uploadMode === 'zip') {
                          fileInputRef.current?.click()
                        } else {
                          folderInputRef.current?.click()
                        }
                      }}
                      className="btn-secondary text-xs px-4 py-1.5 shadow-sm"
                    >
                      {uploadMode === 'zip' ? 'Browse ZIP File' : 'Choose Project Folder'}
                    </button>
                  </div>
                </div>
              </div>

              {/* Hidden native inputs */}
              <input
                ref={fileInputRef}
                type="file"
                accept=".zip"
                onChange={handleFileInputChange}
                className="hidden"
              />
              <input
                ref={folderInputRef}
                type="file"
                // @ts-ignore
                webkitdirectory=""
                directory=""
                multiple
                onChange={handleFolderInputChange}
                className="hidden"
              />

              {/* Staged File Listing */}
              {stagedFiles.length > 0 && (
                <div className="space-y-2">
                  <div className="flex items-center justify-between text-xs text-slate-400">
                    <span className="font-semibold text-slate-200 flex items-center gap-2">
                      {uploadMode === 'folder' ? (
                        <>
                          <FolderOpen size={13} className="text-brand-400" />
                          <span>{folderName ? `${folderName}` : 'Project Folder'} ({stagedFiles.length} files) · {formatBytes(totalSize)}</span>
                        </>
                      ) : (
                        <>
                          <FileArchive size={13} className="text-brand-400" />
                          <span>ZIP Archive ({formatBytes(totalSize)})</span>
                        </>
                      )}
                    </span>
                    <button
                      type="button"
                      onClick={clearAll}
                      className="text-red-400 hover:text-red-300 text-xs hover:underline"
                    >
                      Clear Selection
                    </button>
                  </div>

                  <div className="max-h-48 overflow-y-auto space-y-1 rounded-lg border border-surface-800 bg-surface-950/60 p-2">
                    {stagedFiles.map((sf, idx) => (
                      <div
                        key={idx}
                        className="flex items-center justify-between px-2.5 py-1.5 rounded bg-surface-900/60 hover:bg-surface-800/60 text-xs group transition-colors"
                      >
                        <div className="flex items-center gap-2 min-w-0 flex-1 pr-2">
                          <Code2 size={13} className="text-brand-400 flex-shrink-0" />
                          <span className="font-mono text-slate-300 truncate" title={sf.relativePath}>
                            {sf.relativePath}
                          </span>
                          {sf.extension && (
                            <span className="text-[10px] px-1.5 py-0.2 bg-surface-800 text-slate-400 rounded font-mono flex-shrink-0">
                              {sf.extension}
                            </span>
                          )}
                        </div>
                        <div className="flex items-center gap-3 flex-shrink-0">
                          <span className="text-[11px] text-slate-500 font-mono">
                            {formatBytes(sf.size)}
                          </span>
                          {uploadMode === 'folder' && (
                            <button
                              type="button"
                              onClick={() => removeFile(idx)}
                              className="text-slate-500 hover:text-red-400 p-0.5 rounded transition-colors"
                              title="Remove file"
                            >
                              <X size={13} />
                            </button>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </>
          ) : (
            /* Upload Progress View */
            <div className="py-8 space-y-4 text-center">
              <div className="w-12 h-12 rounded-xl bg-brand-600/20 border border-brand-500/30 flex items-center justify-center mx-auto text-brand-400 animate-pulse">
                <Loader2 size={24} className="animate-spin" />
              </div>
              <div>
                <h3 className="text-base font-semibold text-slate-100">
                  {uploadProgress < 100 ? 'Uploading Repository...' : 'Starting Unified Analysis...'}
                </h3>
                <p className="text-xs text-slate-400 mt-1">
                  Transferring {stagedFiles.length} file(s) ({formatBytes(totalSize)}) to isolated workspace
                </p>
              </div>

              <div className="max-w-md mx-auto space-y-1 text-left">
                <div className="flex justify-between text-xs text-slate-400">
                  <span>Progress</span>
                  <span className="font-mono font-bold text-brand-400">{uploadProgress}%</span>
                </div>
                <div className="progress-bar">
                  <div className="progress-fill" style={{ width: `${uploadProgress}%` }} />
                </div>
              </div>
            </div>
          )}

          {/* Error Message */}
          {error && (
            <div className="p-3 bg-red-500/10 border border-red-500/30 rounded-lg text-red-400 text-xs flex items-start gap-2">
              <AlertCircle size={15} className="flex-shrink-0 mt-0.5" />
              <div className="flex-1">{error}</div>
            </div>
          )}
        </div>

        {/* Modal Footer */}
        <div className="flex items-center justify-end gap-3 pt-3 border-t border-surface-800">
          {!uploading && (
            <>
              <button type="button" onClick={onClose} className="btn-secondary text-xs px-4 py-2">
                Cancel
              </button>
              <button
                type="button"
                onClick={handleAnalyze}
                disabled={stagedFiles.length === 0}
                className="btn-primary text-xs px-5 py-2 flex items-center gap-1.5 disabled:opacity-50 disabled:cursor-not-allowed"
              >
                <span>Analyze Project</span>
                {stagedFiles.length > 0 && (
                  <span className="px-1.5 py-0.5 text-[10px] bg-white/20 rounded-full font-mono">
                    {stagedFiles.length}
                  </span>
                )}
                <ArrowRight size={13} />
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  )
}

function ProjectCard({ project, onOpen, onDelete }: {
  project: Project; onOpen: () => void; onDelete: () => void
}) {
  const cfg = STATUS_CONFIG[project.status] || STATUS_CONFIG.QUEUED
  const isRunning = !['COMPLETED', 'FAILED', 'PARTIAL', 'QUEUED'].includes(project.status)

  return (
    <div className="card-hover p-6 group cursor-pointer" onClick={onOpen}>
      <div className="flex items-start justify-between mb-4">
        <div className="flex-1 min-w-0">
          <h3 className="font-semibold text-slate-100 truncate pr-4">{project.name}</h3>
          {project.original_filename && (
            <p className="text-xs text-slate-500 mt-0.5 truncate">{project.original_filename}</p>
          )}
        </div>
        <div className="flex items-center gap-2">
          <span className={cfg.color + ' gap-1 flex items-center'}>
            {cfg.icon} {cfg.label}
          </span>
          <button
            onClick={(e) => { e.stopPropagation(); onDelete() }}
            className="opacity-0 group-hover:opacity-100 p-1.5 rounded-md hover:bg-red-500/20 
                       hover:text-red-400 text-slate-500 transition-all"
          >
            <Trash2 size={13} />
          </button>
        </div>
      </div>

      {/* Progress bar */}
      {isRunning && (
        <div className="mb-4">
          <div className="progress-bar">
            <div className="progress-fill" style={{ width: `${project.analysis_progress}%` }} />
          </div>
          <p className="text-xs text-slate-500 mt-1">{project.analysis_progress.toFixed(0)}% complete</p>
        </div>
      )}

      {/* Failure message if failed */}
      {project.status === 'FAILED' && project.error_message && (
        <div className="mb-3 p-2 bg-red-500/10 border border-red-500/20 rounded text-[11px] text-red-400 line-clamp-2">
          {project.error_message}
        </div>
      )}

      {/* Stats */}
      <div className="grid grid-cols-3 gap-3 mb-4">
        {[
          { icon: <Code2 size={12}/>, label: 'Files', value: project.total_files || 0 },
          { icon: <Layers size={12}/>, label: 'Classes', value: project.total_classes || 0 },
          { icon: <BarChart3 size={12}/>, label: 'Functions', value: project.total_functions || 0 },
        ].map((s) => (
          <div key={s.label} className="text-center p-2 bg-surface-900/60 rounded-lg">
            <div className="flex items-center justify-center gap-1 text-slate-400 mb-1">
              {s.icon}
              <span className="text-[10px] font-medium uppercase tracking-wide">{s.label}</span>
            </div>
            <div className="text-sm font-bold text-slate-200">{(s.value || 0).toLocaleString()}</div>
          </div>
        ))}
      </div>

      {/* Language tags */}
      <div className="flex flex-wrap gap-1.5 mb-3">
        {project.primary_language && (
          <span className="tag">{project.primary_language}</span>
        )}
        {(project.detected_frameworks || []).slice(0, 2).map(fw => (
          <span key={fw} className="tag">{fw}</span>
        ))}
      </div>

      <div className="flex items-center justify-between">
        <span className="text-xs text-slate-500">
          {new Date(project.created_at).toLocaleDateString()}
        </span>
        {project.status === 'COMPLETED' && (
          <div className="flex items-center gap-1 text-xs text-brand-400 font-medium opacity-0 group-hover:opacity-100 transition-opacity">
            Open Analysis <ChevronRight size={12} />
          </div>
        )}
      </div>
    </div>
  )
}

export default function ProjectsPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [showNew, setShowNew] = useState(false)
  const [projectName, setProjectName] = useState('')
  const [uploadProjectId, setUploadProjectId] = useState<string | null>(null)
  const [isClearing, setIsClearing] = useState(false)

  const { data, isLoading, refetch } = useQuery({
    queryKey: ['projects'],
    queryFn: () => listProjects(),
    refetchInterval: (query) => {
      const projs = query.state.data?.projects || []
      const anyRunning = projs.some(
        (p: Project) => !['COMPLETED', 'FAILED', 'PARTIAL', 'QUEUED'].includes(p.status)
      )
      return anyRunning ? 1000 : 5000
    },
  })

  const createMutation = useMutation({
    mutationFn: ({ name }: { name: string }) => createProject(name),
    onSuccess: (project: any) => {
      setProjectName('')
      setShowNew(false)
      setUploadProjectId(project.id)
      queryClient.invalidateQueries({ queryKey: ['projects'] })
    },
    onError: (err: any) => {
      alert(err.message || 'Failed to create project')
    }
  })

  const deleteMutation = useMutation({
    mutationFn: (id: string) => deleteProject(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['projects'] }),
  })

  const projects: Project[] = data?.projects || []

  const handleClearAll = async () => {
    if (projects.length === 0) return
    const msg = projects.length === 1
      ? 'Are you sure you want to delete this project and all its analysis data?'
      : `Are you sure you want to delete all ${projects.length} projects and all their analysis data? This action cannot be undone.`
    if (!confirm(msg)) {
      return
    }
    setIsClearing(true)
    try {
      await Promise.all(projects.map(p => deleteProject(p.id)))
    } catch (err) {
      console.error('Failed to delete some projects:', err)
      alert('Some projects could not be deleted.')
    } finally {
      setIsClearing(false)
      queryClient.invalidateQueries({ queryKey: ['projects'] })
    }
  }

  return (
    <div className="min-h-screen bg-surface-950">
      {/* Header */}
      <header className="border-b border-surface-800 bg-surface-950/90 backdrop-blur-xl sticky top-0 z-30">
        <div className="max-w-7xl mx-auto px-6 h-16 flex items-center justify-between">
          <div className="flex items-center gap-3 cursor-pointer" onClick={() => navigate('/')}>
            <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-brand-500 to-purple-600 
                            flex items-center justify-center shadow-glow-sm">
              <Brain size={16} className="text-white" />
            </div>
            <span className="font-bold text-slate-100">ReverseAI</span>
          </div>
          <div className="flex items-center gap-3">
            <button onClick={() => refetch()} className="btn-ghost p-2" title="Refresh projects">
              <RefreshCw size={15} />
            </button>
            {projects.length > 0 && (
              <button
                onClick={handleClearAll}
                disabled={isClearing}
                className="btn-secondary text-red-400 hover:text-red-300 hover:bg-red-500/10 border-red-500/30 flex items-center gap-1.5 text-xs py-2 px-3"
                title="Clear all projects"
              >
                {isClearing ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />}
                Clear All {projects.length > 1 ? `(${projects.length})` : ''}
              </button>
            )}
            <button
              onClick={() => setShowNew(true)}
              className="btn-primary"
            >
              <Plus size={16} /> New Analysis
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-6 py-10">
        {/* Title */}
        <div className="mb-8 flex items-center justify-between">
          <div>
            <h1 className="text-3xl font-bold text-slate-100">Projects</h1>
            <p className="text-slate-400 mt-1">
              Upload and analyze software repositories
            </p>
          </div>
          {projects.length > 1 && (
            <button
              onClick={handleClearAll}
              disabled={isClearing}
              className="text-xs text-red-400 hover:text-red-300 hover:bg-red-500/10 border border-red-500/20 px-3 py-1.5 rounded-lg flex items-center gap-1.5 transition-colors"
            >
              {isClearing ? <Loader2 size={13} className="animate-spin" /> : <Trash2 size={13} />}
              Clear All Projects ({projects.length})
            </button>
          )}
        </div>

        {/* New project form */}
        {showNew && (
          <div className="card p-6 mb-6 border-brand-600/30 animate-fade-in">
            <h3 className="font-semibold text-slate-100 mb-4">Create New Project</h3>
            <div className="flex gap-3">
              <input
                className="input flex-1"
                placeholder="Project name (e.g., Banking App Analysis)"
                value={projectName}
                onChange={(e) => setProjectName(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && projectName.trim() && createMutation.mutate({ name: projectName.trim() })}
                autoFocus
              />
              <button
                className="btn-primary"
                disabled={!projectName.trim() || createMutation.isPending}
                onClick={() => createMutation.mutate({ name: projectName.trim() })}
              >
                {createMutation.isPending ? <Loader2 size={16} className="animate-spin" /> : <ChevronRight size={16} />}
                Create
              </button>
              <button onClick={() => setShowNew(false)} className="btn-secondary">Cancel</button>
            </div>
          </div>
        )}

        {/* Projects grid */}
        {isLoading ? (
          <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-5">
            {[...Array(3)].map((_, i) => (
              <div key={i} className="card p-6 h-52 skeleton" />
            ))}
          </div>
        ) : projects.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-24 text-center">
            <div className="w-20 h-20 rounded-2xl bg-surface-800 border border-surface-700 
                            flex items-center justify-center mb-6">
              <FolderOpen size={36} className="text-slate-500" />
            </div>
            <h3 className="text-xl font-semibold text-slate-300 mb-2">No Projects Yet</h3>
            <p className="text-slate-500 mb-8 max-w-md">
              Create a new project and upload a ZIP file to start analyzing a repository.
            </p>
            <button onClick={() => setShowNew(true)} className="btn-primary">
              <Plus size={16} /> Create Your First Project
            </button>
          </div>
        ) : (
          <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-5">
            {projects.map((project) => (
              <ProjectCard
                key={project.id}
                project={project}
                onOpen={() => {
                  if (project.status === 'QUEUED') {
                    setUploadProjectId(project.id)
                  } else {
                    navigate(`/analysis/${project.id}/dashboard`)
                  }
                }}
                onDelete={() => {
                  if (confirm('Delete this project and all its analysis data?')) {
                    deleteMutation.mutate(project.id)
                  }
                }}
              />
            ))}
          </div>
        )}
      </main>

      {/* Upload modal */}
      {uploadProjectId && (
        <UploadModal
          projectId={uploadProjectId}
          onClose={() => setUploadProjectId(null)}
          onComplete={() => {
            setUploadProjectId(null)
            queryClient.invalidateQueries({ queryKey: ['projects'] })
            navigate(`/analysis/${uploadProjectId}/dashboard`)
          }}
        />
      )}
    </div>
  )
}
