<script setup lang="ts">
import { ref, onMounted, onUnmounted, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  getProject,
  updateProject,
  getSignalSourceFiles,
  getCheckerTodos,
  deleteCheckerTodo,
  uploadFile,
  confirmUpload,
  getGraph,
  createGraphNode,
  updateGraphNode,
  deleteGraphNode,
  createGraphRelationship,
  updateGraphRelationship,
  deleteGraphRelationship,
  getUploads,
  getStats,
  clearGraph,
  mergeGraph,
  previewMergeGraphWithLlm,
  confirmMergeGraphWithLlm,
  loadWeldingDemo,
  loadMergeDemo,
  getProjectCheckerCatalog,
  runProjectCheckers,
  getProjectCheckerState,
  resetProjectCheckers,
} from '../api'
import { ElMessage, ElMessageBox } from 'element-plus'
import KnowledgeGraph from '../components/KnowledgeGraph.vue'

const route = useRoute()
const router = useRouter()
const projectId = computed(() => route.params.id as string)

const project = ref<any>({})
const graphData = ref<{ nodes: any[]; edges: any[] }>({ nodes: [], edges: [] })
const graphLabelOptions = computed(() =>
  [...new Set(graphData.value.nodes.map((node) => String(node.label || '')).filter(Boolean))].sort()
)
const relationshipTypeOptions = computed(() =>
  [...new Set(graphData.value.edges.map((edge) => String(edge.type || '')).filter(Boolean))].sort()
)
const uploads = ref<any[]>([])
type CheckerTodo = {
  id: string
  upload_id?: string
  node_id: string
  checker_key: string
  name: string
  input_field: string
  input_type: string
  outputs: string[]
  implementation_spec: string
  adapter_code_path?: string
  adapter_preview?: string
  created_at: string
}
const checkerTodos = ref<CheckerTodo[]>([])
const deletingCheckerTodoId = ref('')
const stats = ref<any>({})
const uploading = ref(false)
const demoLoading = ref(false)
const mergeLoading = ref(false)
const llmMergeLoading = ref(false)
const showMergeReviewDialog = ref(false)
const mergeReviewSubmitting = ref(false)
const mergeReviewId = ref('')
type MergeReviewNode = {
  id: string
  label: string
  name: string
  is_checker?: boolean
  accepted_signals?: string[]
  accepted_signals_reason?: string
  accepted_signals_uncertainty?: string
}
type MergeReviewGroup = { node_ids: string[]; reason: string; nodes: MergeReviewNode[] }
const mergeReviewGroups = ref<MergeReviewGroup[]>([])
const mergeDemoLoading = ref(false)
const loadingGraph = ref(false)
const selectedNode = ref<any>(null)
const selectedEdge = ref<any>(null)
const showNodeDialog = ref(false)
const showRelationshipDialog = ref(false)
const graphCrudSubmitting = ref(false)
type PropertyType = 'string' | 'number' | 'boolean' | 'string_list'
type PropertyRow = { key: string; value: string | number | boolean; type: PropertyType }
const nodeForm = ref({ id: '', name: '', label: '', properties: [] as PropertyRow[] })
const relationshipForm = ref({ source: '', target: '', type: '', properties: [] as PropertyRow[] })
const originalRelationship = ref<any>(null)
const activeTab = ref('graph')
const schemaDefEdit = ref('')
const signalCodePath = ref('')
const signalPathSaving = ref(false)
const showSignalFileDialog = ref(false)
const signalFilesLoading = ref(false)
const signalSourceFiles = ref<string[]>([])
const selectedSignalSourceFile = ref('')
const showSchemaDialog = ref(false)
const showReviewDialog = ref(false)
const reviewSubmitting = ref(false)
const reviewUploadId = ref('')
const reviewFilename = ref('')
const reviewGraph = ref<{ nodes: any[]; edges: any[] }>({ nodes: [], edges: [] })
const reviewSignalDiagnostics = ref<{ node_id: string; message: string; unknown_keys?: string[] }[]>([])
const reviewSignalSuggestions = ref<{ node_id: string; node_name: string; signal_key: string; checker_key: string; status: string }[]>([])
const showCheckerDrawer = ref(false)
const checkerRunning = ref(false)
const checkerRunId = ref(crypto.randomUUID())
const checkerInputText = ref('{}')
const checkerRuntimeState = ref<any>(null)
const checkerCatalog = ref<{ checkers: any[]; signals: string[]; samples: any[] }>({ checkers: [], signals: [], samples: [] })
const selectedCheckerSample = ref<number | null>(null)
const checkerFlowPlaying = ref(false)
const checkerFlowCursor = ref(0)
let checkerFlowTimer: number | null = null

// Upload form
const uploadSchemaDef = ref('')
const llmApiKey = ref(localStorage.getItem('welding_kg_llm_api_key') || '')
const llmBaseUrl = ref(localStorage.getItem('welding_kg_llm_base_url') || 'https://api.deepseek.com')
const storedLlmModel = localStorage.getItem('welding_kg_llm_model')
const initialLlmModel = !storedLlmModel || storedLlmModel === 'deepseek-chat'
  ? 'deepseek-v4-flash'
  : storedLlmModel
const llmModel = ref(initialLlmModel)
if (storedLlmModel === 'deepseek-chat') {
  localStorage.setItem('welding_kg_llm_model', initialLlmModel)
}

function appendLlmConfig(formData: FormData) {
  if (llmApiKey.value.trim()) {
    formData.append('llm_api_key', llmApiKey.value.trim())
  }
  if (llmBaseUrl.value.trim()) {
    formData.append('llm_base_url', llmBaseUrl.value.trim())
  }
  if (llmModel.value.trim()) {
    formData.append('llm_model', llmModel.value.trim())
  }
}

function getLlmConfigPayload() {
  const payload: Record<string, string> = {}
  if (llmApiKey.value.trim()) {
    payload.llm_api_key = llmApiKey.value.trim()
  }
  if (llmBaseUrl.value.trim()) {
    payload.llm_base_url = llmBaseUrl.value.trim()
  }
  if (llmModel.value.trim()) {
    payload.llm_model = llmModel.value.trim()
  }
  return payload
}

function saveLlmConfig() {
  localStorage.setItem('welding_kg_llm_api_key', llmApiKey.value.trim())
  localStorage.setItem('welding_kg_llm_base_url', llmBaseUrl.value.trim())
  localStorage.setItem('welding_kg_llm_model', llmModel.value.trim())
  ElMessage.success('AI 接口配置已保存')
}

function clearLlmConfig() {
  llmApiKey.value = ''
  llmBaseUrl.value = 'https://api.deepseek.com'
  llmModel.value = 'deepseek-v4-flash'
  localStorage.removeItem('welding_kg_llm_api_key')
  localStorage.setItem('welding_kg_llm_base_url', llmBaseUrl.value)
  localStorage.setItem('welding_kg_llm_model', llmModel.value)
  ElMessage.success('AI 接口配置已清空')
}

async function loadAll() {
  loadingGraph.value = true
  try {
    const [pRes, gRes, uRes, sRes, tRes] = await Promise.all([
      getProject(projectId.value),
      getGraph(projectId.value),
      getUploads(projectId.value),
      getStats(projectId.value),
      getCheckerTodos(projectId.value),
    ])
    project.value = pRes.data
    graphData.value = gRes.data
    uploads.value = uRes.data
    stats.value = sRes.data
    checkerTodos.value = tRes.data.todos || []
    schemaDefEdit.value = project.value.schema_def || ''
    signalCodePath.value = project.value.signal_code_path || ''
  } catch (e) {
    ElMessage.error('加载项目数据失败')
  } finally {
    loadingGraph.value = false
  }
}

async function removeCheckerTodo(todo: CheckerTodo) {
  try {
    await ElMessageBox.confirm(
      `确定删除待实现 Checker“${todo.name}”吗？此操作只删除 TODO 记录。`,
      '删除 Checker TODO',
      { type: 'warning' }
    )
    deletingCheckerTodoId.value = todo.id
    await deleteCheckerTodo(projectId.value, todo.id)
    checkerTodos.value = checkerTodos.value.filter((item) => item.id !== todo.id)
    ElMessage.success('Checker TODO 已删除')
  } catch (e: any) {
    if (e !== 'cancel' && e !== 'close') {
      ElMessage.error('删除 Checker TODO 失败：' + (e.response?.data?.error || e.message))
    }
  } finally {
    deletingCheckerTodoId.value = ''
  }
}

