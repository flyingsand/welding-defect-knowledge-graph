<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import KnowledgeGraph from '../components/KnowledgeGraph.vue'
import {
  getGraph, getInteractiveCatalog, initInteractiveDemo, resetInteractiveState,
  runInteractiveDemo,
} from '../api'

const PROJECT_ID = 'interactive-checker-demo'
const router = useRouter()
const graph = ref<{ nodes: any[]; edges: any[] }>({ nodes: [], edges: [] })
const runtimeState = ref<any>(null)
const samples = ref<any[]>([])
const selectedSample = ref(0)
const inputText = ref('')
const runId = ref(crypto.randomUUID())
const running = ref(false)
const playing = ref(false)
const sampleCursor = ref(0)
let timer: number | null = null

const activeSignalNames = computed(() => runtimeState.value?.signals?.map((item: any) => item.key) || [])

function setSample(index: number) {
  const sample = samples.value[index]
  if (!sample) return
  selectedSample.value = index
  inputText.value = JSON.stringify(sample.input, null, 2)
}

async function loadDemo() {
  try {
    let catalog = await getInteractiveCatalog()
    samples.value = catalog.data.samples || []
    try {
      graph.value = (await getGraph(PROJECT_ID)).data
      if (!graph.value.nodes.length) throw new Error('empty graph')
    } catch {
      await initInteractiveDemo()
      graph.value = (await getGraph(PROJECT_ID)).data
      catalog = await getInteractiveCatalog()
      samples.value = catalog.data.samples || []
    }
    setSample(0)
  } catch (e: any) {
    ElMessage.error('加载交互 Demo 失败：' + (e.response?.data?.error || e.message))
  }
}

async function execute(input?: Record<string, any>) {
  let payload = input
  if (!payload) {
    try {
      payload = JSON.parse(inputText.value)
    } catch {
      ElMessage.warning('输入不是有效 JSON')
      return
    }
  }
  running.value = true
  try {
    const res = await runInteractiveDemo({ run_id: runId.value, input: payload! })
    runtimeState.value = res.data
    for (const alert of res.data.new_alerts || []) {
      await ElMessageBox.alert(
        `${alert.name}已收到 ${alert.count} 个去重异常信号，达到阈值 ${alert.threshold}。`,
        '缺陷风险告警', { type: 'error', confirmButtonText: '知道了' },
      )
    }
  } catch (e: any) {
    ElMessage.error('执行失败：' + (e.response?.data?.error || e.message))
  } finally {
    running.value = false
  }
}

async function resetWindow() {
  stopPlayback()
  runId.value = crypto.randomUUID()
  await resetInteractiveState(runId.value)
  runtimeState.value = null
  ElMessage.success('已开始新的运行窗口')
}

function startPlayback() {
  if (!samples.value.length) return
  playing.value = true
  const tick = async () => {
    const index = sampleCursor.value % samples.value.length
    setSample(index)
    await execute(samples.value[index].input)
    sampleCursor.value += 1
  }
  void tick()
  timer = window.setInterval(tick, 2200)
}

function stopPlayback() {
  playing.value = false
  if (timer !== null) window.clearInterval(timer)
  timer = null
}

onMounted(loadDemo)
onUnmounted(stopPlayback)
</script>

