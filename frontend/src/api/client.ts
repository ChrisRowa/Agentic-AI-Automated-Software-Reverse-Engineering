import axios from 'axios'

const API_BASE = import.meta.env.VITE_API_URL || (
  typeof window !== 'undefined' && window.location.port === '5173'
    ? '/api/v1'
    : 'http://127.0.0.1:8000/api/v1'
)

export const api = axios.create({
  baseURL: API_BASE,
  headers: { 'Content-Type': 'application/json' },
  timeout: 60000,
})

api.interceptors.response.use(
  (res) => res,
  (err) => {
    const message = err.response?.data?.detail || err.message || 'Unknown error'
    return Promise.reject(new Error(message))
  }
)

// Clean up any obsolete mock storage from previous versions
if (typeof window !== 'undefined') {
  try {
    localStorage.removeItem('reverse_ai_local_projects')
  } catch (e) {}
}

// ─── Projects ─────────────────────────────────────────────────────────────

export const createProject = async (name: string, description?: string) => {
  const r = await api.post('/projects', { name, description })
  return r.data
}

export const listProjects = async (skip = 0, limit = 20) => {
  const r = await api.get('/projects', { params: { skip, limit } })
  return r.data
}

export const getProject = async (id: string) => {
  const r = await api.get(`/projects/${id}`)
  return r.data
}

export const deleteProject = async (id: string) => {
  const r = await api.delete(`/projects/${id}`)
  return r.data
}

// ─── Upload (ZIP, Files, or Folder) ───────────────────────────────────────

export const uploadRepository = async (
  projectId: string,
  input: File | File[],
  onProgress?: (pct: number) => void,
  relativePaths?: string[]
) => {
  const formData = new FormData()

  if (Array.isArray(input)) {
    if (input.length === 1 && input[0].name.toLowerCase().endsWith('.zip')) {
      formData.append('file', input[0])
    } else {
      input.forEach((f, idx) => {
        formData.append('files', f)
        const rel = relativePaths?.[idx] || (f as any).webkitRelativePath || f.name
        formData.append('paths', rel)
      })
    }
  } else {
    if (input.name.toLowerCase().endsWith('.zip')) {
      formData.append('file', input)
    } else {
      formData.append('files', input)
      const rel = (input as any).webkitRelativePath || input.name
      formData.append('paths', rel)
    }
  }

  const r = await api.post(`/projects/${projectId}/upload`, formData, {
    headers: { 'Content-Type': undefined },
    onUploadProgress: (e) => {
      if (onProgress && e.total) {
        onProgress(Math.round((e.loaded / e.total) * 100))
      }
    },
  })
  return r.data
}

// ─── Analysis & Status ────────────────────────────────────────────────────

export const getStatus = async (id: string) => {
  const r = await api.get(`/projects/${id}/status`)
  return r.data
}

export const getOverview = async (id: string) => {
  const r = await api.get(`/projects/${id}/overview`)
  return r.data
}

// ─── Files ───────────────────────────────────────────────────────────────

export const getFiles = async (id: string, params?: Record<string, unknown>) => {
  const r = await api.get(`/projects/${id}/files`, { params })
  return r.data
}

export const getFileContent = async (projectId: string, fileId: string) => {
  const r = await api.get(`/projects/${projectId}/files/${fileId}/content`)
  return r.data
}

// ─── Graphs ──────────────────────────────────────────────────────────────

export const getGraph = async (id: string, params?: Record<string, unknown>) => {
  const r = await api.get(`/projects/${id}/graph`, { params })
  return r.data
}

export const getGraphNode = async (id: string, nodeId: string) => {
  const r = await api.get(`/projects/${id}/graph/nodes/${encodeURIComponent(nodeId)}`)
  return r.data
}

export const getGraphNeighborhood = async (id: string, nodeId: string, depth = 1, types?: string) => {
  const r = await api.get(`/projects/${id}/graph/neighborhood`, {
    params: { node_id: nodeId, depth, types },
  })
  return r.data
}

export const searchGraph = async (id: string, q: string, params?: Record<string, unknown>) => {
  const r = await api.get(`/projects/${id}/graph/search`, {
    params: { q, ...params },
  })
  return r.data
}

export const getUnresolvedCalls = async (id: string) => {
  const r = await api.get(`/projects/${id}/graph/unresolved`)
  return r.data
}

export const validateGraph = async (id: string) => {
  const r = await api.get(`/projects/${id}/graph/validate`)
  return r.data
}