async function handleUpload(options: any) {
  uploading.value = true
  const formData = new FormData()
  formData.append('file', options.file)
  if (uploadSchemaDef.value.trim()) {
    formData.append('schema_def', uploadSchemaDef.value)
  }
  appendLlmConfig(formData)
  try {
    const res = await uploadFile(projectId.value, formData)
    if (res.data.node_count === 0 && res.data.edge_count === 0) {
      ElMessage.warning('AI 未抽取到有效实体关系，请检查文件内容或图谱定义')
    } else {
      reviewUploadId.value = res.data.upload_id
      reviewFilename.value = res.data.filename
      reviewGraph.value = {
        nodes: [...res.data.graph_data.nodes],
        edges: [...res.data.graph_data.edges],
      }
      reviewSignalDiagnostics.value = res.data.graph_data.signal_diagnostics || []
      reviewSignalSuggestions.value = res.data.graph_data.signal_suggestions || []
      showReviewDialog.value = true
    }
    await loadAll()
  } catch (e: any) {
    ElMessage.error('文件解析失败：' + (e.response?.data?.error || e.message))
  } finally {
    uploading.value = false
  }
}

function removeReviewNode(nodeId: string) {
  reviewGraph.value.nodes = reviewGraph.value.nodes.filter((node) => node.id !== nodeId)
  reviewGraph.value.edges = reviewGraph.value.edges.filter(
    (edge) => edge.source !== nodeId && edge.target !== nodeId
  )
}

function removeReviewEdge(index: number) {
  reviewGraph.value.edges.splice(index, 1)
}

function reviewNodeName(nodeId: string) {
  return reviewGraph.value.nodes.find((node) => node.id === nodeId)?.name || nodeId
}

async function handleConfirmReview() {
  reviewSubmitting.value = true
  try {
    const res = await confirmUpload(projectId.value, reviewUploadId.value, reviewGraph.value)
    showReviewDialog.value = false
    const adapterResults = res.data.adapter_results || []
    const adapterWritten = adapterResults.filter((item: any) => item.status === 'implementation_required').length
    const adapterFailed = adapterResults.filter((item: any) => item.status === 'write_failed').length
    const adapterText = adapterResults.length
      ? `；Adapter ${adapterWritten} 个已生成、${adapterFailed} 个失败`
      : ''
    ElMessage.success(`审核完成：已添加 ${res.data.node_count} 个实体、${res.data.edge_count} 条关系${adapterText}`)
    if (adapterWritten) ElMessage.warning('生成的 Checker 仍需按功能说明补齐实现，并重启后端后生效')
    if (adapterFailed) {
      const firstError = adapterResults.find((item: any) => item.status === 'write_failed')?.error
      ElMessage.error(`Adapter 写入失败，Checker 节点已保留${firstError ? `：${firstError}` : ''}`)
    }
    await loadAll()
  } catch (e: any) {
    ElMessage.error('提交审核结果失败：' + (e.response?.data?.error || e.message))
  } finally {
    reviewSubmitting.value = false
  }
}

async function handleClearGraph() {
  try {
    await ElMessageBox.confirm('确定要清空所有图谱数据吗？此操作不可恢复。', '确认清空', {
      type: 'warning',
    })
    await clearGraph(projectId.value)
    ElMessage.success('图谱数据已清空')
    loadAll()
  } catch (e) {
    // cancelled
  }
}

async function handleMergeGraph() {
  mergeLoading.value = true
  try {
    await ElMessageBox.confirm(
      '确定要合并当前图谱中的重复节点吗？此操作会重写当前图谱结构，但不会删除项目和上传历史。',
      '确认合并',
      { type: 'warning' }
    )
    const res = await mergeGraph(projectId.value)
    ElMessage.success(
      `合并完成：节点 ${res.data.before_node_count} -> ${res.data.after_node_count}，关系 ${res.data.before_edge_count} -> ${res.data.after_edge_count}`
    )
    await loadAll()
  } catch (e: any) {
    if (e !== 'cancel' && e !== 'close') {
      ElMessage.error('合并重复节点失败：' + (e.response?.data?.error || e.message))
    }
  } finally {
    mergeLoading.value = false
  }
}

async function handleMergeGraphWithLlm() {
  llmMergeLoading.value = true
  try {
    const res = await previewMergeGraphWithLlm(projectId.value, getLlmConfigPayload())
    mergeReviewId.value = res.data.review_id
    mergeReviewGroups.value = res.data.groups
    if (res.data.skipped_group_count) {
      ElMessage.warning(`已跳过 ${res.data.skipped_group_count} 个不安全的 AI 合并建议`)
    }
    if (mergeReviewGroups.value.length === 0) {
      ElMessage.info('AI 未发现可安全合并的节点')
    } else {
      showMergeReviewDialog.value = true
    }
  } catch (e: any) {
    if (e !== 'cancel' && e !== 'close') {
      ElMessage.error('AI 融合节点失败：' + (e.response?.data?.error || e.message))
    }
  } finally {
    llmMergeLoading.value = false
  }
}

function removeMergeReviewGroup(index: number) {
  mergeReviewGroups.value.splice(index, 1)
}

function removeMergeReviewNode(groupIndex: number, nodeId: string) {
  const group = mergeReviewGroups.value[groupIndex]
  if (!group) return
  group.node_ids = group.node_ids.filter((id) => id !== nodeId)
  group.nodes = group.nodes.filter((node) => node.id !== nodeId)
  if (group.node_ids.length < 2) removeMergeReviewGroup(groupIndex)
}

function selectMergeRepresentative(groupIndex: number, nodeId: string) {
  const group = mergeReviewGroups.value[groupIndex]
  if (!group || group.node_ids[0] === nodeId) return
  const selectedNode = group.nodes.find((node) => node.id === nodeId)
  if (!selectedNode) return
  const protectedChecker = group.nodes.find((node) => node.is_checker)
  if (protectedChecker && protectedChecker.id !== nodeId) {
    ElMessage.warning('检查器节点是受保护的合并代表，不能改为普通节点')
    return
  }
  group.node_ids = [nodeId, ...group.node_ids.filter((id) => id !== nodeId)]
  group.nodes = [selectedNode, ...group.nodes.filter((node) => node.id !== nodeId)]
}

async function handleConfirmMergeReview() {
  mergeReviewSubmitting.value = true
  try {
    const groups = mergeReviewGroups.value.map((group) => ({ node_ids: group.node_ids }))
    const res = await confirmMergeGraphWithLlm(projectId.value, mergeReviewId.value, groups)
    showMergeReviewDialog.value = false
    ElMessage.success(
      `AI 融合完成：节点 ${res.data.before_node_count} -> ${res.data.after_node_count}，关系 ${res.data.before_edge_count} -> ${res.data.after_edge_count}，合并组 ${res.data.merged_group_count} 个`
    )
    await loadAll()
  } catch (e: any) {
    ElMessage.error('提交合并审核失败：' + (e.response?.data?.error || e.message))
  } finally {
    mergeReviewSubmitting.value = false
  }
}

async function handleLoadDemo() {
  demoLoading.value = true
  try {
    const res = await loadWeldingDemo(projectId.value)
    ElMessage.success(`焊接样例已导入：${res.data.node_count} 个实体，${res.data.edge_count} 条关系`)
    await loadAll()
  } catch (e: any) {
    ElMessage.error('导入焊接样例失败：' + (e.response?.data?.error || e.message))
  } finally {
    demoLoading.value = false
  }
}

async function handleLoadMergeDemo() {
  mergeDemoLoading.value = true
  try {
    await ElMessageBox.confirm(
      '生成合并演示图谱会替换当前项目图谱数据，确定继续吗？',
      '确认生成演示',
      { type: 'warning' }
    )
    const res = await loadMergeDemo(projectId.value)
    ElMessage.success(
      `合并演示图谱已生成：${res.data.node_count} 个节点，${res.data.edge_count} 条关系`
    )
    await loadAll()
  } catch (e: any) {
    if (e !== 'cancel' && e !== 'close') {
      ElMessage.error('生成合并演示图谱失败：' + (e.response?.data?.error || e.message))
    }
  } finally {
    mergeDemoLoading.value = false
  }
}

async function handleSaveSchema() {
  try {
    await updateProject(projectId.value, {
      name: project.value.name,
      description: project.value.description,
      schema_def: schemaDefEdit.value,
      signal_code_path: signalCodePath.value,
    })
    ElMessage.success('图谱定义已保存')
    showSchemaDialog.value = false
    project.value.schema_def = schemaDefEdit.value
  } catch (e) {
    ElMessage.error('保存失败')
  }
}

async function saveSignalCodePath() {
  signalPathSaving.value = true
  try {
    const res = await updateProject(projectId.value, {
      name: project.value.name,
      description: project.value.description,
      schema_def: project.value.schema_def || '',
      signal_code_path: signalCodePath.value.trim(),
    })
    signalCodePath.value = res.data.signal_code_path
    project.value.signal_code_path = res.data.signal_code_path
    ElMessage.success('信号 Python 脚本地址已保存')
  } catch (e: any) {
    ElMessage.error('保存代码地址失败：' + (e.response?.data?.error || e.message))
  } finally {
    signalPathSaving.value = false
  }
}

