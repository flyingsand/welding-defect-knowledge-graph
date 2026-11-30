import axios from 'axios'

const api = axios.create({
  baseURL: '/api',
  timeout: 600000,
})

// ── Projects ──
export const getProjects = () => api.get('/projects')
export const createProject = (data: any) => api.post('/projects', data)
export const getProject = (id: string) => api.get(`/projects/${id}`)
export const updateProject = (id: string, data: any) => api.put(`/projects/${id}`, data)
export const deleteProject = (id: string) => api.delete(`/projects/${id}`)
export const getSignalSourceFiles = (id: string) =>
  api.get(`/projects/${id}/signal-source-files`)
export const getCheckerTodos = (id: string) =>
  api.get(`/projects/${id}/checker-todos`)
export const deleteCheckerTodo = (id: string, todoId: string) =>
  api.delete(`/projects/${id}/checker-todos/${encodeURIComponent(todoId)}`)

// ── Upload ──
export const uploadFile = (projectId: string, formData: FormData) =>
  api.post(`/projects/${projectId}/upload`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })

export const confirmUpload = (projectId: string, uploadId: string, graphData: any) =>
  api.post(`/projects/${projectId}/uploads/${uploadId}/confirm`, { graph_data: graphData })

export const getUploads = (projectId: string) =>
  api.get(`/projects/${projectId}/uploads`)

// ── Graph ──
export const getGraph = (projectId: string) =>
  api.get(`/projects/${projectId}/graph`)

export const createGraphNode = (projectId: string, data: any) =>
  api.post(`/projects/${projectId}/graph/nodes`, data)

export const updateGraphNode = (projectId: string, nodeId: string, data: any) =>
  api.put(`/projects/${projectId}/graph/nodes/${encodeURIComponent(nodeId)}`, data)

export const deleteGraphNode = (projectId: string, nodeId: string) =>
  api.delete(`/projects/${projectId}/graph/nodes/${encodeURIComponent(nodeId)}`)

export const createGraphRelationship = (projectId: string, data: any) =>
  api.post(`/projects/${projectId}/graph/relationships`, data)

export const updateGraphRelationship = (projectId: string, data: any) =>
  api.put(`/projects/${projectId}/graph/relationships`, data)

export const deleteGraphRelationship = (projectId: string, data: any) =>
  api.delete(`/projects/${projectId}/graph/relationships`, { data })

export const clearGraph = (projectId: string) =>
  api.post(`/projects/${projectId}/graph/clear`)

export const mergeGraph = (projectId: string) =>
  api.post(`/projects/${projectId}/graph/merge`)

export const previewMergeGraphWithLlm = (projectId: string, data: any) =>
  api.post(`/projects/${projectId}/graph/merge/llm/preview`, data)

export const confirmMergeGraphWithLlm = (projectId: string, reviewId: string, groups: any[]) =>
  api.post(`/projects/${projectId}/graph/merge/llm/${reviewId}/confirm`, { groups })

export const initWeldingDemo = () =>
  api.post('/demo/welding')

export const initInteractiveDemo = () => api.post('/demo/interactive')
export const getInteractiveCatalog = () => api.get('/demo/interactive/catalog')
export const runInteractiveDemo = (data: { run_id: string; input: Record<string, any> }) =>
  api.post('/demo/interactive/run', data)
export const getInteractiveState = () => api.get('/demo/interactive/state')
export const resetInteractiveState = (runId?: string) =>
  api.post('/demo/interactive/reset', { run_id: runId })

export const getProjectCheckerCatalog = (projectId: string) =>
  api.get(`/projects/${projectId}/checker/catalog`)
export const runProjectCheckers = (projectId: string, data: { run_id: string; input: Record<string, any> }) =>
  api.post(`/projects/${projectId}/checker/run`, data)
export const getProjectCheckerState = (projectId: string) =>
  api.get(`/projects/${projectId}/checker/state`)
export const resetProjectCheckers = (projectId: string, runId?: string) =>
  api.post(`/projects/${projectId}/checker/reset`, { run_id: runId })

// ── Diagnostic MVP ──
export const getDiagnosisCapabilities = () => api.get('/diagnosis/capabilities')
export const createDiagnosisSession = (projectId: string, data: any) =>
  api.post(`/projects/${projectId}/diagnosis/sessions`, data)
export const getDiagnosisSession = (projectId: string, sessionId: string) =>
  api.get(`/projects/${projectId}/diagnosis/sessions/${encodeURIComponent(sessionId)}`)
export const submitDiagnosisFrame = (projectId: string, sessionId: string, data: any) =>
  api.post(`/projects/${projectId}/diagnosis/sessions/${encodeURIComponent(sessionId)}/frames`, data)
export const closeDiagnosisSession = (projectId: string, sessionId: string) =>
  api.delete(`/projects/${projectId}/diagnosis/sessions/${encodeURIComponent(sessionId)}`)
export const inferMultimodalSample = (projectId: string, data: FormData) =>
  api.post(`/projects/${projectId}/diagnosis/infer`, data, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 300000,
  })
export const prepareContinuousDiagnosis = (projectId: string, data: FormData) =>
  api.post(`/projects/${projectId}/diagnosis/continuous/prepare`, data, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 300000,
  })
export const inferContinuousFrame = (
  projectId: string,
  continuousSessionId: string,
  data: FormData,
) => api.post(
  `/projects/${projectId}/diagnosis/continuous/${encodeURIComponent(continuousSessionId)}/infer`,
  data,
  { headers: { 'Content-Type': 'multipart/form-data' }, timeout: 300000 },
)
export const closeContinuousDiagnosis = (projectId: string, continuousSessionId: string) =>
  api.delete(
    `/projects/${projectId}/diagnosis/continuous/${encodeURIComponent(continuousSessionId)}`,
  )

export const loadWeldingDemo = (projectId: string) =>
  api.post(`/projects/${projectId}/demo/welding`)

export const loadMergeDemo = (projectId: string) =>
  api.post(`/projects/${projectId}/demo/merge`)

// ── Stats ──
export const getStats = (projectId: string) =>
  api.get(`/projects/${projectId}/stats`)

// ── Health ──
export const getHealth = () => api.get('/health')

export default api