export const getCallGraph = async (id: string, params?: Record<string, unknown>) => {
  const r = await api.get(`/projects/${id}/call-graph`, { params })
  return r.data
}

export const getDependencies = async (id: string) => {
  const r = await api.get(`/projects/${id}/dependencies`)
  return r.data
}

// ─── AI Features ─────────────────────────────────────────────────────────

export const askQuestion = async (id: string, question: string, contextLimit = 10) => {
  const r = await api.post(`/projects/${id}/ask`, { question, context_limit: contextLimit })
  return r.data
}

export const createSlice = async (id: string, criterion: string, sliceType = 'forward') => {
  const r = await api.post(`/projects/${id}/slice`, { criterion, slice_type: sliceType })
  return r.data
}

export const createTrace = async (id: string, source: string, sourceType = 'code', direction = 'forward') => {
  const r = await api.post(`/projects/${id}/trace`, { source, source_type: sourceType, direction })
  return r.data
}

export const impactAnalysis = async (id: string, entity: string, entityType = 'function') => {
  const r = await api.post(`/projects/${id}/impact-analysis`, { entity, entity_type: entityType })
  return r.data
}

// ─── Generation ──────────────────────────────────────────────────────────

export const generateUML = async (id: string, diagramType: string, scope?: string) => {
  const r = await api.post(`/projects/${id}/uml`, { diagram_type: diagramType, scope })
  return r.data
}

export const generateDocs = async (id: string, docType: string, scope?: string) => {
  const r = await api.post(`/projects/${id}/documentation`, { doc_type: docType, scope })
  return r.data
}

export const getReport = async (id: string, format = 'json') => {
  const r = await api.get(`/projects/${id}/report`, { params: { format } })
  return r.data
}

// ─── Verification ─────────────────────────────────────────────────────────

export const getEvidence = async (id: string) => {
  const r = await api.get(`/projects/${id}/evidence`)
  return r.data
}

export const getVerification = async (id: string) => {
  const r = await api.get(`/projects/${id}/verification`)
  return r.data
}

// ─── Security & Coding Standards ──────────────────────────────────────────

export const getSecurityAnalysis = async (projectId: string) => {
  const r = await api.get(`/projects/${projectId}/security`)
  return r.data
}

export const getCodingStandards = async (projectId: string, language?: string) => {
  const params = language ? { language } : {}
  const r = await api.get(`/projects/${projectId}/coding-standards`, { params })
  return r.data
}

export const getVerificationReport = async (
  projectId: string,
  params?: { profile?: string; language?: string; category?: string }
) => {
  const r = await api.get(`/projects/${projectId}/verification-report`, { params })
  return r.data
}

export const getDependenciesList = async (projectId: string) => {
  const r = await api.get(`/projects/${projectId}/dependencies-list`)
  return r.data
}

export const getApiEndpoints = async (projectId: string) => {
  const r = await api.get(`/projects/${projectId}/apis`)
  return r.data
}

// ─── Health ───────────────────────────────────────────────────────────────

export const healthCheck = async () => {
  const r = await api.get('/health')
  return r.data
}

// ─── Phase 5: Code Explorer & SysML ───────────────────────────────────────

export const getFileTree = async (projectId: string) => {
  const r = await api.get(`/projects/${projectId}/file-tree`)
  return r.data
}

export const getFileSymbols = async (projectId: string, fileId: string) => {
  const r = await api.get(`/projects/${projectId}/files/${fileId}/symbols`)
  return r.data
}

export const getSymbolContext = async (projectId: string, symbolId: string) => {
  const r = await api.get(`/projects/${projectId}/symbols/${encodeURIComponent(symbolId)}/context`)
  return r.data
}

export const getSysMLModel = async (projectId: string) => {
  const r = await api.get(`/projects/${projectId}/sysml/model`)
  return r.data
}

export const getSysMLDiagram = async (projectId: string, category: string, scope?: string) => {
  const params = scope ? { scope } : {}
  const r = await api.get(`/projects/${projectId}/sysml/diagram/${category}`, { params })
  return r.data
}

export const getSysMLValidation = async (projectId: string) => {
  const r = await api.get(`/projects/${projectId}/sysml/validate`)
  return r.data
}

export const getTraceabilityMatrix = async (projectId: string) => {
  const r = await api.get(`/projects/${projectId}/traceability/matrix`)
  return r.data
}