async function openSignalFilePicker() {
  signalFilesLoading.value = true
  showSignalFileDialog.value = true
  selectedSignalSourceFile.value = signalCodePath.value
  try {
    const res = await getSignalSourceFiles(projectId.value)
    signalSourceFiles.value = res.data.files || []
  } catch (e: any) {
    ElMessage.error('加载 Checker 文件列表失败：' + (e.response?.data?.error || e.message))
  } finally {
    signalFilesLoading.value = false
  }
}

function confirmSignalFileSelection() {
  if (!selectedSignalSourceFile.value) {
    ElMessage.warning('请选择一个 Python 文件')
    return
  }
  signalCodePath.value = selectedSignalSourceFile.value
  showSignalFileDialog.value = false
}

const managedCheckerProperties = new Set([
  'checker_key', 'input_field', 'input_type', 'outputs', 'implementation_spec',
  'adapter_status', 'adapter_code_path', 'adapter_generated_at', 'adapter_error',
])

function isManagedCheckerProperty(key: string) {
  return nodeForm.value.label === 'Checker' && managedCheckerProperties.has(key)
}

function adapterStatusText(status: string) {
  if (status === 'implementation_required') return '待实现并重启'
  if (status === 'write_failed') return '写入失败'
  return status || '尚未生成'
}

function handleNodeClick(node: any) {
  selectedEdge.value = null
  selectedNode.value = {
    id: node.id,
    name: node.name,
    label: node.value || node.label,
    properties: node.properties || {},
  }
  nodeForm.value = {
    id: selectedNode.value.id,
    name: selectedNode.value.name,
    label: selectedNode.value.label,
    properties: propertiesToRows(selectedNode.value.properties),
  }
}

function handleEdgeClick(edge: any) {
  selectedNode.value = null
  selectedEdge.value = { ...edge, properties: edge.properties || {} }
  originalRelationship.value = {
    source: edge.source,
    target: edge.target,
    type: edge.type,
  }
  relationshipForm.value = {
    source: edge.source,
    target: edge.target,
    type: edge.type,
    properties: propertiesToRows(edge.properties || {}),
  }
}

function propertiesToRows(properties: Record<string, any>): PropertyRow[] {
  return Object.entries(properties).map(([key, value]) => ({
    key,
    value: Array.isArray(value) ? value.join(', ') : value as any,
    type: Array.isArray(value) ? 'string_list' : typeof value === 'number' ? 'number' : typeof value === 'boolean' ? 'boolean' : 'string',
  }))
}

function rowsToProperties(rows: PropertyRow[]) {
  const result: Record<string, string | number | boolean | string[]> = {}
  for (const row of rows) {
    const key = row.key.trim()
    if (!key) throw new Error('属性名不能为空')
    if (key in result) throw new Error(`属性名重复：${key}`)
    if (row.type === 'number') {
      const value = Number(row.value)
      if (!Number.isFinite(value)) throw new Error(`属性 ${key} 必须是数字`)
      result[key] = value
    } else if (row.type === 'boolean') {
      result[key] = row.value === true || row.value === 'true'
    } else if (row.type === 'string_list') {
      result[key] = String(row.value ?? '').split(',').map((item) => item.trim()).filter(Boolean)
    } else {
      result[key] = String(row.value ?? '')
    }
  }
  return result
}

function addProperty(rows: PropertyRow[]) {
  rows.push({ key: '', value: '', type: 'string' })
}

function openCreateNode() {
  selectedNode.value = null
  nodeForm.value = { id: '', name: '', label: '', properties: [] }
  showNodeDialog.value = true
}

function openCreateRelationship() {
  selectedEdge.value = null
  originalRelationship.value = null
  relationshipForm.value = { source: '', target: '', type: '', properties: [] }
  showRelationshipDialog.value = true
}

async function submitCreateNode() {
  graphCrudSubmitting.value = true
  try {
    await createGraphNode(projectId.value, {
      name: nodeForm.value.name,
      label: nodeForm.value.label,
      properties: rowsToProperties(nodeForm.value.properties),
    })
    showNodeDialog.value = false
    ElMessage.success('节点已创建')
    await loadAll()
  } catch (e: any) {
    ElMessage.error('创建节点失败：' + (e.response?.data?.error || e.message))
  } finally { graphCrudSubmitting.value = false }
}

async function submitUpdateNode() {
  graphCrudSubmitting.value = true
  try {
    await updateGraphNode(projectId.value, nodeForm.value.id, {
      id: nodeForm.value.id, name: nodeForm.value.name, label: nodeForm.value.label,
      properties: rowsToProperties(nodeForm.value.properties),
    })
    selectedNode.value = null
    ElMessage.success('节点已更新')
    await loadAll()
  } catch (e: any) {
    ElMessage.error('更新节点失败：' + (e.response?.data?.error || e.message))
  } finally { graphCrudSubmitting.value = false }
}

async function submitDeleteNode() {
  const relationCount = graphData.value.edges.filter(
    (edge) => edge.source === nodeForm.value.id || edge.target === nodeForm.value.id
  ).length
  try {
    await ElMessageBox.confirm(
      `删除节点“${nodeForm.value.name}”将同时删除 ${relationCount} 条关联关系，是否继续？`,
      '确认删除节点', { type: 'warning' }
    )
    graphCrudSubmitting.value = true
    await deleteGraphNode(projectId.value, nodeForm.value.id)
    selectedNode.value = null
    ElMessage.success('节点及关联关系已删除')
    await loadAll()
  } catch (e: any) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error('删除节点失败：' + (e.response?.data?.error || e.message))
  } finally { graphCrudSubmitting.value = false }
}

async function submitCreateRelationship() {
  graphCrudSubmitting.value = true
  try {
    await createGraphRelationship(projectId.value, {
      ...relationshipForm.value, properties: rowsToProperties(relationshipForm.value.properties),
    })
    showRelationshipDialog.value = false
    ElMessage.success('关系已创建')
    await loadAll()
  } catch (e: any) {
    ElMessage.error('创建关系失败：' + (e.response?.data?.error || e.message))
  } finally { graphCrudSubmitting.value = false }
}

async function submitUpdateRelationship() {
  graphCrudSubmitting.value = true
  try {
    await updateGraphRelationship(projectId.value, {
      original: originalRelationship.value,
      relationship: { ...relationshipForm.value, properties: rowsToProperties(relationshipForm.value.properties) },
    })
    selectedEdge.value = null
    ElMessage.success('关系已更新')
    await loadAll()
  } catch (e: any) {
    ElMessage.error('更新关系失败：' + (e.response?.data?.error || e.message))
  } finally { graphCrudSubmitting.value = false }
}

async function submitDeleteRelationship() {
  try {
    await ElMessageBox.confirm('确定删除这条关系吗？', '确认删除关系', { type: 'warning' })
    graphCrudSubmitting.value = true
    await deleteGraphRelationship(projectId.value, originalRelationship.value)
    selectedEdge.value = null
    ElMessage.success('关系已删除')
    await loadAll()
  } catch (e: any) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error('删除关系失败：' + (e.response?.data?.error || e.message))
  } finally { graphCrudSubmitting.value = false }
}

function goHome() {
  router.push({ name: 'home' })
}

async function openCheckerRunner() {
  showCheckerDrawer.value = true
  try {
    const [catalogRes, stateRes] = await Promise.all([
      getProjectCheckerCatalog(projectId.value),
      getProjectCheckerState(projectId.value),
    ])
    checkerCatalog.value = catalogRes.data
    checkerRuntimeState.value = stateRes.data?.run_id ? stateRes.data : null
    if (stateRes.data?.run_id) checkerRunId.value = stateRes.data.run_id
  } catch (e: any) {
    ElMessage.error('加载检查器配置失败：' + (e.response?.data?.error || e.message))
  }
}

async function executeProjectCheckers() {
  let input: Record<string, any>
  try {
    input = JSON.parse(checkerInputText.value)
  } catch {
    ElMessage.warning('输入不是有效 JSON')
    return
  }
  checkerRunning.value = true
  try {
    const res = await runProjectCheckers(projectId.value, { run_id: checkerRunId.value, input })
    checkerRuntimeState.value = res.data
    for (const alert of res.data.new_alerts || []) {
      await ElMessageBox.alert(
        `${alert.name}收到 ${alert.count} 个去重异常信号，达到阈值 ${alert.threshold}。`,
        '缺陷风险告警', { type: 'error', confirmButtonText: '知道了' },
      )
    }
  } catch (e: any) {
    ElMessage.error('执行检查器失败：' + (e.response?.data?.error || e.message))
  } finally {
    checkerRunning.value = false
  }
}

