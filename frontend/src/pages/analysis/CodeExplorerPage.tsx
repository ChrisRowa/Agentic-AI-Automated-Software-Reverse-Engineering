import React, { useState, useEffect } from 'react'
import { useOutletContext, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Code2, ChevronRight, Loader2, FileCode, Search } from 'lucide-react'
import { getFiles, getFileContent } from '../../api/client'
import type { Project } from '../../store/appStore'
import SyntaxHighlighter from 'react-syntax-highlighter'
import { atomOneDark } from 'react-syntax-highlighter/dist/esm/styles/hljs'

const LANG_MAP: Record<string, string> = {
  Python: 'python', JavaScript: 'javascript', TypeScript: 'typescript',
  Java: 'java', 'C#': 'csharp', Go: 'go', Rust: 'rust', CSS: 'css', HTML: 'html',
}

export default function CodeExplorerPage() {
  const project = useOutletContext<Project>()
  const [searchParams] = useSearchParams()
  const [selectedFileId, setSelectedFileId] = useState<string | null>(null)
  const [search, setSearch] = useState('')

  const fileParam = searchParams.get('file')
  const lineParam = searchParams.get('line')

  const { data: files = [] } = useQuery({
    queryKey: ['files', project.id],
    queryFn: () => getFiles(project.id, { limit: 500 }),
    enabled: ['COMPLETED', 'PARTIAL'].includes(project.status),
  })

  // Auto-select file if specified in query params (e.g. from Call Graph)
  useEffect(() => {
    if (fileParam && Array.isArray(files) && files.length > 0) {
      const normTarget = fileParam.replace(/\\/g, '/').toLowerCase()
      const targetBase = normTarget.split('/').pop() || ''
      const match = files.find((f: any) => {
        const normPath = (f.relative_path || '').replace(/\\/g, '/').toLowerCase()
        const fileBase = normPath.split('/').pop() || ''
        return (
          normPath === normTarget ||
          normPath.endsWith('/' + normTarget) ||
          normTarget.endsWith('/' + normPath) ||
          (targetBase && fileBase === targetBase)
        )
      })
      if (match) {
        setSelectedFileId(match.id)
      }
    }
  }, [fileParam, files])

  const { data: fileContent, isLoading: contentLoading } = useQuery({
    queryKey: ['file-content', project.id, selectedFileId],
    queryFn: () => getFileContent(project.id, selectedFileId!),
    enabled: !!selectedFileId,
  })

  // Auto-scroll to target line if specified
  useEffect(() => {
    if (lineParam && fileContent) {
      const timer = setTimeout(() => {
        const el = document.getElementById('target-code-line')
        if (el) {
          el.scrollIntoView({ behavior: 'smooth', block: 'center' })
        }
      }, 120)
      return () => clearTimeout(timer)
    }
  }, [lineParam, fileContent])

  const filtered = files.filter((f: any) =>
    !search || f.relative_path.toLowerCase().includes(search.toLowerCase())
  )

  return (
    <div className="animate-fade-in">
      <h1 className="text-2xl font-bold text-slate-100 flex items-center gap-2 mb-4">
        <Code2 size={22} className="text-brand-400" />
        Code Explorer
      </h1>

      <div className="grid grid-cols-12 gap-4 h-[calc(100vh-12rem)]">
        {/* File tree */}
        <div className="col-span-4 card flex flex-col overflow-hidden">
          <div className="p-3 border-b border-surface-700/50">
            <div className="relative">
              <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" />
              <input
                className="input w-full pl-9 text-xs"
                placeholder="Search files..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
          </div>
          <div className="flex-1 overflow-y-auto p-2 no-scrollbar">
            {filtered.map((f: any) => (
              <button
                key={f.id}
                onClick={() => setSelectedFileId(f.id)}
                className={`w-full text-left px-3 py-2 rounded-lg mb-0.5 text-xs transition-colors
                  ${selectedFileId === f.id
                    ? 'bg-brand-600/20 text-brand-300 border border-brand-600/30'
                    : 'text-slate-400 hover:bg-surface-700/50 hover:text-slate-200'}`}
              >
                <div className="flex items-center gap-2">
                  <FileCode size={12} className="flex-shrink-0 text-slate-500" />
                  <span className="truncate font-mono">{f.relative_path}</span>
                </div>
                {f.language && (
                  <div className="ml-5 mt-0.5 text-[10px] text-slate-500">{f.language} · {f.lines_of_code} lines</div>
                )}
              </button>
            ))}
          </div>
        </div>

        {/* Code viewer */}
        <div className="col-span-8 card overflow-hidden flex flex-col">
          {!selectedFileId ? (
            <div className="flex-1 flex items-center justify-center text-slate-500">
              <div className="text-center">
                <FileCode size={32} className="mx-auto mb-2 text-slate-600" />
                <p className="text-sm">Select a file to view its source</p>
              </div>
            </div>
          ) : contentLoading ? (
            <div className="flex-1 flex items-center justify-center">
              <Loader2 size={20} className="animate-spin text-brand-400" />
            </div>
          ) : fileContent ? (
            <div className="flex flex-col h-full overflow-hidden">
              <div className="px-4 py-2 border-b border-surface-700/50 flex items-center justify-between bg-surface-900/60">
                <div className="flex items-center gap-2 overflow-hidden">
                  <FileCode size={14} className="text-brand-400 flex-shrink-0" />
                  <span className="text-xs font-mono text-slate-200 truncate">{fileContent.relative_path}</span>
                  {lineParam && (
                    <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-brand-500/20 text-brand-300 border border-brand-500/30 flex-shrink-0">
                      Line {lineParam}
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-2 flex-shrink-0">
                  <span className="tag text-[10px]">{fileContent.language}</span>
                  <span className="text-xs text-slate-500">{fileContent.lines} lines</span>
                </div>
              </div>
              <div className="flex-1 overflow-auto">
                <SyntaxHighlighter
                  language={LANG_MAP[fileContent.language] || 'text'}
                  style={atomOneDark}
                  showLineNumbers
                  wrapLines={true}
                  lineProps={(lineNumber: number) => {
                    const isTarget = !!lineParam && lineNumber === parseInt(lineParam, 10)
                    return {
                      id: isTarget ? 'target-code-line' : undefined,
                      style: {
                        display: 'block',
                        backgroundColor: isTarget ? 'rgba(99, 102, 241, 0.25)' : undefined,
                        borderLeft: isTarget ? '3px solid #818cf8' : '3px solid transparent',
                        paddingLeft: '6px',
                      },
                    }
                  }}
                  lineNumberStyle={{ color: '#475569', fontSize: '11px', minWidth: '2.5em' }}
                  customStyle={{ background: '#0f172a', margin: 0, fontSize: '12px', minHeight: '100%' }}
                >
                  {fileContent.content}
                </SyntaxHighlighter>
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  )
}