// ─── Import Detection & Analysis ──────────────────────────────────────────

export interface ImportRecord {
  id?: string
  source_file: string
  module_name: string
  imported_module?: string
  symbol_name?: string | null
  imported_symbol?: string | null
  import_type: string
  alias?: string | null
  line_number?: number | null
  category: 'INTERNAL' | 'EXTERNAL' | 'STANDARD_LIBRARY' | 'UNRESOLVED' | string
  dependency_category?: string
  target_file?: string | null
  resolved_target?: string | null
  is_type_only?: boolean
}

export interface ImportSummary {
  total_imports: number
  unique_modules: number
  internal_imports: number
  external_imports: number
  stdlib_imports: number
  unresolved_imports: number
  files_with_imports: number
  top_imported_modules?: Array<{ module: string; count: number }>
  language_breakdown?: Record<string, number>
}

export interface ImportGraphNode {
  id: string
  label: string
  node_type: string
  file_path?: string | null
  category?: string
  details?: Record<string, any>
}

export interface ImportGraphEdge {
  id?: string
  source: string
  target: string
  source_id?: string
  target_id?: string
  edge_type: 'IMPORTS' | 'DEPENDS_ON' | string
  relationship_type?: string
  line_number?: number | null
  symbol?: string | null
  category?: string
  symbols?: string[]
}

export interface ImportAnalysisResponse {
  project_id?: string
  status?: string
  summary: ImportSummary
  imports: ImportRecord[]
  graph?: {
    nodes: ImportGraphNode[]
    edges: ImportGraphEdge[]
  } | null
}

export const getProjectImports = async (
  projectId: string,
  params?: {
    category?: string
    import_type?: string
    file?: string
    module?: string
    limit?: number
  }
): Promise<ImportAnalysisResponse> => {
  const r = await api.get(`/projects/${projectId}/imports`, { params })
  return r.data
}

// ─── Phase 6: SDLC Modes ──────────────────────────────────────────────────

export interface SDLCModeInfo {
  id: string
  label: string
  short_desc: string
  description: string
  icon: string
  primary_focus: string[]
  primary_pages: string[]
  category_weights: Record<string, number>
}

export interface ModeKPI {
  key: string
  label: string
  value: any
  unit?: string | null
  status: 'healthy' | 'warning' | 'critical' | 'info'
  description: string
}

export interface PrioritizedFinding {
  rule_id: string
  rule_name: string
  category: string
  language: string
  original_severity: string
  original_confidence?: string
  mode?: string
  mode_priority: string
  mode_priority_score?: number
  mode_weight_score: number
  mode_priority_rank?: number
  priority_explanation?: string
  priority_factors?: Record<string, any>
  file: string
  line_start: number
  line_end?: number | null
  evidence: string
  explanation: string
  why_it_matters: string
  recommendation: string
  confidence: string
  is_misra_inspired: boolean
  tool_support: string
}

export interface ModeRecommendation {
  id: string
  recommendation_id?: string
  title: string
  mode: string
  category: string
  priority: 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW'
  reason: string
  supporting_evidence: string[]
  evidence?: string[]
  affected_files: string[]
  file_paths?: string[]
  line_numbers?: number[]
  affected_nodes: string[]
  graph_node_ids?: string[]
  finding_ids?: string[]
  actionable_next_step: string
  confidence: string
  target_page?: string | null
  limitations?: string | null
}

export interface SDLCAnalysisResponse {
  project_id: string
  mode: string
  mode_info: SDLCModeInfo
  kpis: ModeKPI[]
  summary: string
  prioritized_findings: PrioritizedFinding[]
  recommendations: ModeRecommendation[]
  recommended_workflow: string[]
  total_findings: number
  critical_findings_count: number
  high_findings_count: number
  medium_findings_count: number
  low_findings_count: number
  generated_at: string
}

export interface SDLCModesListResponse {
  current_mode: string
  modes: SDLCModeInfo[]
}

export const getSDLCModes = async (projectId: string): Promise<SDLCModesListResponse> => {
  const r = await api.get(`/projects/${projectId}/sdlc/modes`)
  return r.data
}

export const getSDLCAnalysis = async (
  projectId: string,
  mode?: string
): Promise<SDLCAnalysisResponse> => {
  const params = mode ? { mode } : {}
  const r = await api.get(`/projects/${projectId}/sdlc/analysis`, { params })
  return r.data
}