function applyCheckerSample(index: number) {
  const sample = checkerCatalog.value.samples?.[index]
  if (!sample) return
  selectedCheckerSample.value = index
  checkerInputText.value = JSON.stringify(sample.input, null, 2)
}

async function resetProjectCheckerWindow() {
  stopCheckerFlow()
  checkerRunId.value = crypto.randomUUID()
  await resetProjectCheckers(projectId.value, checkerRunId.value)
  checkerRuntimeState.value = null
  ElMessage.success('已重置检查器运行窗口')
}

async function runNextCheckerSample() {
  if (!checkerFlowPlaying.value || !checkerCatalog.value.samples?.length) return
  const index = checkerFlowCursor.value % checkerCatalog.value.samples.length
  applyCheckerSample(index)
  checkerFlowCursor.value += 1
  await executeProjectCheckers()
  if (checkerFlowPlaying.value) {
    checkerFlowTimer = window.setTimeout(runNextCheckerSample, 1800)
  }
}

function startCheckerFlow() {
  if (checkerFlowPlaying.value || !checkerCatalog.value.samples?.length) return
  checkerFlowPlaying.value = true
  void runNextCheckerSample()
}

function stopCheckerFlow() {
  checkerFlowPlaying.value = false
  if (checkerFlowTimer !== null) window.clearTimeout(checkerFlowTimer)
  checkerFlowTimer = null
}

onMounted(loadAll)
onUnmounted(stopCheckerFlow)
</script>