<template>
  <div class="demo-page">
    <header>
      <div>
        <el-button text @click="router.push('/')">← 返回项目</el-button>
        <h1>多信号检查器交互 Demo</h1>
        <p>检查器输出类型化异常信号，下游节点精确过滤并只传播接受的信号。</p>
      </div>
      <div class="run-id">运行窗口 <code>{{ runId.slice(0, 8) }}</code></div>
    </header>

    <main>
      <section class="graph-panel">
        <KnowledgeGraph
          :nodes="graph.nodes"
          :edges="graph.edges"
          :runtime-state="runtimeState"
          stable-layout
        />
        <div v-if="activeSignalNames.length" class="signal-strip">
          <span>本轮信号</span>
          <el-tag v-for="signal in activeSignalNames" :key="signal" type="warning">{{ signal }}</el-tag>
        </div>
      </section>

      <aside>
        <el-card shadow="never">
          <template #header><strong>输入与播放</strong></template>
          <el-select v-model="selectedSample" class="full" @change="setSample">
            <el-option v-for="(sample, index) in samples" :key="sample.name" :label="sample.name" :value="index" />
          </el-select>
          <el-input v-model="inputText" type="textarea" :rows="12" class="json-input" />
          <div class="actions">
            <el-button type="primary" :loading="running" @click="execute()">运行一次</el-button>
            <el-button v-if="!playing" type="success" @click="startPlayback">播放样例流</el-button>
            <el-button v-else type="warning" @click="stopPlayback">暂停</el-button>
            <el-button @click="resetWindow">重置</el-button>
          </div>
        </el-card>

        <el-card shadow="never">
          <template #header><strong>检查器结果</strong></template>
          <el-empty v-if="!runtimeState?.checker_results?.length" description="尚未运行" :image-size="48" />
          <div v-for="item in runtimeState?.checker_results" :key="item.checker_id" class="result-row">
            <span>{{ graph.nodes.find(n => n.id === item.checker_id)?.name }}</span>
            <el-tag :type="item.signals.length ? 'danger' : 'info'">{{ item.signals.length ? item.signals.map((s:any) => s.key).join(', ') : '无异常' }}</el-tag>
          </div>
        </el-card>

        <el-card v-if="runtimeState?.defects?.length" shadow="never">
          <template #header><strong>缺陷信号聚合</strong></template>
          <div v-for="defect in runtimeState.defects" :key="defect.id" class="defect-row" :class="{ alarm: defect.alarmed }">
            <strong>{{ defect.name }}</strong>
            <span>{{ defect.count }} / {{ defect.threshold }}</span>
          </div>
        </el-card>

        <el-collapse v-if="runtimeState?.filtered?.length || runtimeState?.diagnostics?.length">
          <el-collapse-item title="过滤与诊断">
            <p v-for="(item, index) in runtimeState.filtered" :key="`f${index}`">
              {{ item.signal_key }} 被 {{ item.node_id }} 过滤
            </p>
            <p v-for="(item, index) in runtimeState.diagnostics" :key="`d${index}`">{{ item.message }}</p>
          </el-collapse-item>
        </el-collapse>
      </aside>
    </main>
  </div>
</template>

<style scoped>
.demo-page { min-height: 100vh; background: #f3f6f8; color: #17313a; }
header { display: flex; justify-content: space-between; align-items: end; padding: 22px 32px; color: white; background: linear-gradient(135deg, #123c46, #1d6470); }
h1 { margin: 5px 0; font-size: 26px; } header p { margin: 0; opacity: .82; }
.run-id { white-space: nowrap; opacity: .9; } code { color: #fde68a; }
main { display: grid; grid-template-columns: minmax(0, 1fr) 390px; gap: 18px; padding: 18px; height: calc(100vh - 122px); box-sizing: border-box; }
.graph-panel { position: relative; min-height: 600px; background: white; border-radius: 12px; overflow: hidden; }
.graph-panel :deep(.graph-container) { min-height: 100%; }
.signal-strip { position: absolute; left: 18px; bottom: 16px; display: flex; align-items: center; gap: 8px; padding: 9px 12px; border-radius: 9px; background: rgba(255,255,255,.92); box-shadow: 0 4px 18px #0002; }
aside { overflow: auto; display: flex; flex-direction: column; gap: 12px; }
.full { width: 100%; }.json-input { margin: 12px 0; font-family: ui-monospace, monospace; }.actions { display: flex; flex-wrap: wrap; gap: 7px; }
.result-row, .defect-row { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 9px 0; border-bottom: 1px solid #edf0f2; }
.defect-row.alarm { padding: 10px; color: #b91c1c; background: #fee2e2; border-radius: 7px; }
.el-collapse p { margin: 6px 0; color: #64748b; font-size: 12px; }
@media (max-width: 1000px) { main { grid-template-columns: 1fr; height: auto; } .graph-panel { height: 620px; } header { align-items: start; flex-direction: column; gap: 12px; } }
</style>