export const setProjectSDLCMode = async (
  projectId: string,
  mode: string
): Promise<{ status: string; current_mode: string }> => {
  const r = await api.post(`/projects/${projectId}/sdlc/mode`, { mode })
  return r.data
}

// ─── Phase 7: Document Generation ──────────────────────────────────────────

export interface DocumentTypeInfo {
  type_id: string
  label: string
  description: string
  sections: string[]
  supported_formats: string[]
}

export interface DocumentTypesResponse {
  document_types: DocumentTypeInfo[]
}

export interface DocumentSummary {
  id: string
  project_id: string
  document_type: string
  version: number
  title?: string
  status: string
  format: string
  requirement_count: number
  generation_status?: string
  validation_warnings?: string[]
  created_at: string
  updated_at?: string
}

export interface DocumentListResponse {
  documents: DocumentSummary[]
  total: number
}

export interface DocumentDetailResponse extends DocumentSummary {
  content?: string
  file_path?: string
  error_log?: string
  evidence_refs?: Array<{
    req_id: string
    origin: string
    files: Array<{ file: string; line_start?: number; line_end?: number }>
  }>
  generation_config?: {
    audience: string
    detail_level: string
    format: string
    include_evidence: boolean
  }
}

export interface GenerateDocumentPayload {
  document_type: string
  config?: {
    audience?: 'technical' | 'management' | 'stakeholder' | 'developer' | 'executive'
    detail_level?: 'summary' | 'standard' | 'detailed' | 'comprehensive' | 'brief'
    format?: 'markdown' | 'json' | 'docx' | 'pdf'
    include_evidence?: boolean
  }
}

export interface GenerateMultipleDocumentsPayload {
  document_types: string[]
  config?: {
    audience?: 'technical' | 'management' | 'stakeholder' | 'developer' | 'executive'
    detail_level?: 'summary' | 'standard' | 'detailed' | 'comprehensive' | 'brief'
    format?: 'markdown' | 'json' | 'docx' | 'pdf'
    include_evidence?: boolean
  }
}

export const listDocumentTypes = async (projectId: string): Promise<DocumentTypesResponse> => {
  const r = await api.get(`/projects/${projectId}/documents/types`)
  return r.data
}

export const listDocuments = async (
  projectId: string,
  docType?: string
): Promise<DocumentListResponse> => {
  const params = docType ? { doc_type: docType } : {}
  const r = await api.get(`/projects/${projectId}/documents`, { params })
  return r.data
}

export const generateDocument = async (
  projectId: string,
  payload: GenerateDocumentPayload
): Promise<DocumentSummary> => {
  const r = await api.post(`/projects/${projectId}/documents/generate`, payload)
  return r.data
}

export const generateMultipleDocuments = async (
  projectId: string,
  payload: GenerateMultipleDocumentsPayload
): Promise<{ generated: DocumentSummary[]; total: number }> => {
  const r = await api.post(`/projects/${projectId}/documents/generate-multiple`, payload)
  return r.data
}

export const getDocument = async (
  projectId: string,
  docId: string
): Promise<DocumentDetailResponse> => {
  const r = await api.get(`/projects/${projectId}/documents/${docId}`)
  return r.data
}

export const getDocumentPreview = async (
  projectId: string,
  docId: string
): Promise<{ content: string; document_type: string; version: number }> => {
  const r = await api.get(`/projects/${projectId}/documents/${docId}/preview`)
  return r.data
}

export const regenerateDocument = async (
  projectId: string,
  docId: string
): Promise<DocumentSummary> => {
  const r = await api.post(`/projects/${projectId}/documents/${docId}/regenerate`)
  return r.data
}

export const exportDocumentBlob = async (
  projectId: string,
  docId: string,
  format: 'markdown' | 'json' | 'docx' | 'pdf' = 'markdown'
): Promise<Blob> => {
  const r = await api.get(`/projects/${projectId}/documents/${docId}/export`, {
    params: { format },
    responseType: 'blob',
  })
  return r.data
}

export const deleteDocument = async (
  projectId: string,
  docId: string
): Promise<{ deleted: boolean; id: string; message: string }> => {
  const r = await api.delete(`/projects/${projectId}/documents/${docId}`)
  return r.data
}

export const clearDocuments = async (
  projectId: string
): Promise<{ deleted: boolean; project_id: string; deleted_count: number; message: string }> => {
  const r = await api.delete(`/projects/${projectId}/documents`)
  return r.data
}