<template>
  <div class="project-page">
    <!-- Top Bar -->
    <div class="top-bar">
      <div class="top-bar-inner">
        <div class="top-left">
          <el-button text @click="goHome">
            <el-icon><ArrowLeft /></el-icon>
            返回
          </el-button>
          <el-divider direction="vertical" />
          <el-icon :size="20" color="#409eff"><Share /></el-icon>
          <h2>{{ project.name || '加载中...' }}</h2>
        </div>
        <div class="top-right">
          <el-button type="danger" plain @click="router.push(`/project/${projectId}/diagnosis`)">
            缺陷诊断工作台
          </el-button>
          <el-tag v-if="stats.node_count" type="primary" effect="plain">
            {{ stats.node_count }} 个实体
          </el-tag>
          <el-tag v-if="stats.edge_count" type="success" effect="plain">
            {{ stats.edge_count }} 条关系
          </el-tag>
        </div>
      </div>
    </div>

    <!-- Main Content -->
    <div class="main-content">
      <!-- Left Panel -->
      <div class="left-panel">
        <el-tabs v-model="activeTab" class="panel-tabs">
          <!-- Upload Tab -->
          <el-tab-pane label="上传文件" name="upload">
            <div class="panel-section">
              <el-button
                type="success"
                :loading="demoLoading"
                @click="handleLoadDemo"
                style="width: 100%; margin-bottom: 12px"
              >
                <el-icon><DataAnalysis /></el-icon>
                载入焊接样例图谱
              </el-button>

              <el-upload
                :http-request="handleUpload"
                :show-file-list="false"
                :disabled="uploading"
                accept=".txt,.csv,.json,.docx,.pdf,.xlsx,.xls,.md"
                drag
              >
                <div class="upload-area">
                  <el-icon v-if="!uploading" :size="40" color="#409eff"><UploadFilled /></el-icon>
                  <el-icon v-else :size="40" class="is-loading" color="#409eff"><Loading /></el-icon>
                  <p v-if="!uploading">拖拽文件到此处，或点击上传</p>
                  <p v-else>AI 正在分析文件内容...</p>
                  <p class="upload-hint">
                    支持 TXT、CSV、JSON、DOCX、PDF、XLSX、MD；无 API Key 时可直接使用上方离线样例
                  </p>
                </div>
              </el-upload>

              <el-input
                v-model="uploadSchemaDef"
                type="textarea"
                :rows="3"
                placeholder="图谱定义说明（可选）：建议使用 WeldingDefect、Sample、DataType、Checker、ProcessFactor、Feature"
                style="margin-top: 12px"
              />

              <div class="ai-config">
                <div class="section-title">AI 接口配置</div>
                <el-form label-position="top">
                  <el-form-item label="API Key">
                    <el-input
                      v-model="llmApiKey"
                      type="password"
                      show-password
                      placeholder="sk-..."
                      autocomplete="off"
                    />
                  </el-form-item>
                  <el-form-item label="Base URL">
                    <el-input
                      v-model="llmBaseUrl"
                      placeholder="https://api.deepseek.com"
                    />
                  </el-form-item>
                  <el-form-item label="模型">
                    <el-input
                      v-model="llmModel"
                      placeholder="deepseek-v4-flash"
                    />
                  </el-form-item>
                  <div class="ai-config-actions">
                    <el-button size="small" type="primary" plain @click="saveLlmConfig">
                      保存
                    </el-button>
                    <el-button size="small" @click="clearLlmConfig">
                      清空
                    </el-button>
                  </div>
                </el-form>
              </div>
            </div>
          </el-tab-pane>

          <!-- Stats Tab -->
          <el-tab-pane label="统计信息" name="stats">
            <div class="panel-section">
              <div class="stat-grid">
                <div class="stat-item">
                  <div class="stat-number">{{ stats.node_count || 0 }}</div>
                  <div class="stat-label">实体数量</div>
                </div>
                <div class="stat-item">
                  <div class="stat-number">{{ stats.edge_count || 0 }}</div>
                  <div class="stat-label">关系数量</div>
                </div>
              </div>

              <div v-if="stats.label_distribution" class="dist-section">
                <h4>实体类型分布</h4>
                <div
                  v-for="(count, label) in stats.label_distribution"
                  :key="label as string"
                  class="dist-item"
                >
                  <span class="dist-label">{{ label }}</span>
                  <el-progress
                    :percentage="Math.round((count as number / stats.node_count) * 100)"
                    :stroke-width="12"
                  />
                </div>
              </div>

              <div v-if="stats.relation_distribution" class="dist-section">
                <h4>关系类型分布</h4>
                <div
                  v-for="(count, rel) in stats.relation_distribution"
                  :key="rel as string"
                  class="dist-item"
                >
                  <span class="dist-label">{{ rel }}</span>
                  <el-tag size="small">{{ count }}</el-tag>
                </div>
              </div>
            </div>
          </el-tab-pane>

          <!-- History Tab -->
          <el-tab-pane label="上传历史" name="history">
            <div class="panel-section">
              <div v-for="u in uploads" :key="u.id" class="history-item">
                <div class="history-name">
                  <el-icon><Document /></el-icon>
                  {{ u.filename }}
                </div>
                <div class="history-meta">
                  <el-tag :type="u.status === 'done' ? 'success' : u.status === 'error' ? 'danger' : 'warning'" size="small">
                    {{ u.status === 'done' ? '完成' : u.status === 'error' ? '失败' : u.status === 'awaiting_review' ? '待审核' : '处理中' }}
                  </el-tag>
                  <span>{{ u.node_count }}节点 / {{ u.edge_count }}关系</span>
                </div>
              </div>
              <div v-if="uploads.length === 0" class="empty-hint">
                暂无上传记录
              </div>
            </div>
          </el-tab-pane>

          <el-tab-pane :label="`Checker TODO (${checkerTodos.length})`" name="checker-todos">
            <div class="panel-section checker-todo-panel">
              <el-alert
                type="info"
                :closable="false"
                show-icon
                title="AI 建议但尚未确认实现的 Checker 会保存在这里"
              />
              <el-empty
                v-if="checkerTodos.length === 0"
                description="暂无待实现 Checker"
                :image-size="56"
              />
              <div v-for="todo in checkerTodos" :key="todo.id" class="checker-todo-card">
                <div class="checker-todo-heading">
                  <div>
                    <strong>{{ todo.name }}</strong>
                    <div class="checker-todo-key">{{ todo.checker_key }}</div>
                  </div>
                  <el-button
                    text
                    type="danger"
                    :loading="deletingCheckerTodoId === todo.id"
                    @click="removeCheckerTodo(todo)"
                  >
                    删除
                  </el-button>
                </div>
                <div class="checker-todo-row">
                  <span>输入</span>
                  <code>{{ todo.input_field }} ({{ todo.input_type }})</code>
                </div>
                <div class="checker-todo-row">
                  <span>输出</span>
                  <div>
                    <el-tag v-for="output in todo.outputs" :key="output" size="small" type="warning">
                      {{ output }}
                    </el-tag>
                  </div>
                </div>
                <div class="checker-todo-spec">{{ todo.implementation_spec }}</div>
                <div class="checker-todo-path">
                  目标脚本：{{ todo.adapter_code_path || '未配置' }}
                </div>
                <el-collapse v-if="todo.adapter_preview">
                  <el-collapse-item title="查看 Adapter 代码">
                    <el-input
                      :model-value="todo.adapter_preview"
                      type="textarea"
                      :rows="10"
                      readonly
                    />
                  </el-collapse-item>
                </el-collapse>
              </div>
            </div>
          </el-tab-pane>

          <!-- Settings Tab -->
          <el-tab-pane label="设置" name="settings">
            <div class="panel-section settings-actions">
              <div class="signal-path-setting">
                <strong>信号 Python 脚本</strong>
                <el-input
                  v-model="signalCodePath"
                  placeholder="相对路径，如 project_a/signals.py"
                >
                  <template #append>
                    <el-button @click="openSignalFilePicker">选择文件</el-button>
                  </template>
                </el-input>
                <span class="form-help">路径相对于后端 SIGNAL_SOURCE_ROOT；AI Checker 的 Adapter 将写入该文件。</span>
                <el-button type="primary" :loading="signalPathSaving" @click="saveSignalCodePath">
                  保存代码地址
                </el-button>
              </div>
              <el-button type="primary" @click="showSchemaDialog = true">
                <el-icon><Edit /></el-icon>
                编辑图谱定义
              </el-button>
              <el-button
                type="warning"
                plain
                :loading="mergeDemoLoading"
                @click="handleLoadMergeDemo"
              >
                <el-icon><DataAnalysis /></el-icon>
                生成合并演示图谱
              </el-button>
              <el-button
                type="primary"
                plain
                :loading="mergeLoading"
                @click="handleMergeGraph"
              >
                <el-icon><Connection /></el-icon>
                规则合并重复节点
              </el-button>
              <el-button
                type="primary"
                plain
                :loading="llmMergeLoading"
                @click="handleMergeGraphWithLlm"
              >
                <el-icon><Connection /></el-icon>
                AI 融合节点
              </el-button>
              <el-button type="danger" plain @click="handleClearGraph">
                <el-icon><Delete /></el-icon>
                清空图谱数据
              </el-button>
            </div>
          </el-tab-pane>
        </el-tabs>
      </div>

      <!-- Right: Graph -->
      <div class="right-panel" v-loading="loadingGraph">
        <div class="graph-edit-toolbar">
          <el-button type="primary" @click="openCreateNode"><el-icon><Plus /></el-icon>新增节点</el-button>
          <el-button type="success" :disabled="graphData.nodes.length < 1" @click="openCreateRelationship">
            <el-icon><Connection /></el-icon>新增关系
          </el-button>
          <el-button type="warning" :disabled="graphData.nodes.length < 1" @click="openCheckerRunner">
            <el-icon><DataAnalysis /></el-icon>运行检查器
          </el-button>
        </div>
        <KnowledgeGraph
          :nodes="graphData.nodes"
          :edges="graphData.edges"
          :runtime-state="checkerRuntimeState"
          :stable-layout="Boolean(checkerRuntimeState)"
          @node-click="handleNodeClick"
          @edge-click="handleEdgeClick"
        />
      </div>
    </div>

    <el-drawer v-model="showCheckerDrawer" title="图谱检查器运行" :size="480" direction="rtl">
      <el-alert type="info" :closable="false" show-icon>
        <template #title>直接通过节点 Properties 配置绑定与过滤</template>
        <p><code>checker_key</code> 绑定检查器，<code>input_field</code> 绑定输入字段，<code>accepted_signals</code> 使用“文本列表”类型。</p>
      </el-alert>
      <h4>已注册检查器</h4>
      <div class="checker-catalog">
        <div v-for="item in checkerCatalog.checkers" :key="item.key" class="checker-catalog-item">
          <strong>{{ item.key }}</strong>
          <span>{{ item.description }}</span>
          <el-tag v-for="signal in item.outputs" :key="signal" size="small">{{ signal }}</el-tag>
        </div>
      </div>
      <h4>输入 JSON</h4>
      <el-select
        v-if="checkerCatalog.samples?.length"
        v-model="selectedCheckerSample"
        class="checker-sample-select"
        placeholder="选择内置数据样例"
        @change="applyCheckerSample"
      >
        <el-option
          v-for="(sample, index) in checkerCatalog.samples"
          :key="sample.name"
          :label="sample.name"
          :value="index"
        />
      </el-select>
      <el-input v-model="checkerInputText" type="textarea" :rows="11" class="checker-json-input" />
      <div class="drawer-actions checker-actions">
        <el-button type="primary" :loading="checkerRunning" @click="executeProjectCheckers">运行一次</el-button>
        <el-button
          v-if="checkerCatalog.samples?.length && !checkerFlowPlaying"
          type="success"
          @click="startCheckerFlow"
        >播放样例流</el-button>
        <el-button v-if="checkerFlowPlaying" type="warning" @click="stopCheckerFlow">暂停样例流</el-button>
        <el-button @click="resetProjectCheckerWindow">重置窗口</el-button>
      </div>
      <template v-if="checkerRuntimeState">
        <h4>本轮结果</h4>
        <div v-for="item in checkerRuntimeState.checker_results" :key="item.checker_id" class="checker-result-item">
          <span>{{ graphData.nodes.find(node => node.id === item.checker_id)?.name || item.checker_id }}</span>
          <el-tag :type="item.signals.length ? 'danger' : 'info'">
            {{ item.signals.length ? item.signals.map((signal:any) => signal.key).join(', ') : '无异常' }}
          </el-tag>
        </div>
        <el-collapse v-if="checkerRuntimeState.filtered?.length || checkerRuntimeState.diagnostics?.length">
          <el-collapse-item title="过滤与诊断">
            <p v-for="(item, index) in checkerRuntimeState.filtered" :key="`filter-${index}`">
              {{ item.signal_key }} 被 {{ item.node_id }} 过滤
            </p>
            <p v-for="(item, index) in checkerRuntimeState.diagnostics" :key="`diag-${index}`">{{ item.message }}</p>
          </el-collapse-item>
        </el-collapse>
      </template>
    </el-drawer>

    <!-- Node Detail Drawer -->
    <el-drawer v-model="selectedNode" title="编辑节点" :size="420" direction="rtl">
      <template v-if="selectedNode">
        <el-form label-position="top">
          <el-alert
            v-if="nodeForm.label === 'Checker'"
            :type="nodeForm.properties.find(row => row.key === 'adapter_status')?.value === 'write_failed' ? 'error' : 'warning'"
            :closable="false"
            show-icon
            class="checker-detail-alert"
          >
            <template #title>
              Adapter：{{ adapterStatusText(String(nodeForm.properties.find(row => row.key === 'adapter_status')?.value || '')) }}
            </template>
            <p><strong>代码地址：</strong>{{ nodeForm.properties.find(row => row.key === 'adapter_code_path')?.value || project.signal_code_path || '未配置' }}</p>
            <p><strong>实现功能：</strong>{{ nodeForm.properties.find(row => row.key === 'implementation_spec')?.value || '未提供' }}</p>
            <p><strong>输出信号：</strong>{{ nodeForm.properties.find(row => row.key === 'outputs')?.value || '未提供' }}</p>
            <p v-if="nodeForm.properties.find(row => row.key === 'adapter_error')?.value">
              <strong>错误：</strong>{{ nodeForm.properties.find(row => row.key === 'adapter_error')?.value }}
            </p>
          </el-alert>
          <el-form-item label="节点 ID">
            <el-input v-model="nodeForm.id" disabled />
            <div class="form-help">由系统自动生成，创建后不可修改</div>
          </el-form-item>
          <el-form-item label="名称" required><el-input v-model="nodeForm.name" /></el-form-item>
          <el-form-item label="Label" required>
            <el-select v-model="nodeForm.label" filterable allow-create default-first-option placeholder="选择或输入 Label">
              <el-option v-for="label in graphLabelOptions" :key="label" :label="label" :value="label" />
            </el-select>
          </el-form-item>
          <el-form-item label="Properties">
            <div class="property-editor">
              <div v-for="(row, index) in nodeForm.properties" :key="index" class="property-row">
                <el-input v-model="row.key" placeholder="属性名" :disabled="isManagedCheckerProperty(row.key)" />
                <el-select v-model="row.type" :disabled="isManagedCheckerProperty(row.key)"><el-option label="文本" value="string" /><el-option label="文本列表" value="string_list" /><el-option label="数字" value="number" /><el-option label="布尔" value="boolean" /></el-select>
                <el-select v-if="row.type === 'boolean'" v-model="row.value" :disabled="isManagedCheckerProperty(row.key)"><el-option label="true" :value="true" /><el-option label="false" :value="false" /></el-select>
                <el-input v-else v-model="row.value" placeholder="属性值" :disabled="isManagedCheckerProperty(row.key)" />
                <el-button v-if="!isManagedCheckerProperty(row.key)" text type="danger" @click="nodeForm.properties.splice(index, 1)"><el-icon><Close /></el-icon></el-button>
              </div>
              <el-button text type="primary" @click="addProperty(nodeForm.properties)"><el-icon><Plus /></el-icon>添加属性</el-button>
            </div>
          </el-form-item>
        </el-form>
        <div class="drawer-actions">
          <el-button type="danger" plain :loading="graphCrudSubmitting" @click="submitDeleteNode">删除节点</el-button>
          <el-button type="primary" :loading="graphCrudSubmitting" @click="submitUpdateNode">保存修改</el-button>
        </div>
      </template>
    </el-drawer>

    <el-drawer v-model="selectedEdge" title="编辑关系" :size="420" direction="rtl">
      <template v-if="selectedEdge">
        <el-form label-position="top">
          <el-form-item label="起点" required><el-select v-model="relationshipForm.source" filterable><el-option v-for="node in graphData.nodes" :key="node.id" :label="`${node.name} (${node.id})`" :value="node.id" /></el-select></el-form-item>
          <el-form-item label="终点" required><el-select v-model="relationshipForm.target" filterable><el-option v-for="node in graphData.nodes" :key="node.id" :label="`${node.name} (${node.id})`" :value="node.id" /></el-select></el-form-item>
          <el-form-item label="关系类型" required>
            <el-select v-model="relationshipForm.type" filterable allow-create default-first-option placeholder="选择或输入关系类型">
              <el-option v-for="type in relationshipTypeOptions" :key="type" :label="type" :value="type" />
            </el-select>
          </el-form-item>
          <el-form-item label="Properties">
            <div class="property-editor">
              <div v-for="(row, index) in relationshipForm.properties" :key="index" class="property-row">
                <el-input v-model="row.key" placeholder="属性名" /><el-select v-model="row.type"><el-option label="文本" value="string" /><el-option label="数字" value="number" /><el-option label="布尔" value="boolean" /></el-select>
                <el-select v-if="row.type === 'boolean'" v-model="row.value"><el-option label="true" :value="true" /><el-option label="false" :value="false" /></el-select><el-input v-else v-model="row.value" placeholder="属性值" />
                <el-button text type="danger" @click="relationshipForm.properties.splice(index, 1)"><el-icon><Close /></el-icon></el-button>
              </div>
              <el-button text type="primary" @click="addProperty(relationshipForm.properties)"><el-icon><Plus /></el-icon>添加属性</el-button>
            </div>
          </el-form-item>
        </el-form>
        <div class="drawer-actions"><el-button type="danger" plain :loading="graphCrudSubmitting" @click="submitDeleteRelationship">删除关系</el-button><el-button type="primary" :loading="graphCrudSubmitting" @click="submitUpdateRelationship">保存修改</el-button></div>
      </template>
    </el-drawer>

    <el-dialog v-model="showNodeDialog" title="新增节点" width="560px">
      <el-form label-position="top">
        <el-form-item label="名称" required><el-input v-model="nodeForm.name" /></el-form-item>
        <el-form-item label="Label" required>
          <el-select v-model="nodeForm.label" filterable allow-create default-first-option placeholder="选择或输入 Label">
            <el-option v-for="label in graphLabelOptions" :key="label" :label="label" :value="label" />
          </el-select>
        </el-form-item>
        <el-form-item label="Properties"><div class="property-editor"><div v-for="(row, index) in nodeForm.properties" :key="index" class="property-row"><el-input v-model="row.key" placeholder="属性名" /><el-select v-model="row.type"><el-option label="文本" value="string" /><el-option label="文本列表" value="string_list" /><el-option label="数字" value="number" /><el-option label="布尔" value="boolean" /></el-select><el-select v-if="row.type === 'boolean'" v-model="row.value"><el-option label="true" :value="true" /><el-option label="false" :value="false" /></el-select><el-input v-else v-model="row.value" :placeholder="row.type === 'string_list' ? '逗号分隔，如 voltage.low, current.drop' : '属性值'" /><el-button text type="danger" @click="nodeForm.properties.splice(index, 1)"><el-icon><Close /></el-icon></el-button></div><el-button text type="primary" @click="addProperty(nodeForm.properties)"><el-icon><Plus /></el-icon>添加属性</el-button></div></el-form-item>
      </el-form>
      <template #footer><el-button @click="showNodeDialog = false">取消</el-button><el-button type="primary" :loading="graphCrudSubmitting" @click="submitCreateNode">创建节点</el-button></template>
    </el-dialog>

    <el-dialog v-model="showSignalFileDialog" title="选择 Checker Python 脚本" width="620px">
      <el-alert
        title="仅显示后端 SIGNAL_SOURCE_ROOT 目录内的 Python 文件"
        type="info"
        :closable="false"
        show-icon
      />
      <div class="signal-file-picker" v-loading="signalFilesLoading">
        <el-empty
          v-if="!signalFilesLoading && signalSourceFiles.length === 0"
          description="目录内没有可选的 Python 文件"
          :image-size="56"
        />
        <el-radio-group v-else v-model="selectedSignalSourceFile" class="signal-file-list">
          <el-radio
            v-for="file in signalSourceFiles"
            :key="file"
            :value="file"
            border
          >
            {{ file }}
          </el-radio>
        </el-radio-group>
      </div>
      <template #footer>
        <el-button @click="showSignalFileDialog = false">取消</el-button>
        <el-button type="primary" @click="confirmSignalFileSelection">选择此文件</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="showRelationshipDialog" title="新增关系" width="560px">
      <el-form label-position="top">
        <el-form-item label="起点" required><el-select v-model="relationshipForm.source" filterable><el-option v-for="node in graphData.nodes" :key="node.id" :label="`${node.name} (${node.id})`" :value="node.id" /></el-select></el-form-item>
        <el-form-item label="终点" required><el-select v-model="relationshipForm.target" filterable><el-option v-for="node in graphData.nodes" :key="node.id" :label="`${node.name} (${node.id})`" :value="node.id" /></el-select></el-form-item>
        <el-form-item label="关系类型" required>
          <el-select v-model="relationshipForm.type" filterable allow-create default-first-option placeholder="选择或输入关系类型">
            <el-option v-for="type in relationshipTypeOptions" :key="type" :label="type" :value="type" />
          </el-select>
        </el-form-item>
        <el-form-item label="Properties"><div class="property-editor"><div v-for="(row, index) in relationshipForm.properties" :key="index" class="property-row"><el-input v-model="row.key" placeholder="属性名" /><el-select v-model="row.type"><el-option label="文本" value="string" /><el-option label="文本列表" value="string_list" /><el-option label="数字" value="number" /><el-option label="布尔" value="boolean" /></el-select><el-select v-if="row.type === 'boolean'" v-model="row.value"><el-option label="true" :value="true" /><el-option label="false" :value="false" /></el-select><el-input v-else v-model="row.value" placeholder="属性值" /><el-button text type="danger" @click="relationshipForm.properties.splice(index, 1)"><el-icon><Close /></el-icon></el-button></div><el-button text type="primary" @click="addProperty(relationshipForm.properties)"><el-icon><Plus /></el-icon>添加属性</el-button></div></el-form-item>
      </el-form>
      <template #footer><el-button @click="showRelationshipDialog = false">取消</el-button><el-button type="primary" :loading="graphCrudSubmitting" @click="submitCreateRelationship">创建关系</el-button></template>
    </el-dialog>

    <!-- AI Extraction Review Dialog -->
    <el-dialog
      v-model="showReviewDialog"
      title="审核 AI 抽取结果"
      width="min(920px, 92vw)"
      class="review-dialog"
      align-center="false"
      :close-on-click-modal="false"
    >
      <el-alert type="info" :closable="false" show-icon>
        <template #title>
          {{ reviewFilename }}：确认前不会写入图谱。点击右侧叉号可排除不需要的节点或关系；删除节点会同时删除与它关联的关系。
        </template>
      </el-alert>
      <el-alert
        v-for="(diagnostic, index) in reviewSignalDiagnostics"
        :key="`signal-diagnostic-${index}`"
        type="warning"
        :closable="false"
        show-icon
        class="signal-diagnostic-alert"
        :title="`节点 ${reviewNodeName(diagnostic.node_id)}：${diagnostic.message}`"
      />
      <div v-if="reviewSignalSuggestions.length" class="review-section">
        <div class="review-heading">建议补充的信号与 Checker（{{ reviewSignalSuggestions.length }}）</div>
        <div class="review-list">
          <div v-for="item in reviewSignalSuggestions" :key="`${item.node_id}-${item.signal_key}`" class="review-item">
            <div class="review-item-main review-edge">
              <span>{{ reviewNodeName(item.node_id) }}</span>
              <el-tag size="small" type="warning">{{ item.signal_key }}</el-tag>
              <span>建议 Checker：{{ item.checker_key }}</span>
              <el-tag size="small" type="info">以后可手工补充</el-tag>
            </div>
          </div>
        </div>
      </div>

      <div class="review-section">
        <div class="review-heading">节点（{{ reviewGraph.nodes.length }}）</div>
        <el-empty v-if="reviewGraph.nodes.length === 0" description="没有保留的节点" :image-size="56" />
        <div v-else class="review-list">
          <div v-for="node in reviewGraph.nodes" :key="node.id" class="review-item">
            <div class="review-item-main">
              <el-tag size="small">{{ node.label }}</el-tag>
              <strong>{{ node.name }}</strong>
              <span class="review-id">{{ node.id }}</span>
              <el-tag v-for="signal in node.properties?.accepted_signals || []" :key="signal" size="small" type="warning">
                {{ signal }}
              </el-tag>
              <span v-if="node.properties?.accepted_signals_reason" class="signal-review-note">
                选择依据：{{ node.properties.accepted_signals_reason }}
              </span>
              <span v-if="node.properties?.accepted_signals_uncertainty" class="signal-review-note is-warning">
                审核提示：{{ node.properties.accepted_signals_uncertainty }}
              </span>
              <div v-if="node.label === 'Checker'" class="checker-review-card">
                <div><strong>目标脚本：</strong>{{ node.adapter_code_path || '未配置（确认后节点保留，但 Adapter 写入会失败）' }}</div>
                <div><strong>输入：</strong>{{ node.properties.input_field }}（{{ node.properties.input_type }}）</div>
                <div><strong>输出：</strong>{{ (node.properties.outputs || []).join(', ') }}</div>
                <div><strong>应实现功能：</strong>{{ node.properties.implementation_spec }}</div>
                <el-input :model-value="node.adapter_preview" type="textarea" :rows="9" readonly />
              </div>
            </div>
            <el-button text type="danger" circle aria-label="删除节点" @click="removeReviewNode(node.id)">
              <el-icon><Close /></el-icon>
            </el-button>
          </div>
        </div>
      </div>

      <div class="review-section">
        <div class="review-heading">关系（{{ reviewGraph.edges.length }}）</div>
        <el-empty v-if="reviewGraph.edges.length === 0" description="没有保留的关系" :image-size="56" />
        <div v-else class="review-list">
          <div v-for="(edge, index) in reviewGraph.edges" :key="`${edge.source}-${edge.type}-${edge.target}-${index}`" class="review-item">
            <div class="review-item-main review-edge">
              <span>{{ reviewNodeName(edge.source) }}</span>
              <el-tag size="small" type="success">{{ edge.type }}</el-tag>
              <span>{{ reviewNodeName(edge.target) }}</span>
            </div>
            <el-button text type="danger" circle aria-label="删除关系" @click="removeReviewEdge(index)">
              <el-icon><Close /></el-icon>
            </el-button>
          </div>
        </div>
      </div>

      <template #footer>
        <el-button @click="showReviewDialog = false">暂不添加</el-button>
        <el-button type="primary" :loading="reviewSubmitting" @click="handleConfirmReview">
          确认添加（{{ reviewGraph.nodes.length }} 节点 / {{ reviewGraph.edges.length }} 关系）
        </el-button>
      </template>
    </el-dialog>

    <!-- AI Node Merge Review Dialog -->
    <el-dialog
      v-model="showMergeReviewDialog"
      title="审核 AI 节点合并建议"
      width="min(920px, 92vw)"
      class="review-dialog"
      align-center="false"
      :close-on-click-modal="false"
    >
      <el-alert type="info" :closable="false" show-icon>
        <template #title>
          确认前不会修改图谱。点击组内节点可选择最终保留的节点；也可删除整组或组内节点。
        </template>
      </el-alert>
      <el-empty v-if="mergeReviewGroups.length === 0" description="没有保留的合并建议" :image-size="64" />
      <div v-else class="merge-review-list">
        <div v-for="(group, groupIndex) in mergeReviewGroups" :key="groupIndex" class="merge-review-group">
          <div class="merge-review-group-header">
            <div>
              <strong>合并组 {{ groupIndex + 1 }}</strong>
              <span v-if="group.reason" class="merge-review-reason">{{ group.reason }}</span>
            </div>
            <el-button text type="danger" circle aria-label="删除合并组" @click="removeMergeReviewGroup(groupIndex)">
              <el-icon><Close /></el-icon>
            </el-button>
          </div>
          <div class="review-list">
            <div
              v-for="(node, nodeIndex) in group.nodes"
              :key="node.id"
              class="review-item merge-review-node"
              :class="{ 'is-representative': nodeIndex === 0 }"
              role="button"
              tabindex="0"
              @click="selectMergeRepresentative(groupIndex, node.id)"
              @keydown.enter="selectMergeRepresentative(groupIndex, node.id)"
              @keydown.space.prevent="selectMergeRepresentative(groupIndex, node.id)"
            >
              <div class="review-item-main">
                <el-tag size="small">{{ node.label }}</el-tag>
                <el-tag v-if="node.is_checker" size="small" type="warning">受保护检查器</el-tag>
                <strong>{{ node.name }}</strong>
                <span class="review-id">{{ node.id }}</span>
                <el-tag v-for="signal in node.accepted_signals || []" :key="signal" size="small" type="warning">{{ signal }}</el-tag>
                <span v-if="node.accepted_signals_reason" class="signal-review-note">选择依据：{{ node.accepted_signals_reason }}</span>
                <span v-if="node.accepted_signals_uncertainty" class="signal-review-note is-warning">审核提示：{{ node.accepted_signals_uncertainty }}</span>
                <el-tag v-if="nodeIndex === 0" size="small" type="success">保留节点</el-tag>
              </div>
              <el-button text type="danger" circle aria-label="删除节点" @click.stop="removeMergeReviewNode(groupIndex, node.id)">
                <el-icon><Close /></el-icon>
              </el-button>
            </div>
          </div>
        </div>
      </div>
      <template #footer>
        <el-button @click="showMergeReviewDialog = false">取消</el-button>
        <el-button type="primary" :loading="mergeReviewSubmitting" @click="handleConfirmMergeReview">
          确认合并（{{ mergeReviewGroups.length }} 组）
        </el-button>
      </template>
    </el-dialog>

    <!-- Schema Edit Dialog -->
    <el-dialog v-model="showSchemaDialog" title="编辑图谱定义说明" width="560px">
      <el-input
        v-model="schemaDefEdit"
        type="textarea"
        :rows="8"
        placeholder="定义需要提取的实体类型和关系类型，例如：&#10;实体类型：WeldingDefect、Sample、DataType、Checker、ProcessFactor、Feature&#10;关系类型：BELONGS_TO、HAS_IMAGE、HAS_SIGNAL、FEEDS_CHECKER、SIGNALS_TO、MAY_CAUSE"
      />
      <template #footer>
        <el-button @click="showSchemaDialog = false">取消</el-button>
        <el-button type="primary" @click="handleSaveSchema">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.project-page {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}

.top-bar {
  background: #fff;
  border-bottom: 1px solid #e4e7ed;
  padding: 12px 20px;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.04);
  position: sticky;
  top: 0;
  z-index: 100;
}

.top-bar-inner {
  max-width: 1600px;
  margin: 0 auto;
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.top-left {
  display: flex;
  align-items: center;
  gap: 8px;
}

.top-left h2 {
  font-size: 18px;
  font-weight: 600;
  margin: 0;
}

.top-right {
  display: flex;
  gap: 8px;
}

.main-content {
  display: flex;
  flex: 1;
  max-width: 1600px;
  margin: 0 auto;
  width: 100%;
  padding: 16px;
  gap: 16px;
}

.left-panel {
  width: 360px;
  flex-shrink: 0;
  background: #fff;
  border-radius: 8px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.06);
  overflow: hidden;
}

.panel-tabs {
  height: 100%;
}

:deep(.el-tabs__header) {
  margin: 0;
  padding: 0 16px;
}

:deep(.el-tabs__content) {
  padding: 0;
}

.panel-section {
  padding: 16px;
}

.settings-actions {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.settings-actions :deep(.el-button) {
  width: 100%;
  margin-left: 0;
}

.signal-path-setting {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-bottom: 12px;
  border-bottom: 1px solid #ebeef5;
}

.signal-file-picker {
  min-height: 160px;
  margin-top: 16px;
}

.signal-file-list {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  width: 100%;
  gap: 8px;
}

.signal-file-list :deep(.el-radio) {
  width: 100%;
  margin-right: 0;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}

.checker-todo-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.checker-todo-card {
  padding: 12px;
  border: 1px solid #e5eaf1;
  border-radius: 9px;
  background: #fff;
}

.checker-todo-heading {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 8px;
}

.checker-todo-key,
.checker-todo-path {
  margin-top: 4px;
  color: #909399;
  font-size: 12px;
  word-break: break-all;
}

.checker-todo-row {
  display: grid;
  grid-template-columns: 36px minmax(0, 1fr);
  gap: 8px;
  margin-top: 10px;
  font-size: 12px;
}

.checker-todo-row > span {
  color: #909399;
}

.checker-todo-row :deep(.el-tag) {
  margin: 0 4px 4px 0;
}

.checker-todo-spec {
  margin-top: 10px;
  padding: 8px;
  border-radius: 6px;
  background: #f5f7fa;
  color: #606266;
  font-size: 12px;
  line-height: 1.55;
}

.right-panel {
  position: relative;
  flex: 1;
  background: #fff;
  border-radius: 8px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.06);
  min-height: 600px;
  overflow: hidden;
}

.graph-edit-toolbar {
  position: absolute;
  top: 14px;
  right: 16px;
  z-index: 5;
  display: flex;
  padding: 8px;
  border: 1px solid #e5eaf1;
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.94);
  box-shadow: 0 4px 16px rgba(31, 45, 61, 0.1);
}

.property-editor {
  width: 100%;
}

.form-help {
  margin-top: 4px;
  color: #909399;
  font-size: 12px;
  line-height: 1.4;
}

.checker-detail-alert {
  margin-bottom: 16px;
}

.checker-detail-alert p {
  margin: 6px 0 0;
  line-height: 1.45;
}

.checker-review-card {
  width: 100%;
  margin-top: 10px;
  padding: 12px;
  border: 1px solid #e6a23c;
  border-radius: 8px;
  background: #fdf6ec;
}

.checker-review-card > div {
  margin-bottom: 6px;
}

:deep(.el-form-item .el-select) {
  width: 100%;
}

.property-row {
  display: grid;
  grid-template-columns: minmax(90px, 1fr) 88px minmax(90px, 1fr) 32px;
  gap: 8px;
  margin-bottom: 8px;
  align-items: center;
}

.drawer-actions {
  display: flex;
  justify-content: space-between;
  position: sticky;
  bottom: 0;
  padding-top: 16px;
  background: #fff;
}

.upload-area {
  padding: 24px;
  text-align: center;
}

.section-title {
  font-size: 13px;
  font-weight: 600;
  color: #303133;
  margin-bottom: 10px;
}

.ai-config {
  margin-top: 14px;
  padding-top: 14px;
  border-top: 1px solid #ebeef5;
}

.ai-config :deep(.el-form-item) {
  margin-bottom: 10px;
}

.ai-config-actions {
  display: flex;
  gap: 8px;
}

.upload-area p {
  margin-top: 8px;
  color: #606266;
}

.upload-hint {
  font-size: 12px;
  color: #909399 !important;
}

.stat-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
  margin-bottom: 20px;
}

.stat-item {
  background: #f5f7fa;
  border-radius: 8px;
  padding: 16px;
  text-align: center;
}

.stat-number {
  font-size: 28px;
  font-weight: 700;
  color: #409eff;
}

.stat-label {
  font-size: 13px;
  color: #909399;
  margin-top: 4px;
}

.dist-section {
  margin-top: 16px;
}

.dist-section h4 {
  font-size: 14px;
  margin-bottom: 8px;
  color: #303133;
}

.dist-item {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.dist-label {
  min-width: 60px;
  font-size: 13px;
  color: #606266;
}

.history-item {
  padding: 10px 0;
  border-bottom: 1px solid #f0f0f0;
}

.history-name {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 14px;
  margin-bottom: 4px;
}

.history-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: #909399;
}

.empty-hint {
  text-align: center;
  color: #c0c4cc;
  padding: 24px;
}

.review-section {
  margin-top: 18px;
}

.review-heading {
  margin-bottom: 8px;
  font-weight: 600;
  color: #303133;
}

.review-list {
  max-height: 230px;
  overflow-y: auto;
  border: 1px solid #ebeef5;
  border-radius: 6px;
}

.review-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 9px 12px;
  border-bottom: 1px solid #f0f2f5;
}

.review-item:last-child {
  border-bottom: 0;
}

.review-item-main {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
}

.review-id {
  color: #909399;
  font-size: 12px;
  overflow-wrap: anywhere;
}

.review-edge {
  flex-wrap: wrap;
}

.merge-review-list {
  display: grid;
  gap: 14px;
  margin-top: 18px;
}

.merge-review-group {
  padding: 14px;
  border: 1px solid #dfe9f5;
  border-radius: 18px;
  background: linear-gradient(145deg, #fff 0%, #f8fbff 100%);
}

.merge-review-group-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}

.merge-review-reason {
  margin-left: 12px;
  color: #606266;
  font-size: 13px;
}

.merge-review-node {
  cursor: pointer;
  border-radius: 10px;
  transition: background-color 0.18s ease, box-shadow 0.18s ease;
}

.merge-review-node:hover,
.merge-review-node:focus-visible {
  background: #f0f7ff;
  outline: none;
}

.merge-review-node.is-representative {
  background: #ecf8f2;
  box-shadow: inset 3px 0 0 #67c23a;
}

:global(.review-dialog.el-dialog) {
  margin: 14px auto 0;
  max-height: calc(100vh - 72px);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid rgba(64, 158, 255, 0.2);
  border-radius: 26px;
  background: rgba(255, 255, 255, 0.98);
  box-shadow:
    0 28px 70px rgba(31, 45, 61, 0.2),
    0 8px 24px rgba(64, 158, 255, 0.12);
}

:global(.review-dialog .el-dialog__header) {
  position: relative;
  flex-shrink: 0;
  margin: 0;
  padding: 24px 30px 20px;
  overflow: hidden;
  border-bottom: 1px solid rgba(64, 158, 255, 0.12);
  background: linear-gradient(135deg, #edf7ff 0%, #f6f3ff 55%, #ffffff 100%);
}

:global(.review-dialog .el-dialog__header::after) {
  content: '';
  position: absolute;
  top: -74px;
  right: 72px;
  width: 210px;
  height: 130px;
  border-radius: 0 0 110px 110px;
  background: rgba(64, 158, 255, 0.1);
  pointer-events: none;
}

:global(.review-dialog .el-dialog__title) {
  position: relative;
  z-index: 1;
  font-size: 20px;
  font-weight: 700;
  color: #24344d;
}

:global(.review-dialog .el-dialog__headerbtn) {
  top: 16px;
  right: 20px;
  z-index: 2;
  width: 36px;
  height: 36px;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.78);
}

:global(.review-dialog .el-dialog__body) {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 22px 30px 16px;
}

:global(.review-dialog .el-dialog__footer) {
  flex-shrink: 0;
  padding: 16px 30px 22px;
  border-top: 1px solid #edf0f5;
  background: #fff;
}

:global(.review-dialog .el-dialog__footer .el-button) {
  min-width: 112px;
  border-radius: 14px;
}

@media (max-width: 640px) {
  :global(.review-dialog.el-dialog) {
    margin-top: 8px;
    max-height: calc(100vh - 32px);
    border-radius: 20px;
  }

  :global(.review-dialog .el-dialog__header),
  :global(.review-dialog .el-dialog__body),
  :global(.review-dialog .el-dialog__footer) {
    padding-left: 18px;
    padding-right: 18px;
  }
}

.checker-catalog { display: flex; flex-direction: column; gap: 8px; margin-bottom: 18px; }
.checker-catalog-item { padding: 10px; border: 1px solid #e5e7eb; border-radius: 8px; }
.checker-catalog-item span { margin: 0 8px; color: #64748b; font-size: 12px; }
.checker-catalog-item .el-tag { margin: 3px; }
.checker-json-input { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
.checker-sample-select { width: 100%; margin-bottom: 10px; }
.checker-actions { margin: 12px 0 20px; }
.checker-result-item { display: flex; justify-content: space-between; align-items: center; gap: 10px; padding: 9px 0; border-bottom: 1px solid #edf0f2; }

@media (max-width: 900px) {
  .main-content {
    flex-direction: column;
  }

  .left-panel,
  .right-panel {
    width: 100%;
  }

  .right-panel {
    min-height: 560px;
  }

  .graph-edit-toolbar {
    position: relative;
    top: auto;
    right: auto;
    width: fit-content;
    margin: 12px 12px 0 auto;
  }

  .property-row {
    grid-template-columns: 1fr;
    padding-bottom: 10px;
    border-bottom: 1px solid #ebeef5;
  }
}
</style>
