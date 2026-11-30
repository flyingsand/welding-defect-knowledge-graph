<script setup lang="ts">
import * as echarts from 'echarts'
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  closeContinuousDiagnosis,
  closeDiagnosisSession,
  createDiagnosisSession,
  inferContinuousFrame,
  prepareContinuousDiagnosis,
  submitDiagnosisFrame,
} from '../api'

type FrameMeta = { position: number; frame_number: number; time_s: number }
type TrendPoint = { frame: number; time: number; scores: Record<string, number> }

const route = useRoute()
const router = useRouter()
const projectId = computed(() => String(route.params.id))

const folderInput = ref<HTMLInputElement | null>(null)
const selectedFolder = ref('')
const signalsFile = ref<File | null>(null)
const audioFile = ref<File | null>(null)
const frameFiles = new Map<number, File>()
const metadata = ref<any>(null)
const continuousSessionId = ref('')
const diagnosisSessionId = ref('')
const diagnosisState = ref<any>(null)
const latestDiagnosis = ref<any>(null)

const preparing = ref(false)
const processing = ref(false)
const playing = ref(false)
const currentPosition = ref(0)
const currentImageUrl = ref('')
const currentPrediction = ref<any>(null)
const waveform = ref<any>(null)
const trend = ref<TrendPoint[]>([])
const processedCount = ref(0)
const startTime = ref(0.2)
const playbackDelay = ref(120)
const consecutiveImages = ref(5)
const recoveryImages = ref(3)
const minimumScore = ref(0)
const lastLatencyMs = ref(0)
const detectionMethod = ref('fusion')
const detectionMethods = [
  { value: 'fusion', label: '多模态融合', description: 'RF / SVM / KNN 加权' },
  { value: 'rf', label: '随机森林 RF', description: '仅使用 RF 分数' },
  { value: 'svm', label: '支持向量机 SVM', description: '仅使用 SVM 分数' },
  { value: 'knn', label: '近邻分类 KNN', description: '仅使用 KNN 分数' },
  { value: 'image', label: '图像模型', description: '仅使用图像分类头' },
]

const alarmVisible = ref(false)
const alarmEvent = ref<any>(null)
const alarmDiagnosis = ref<any>(null)

const waveformChartEl = ref<HTMLElement | null>(null)
const scoreChartEl = ref<HTMLElement | null>(null)
let waveformChart: echarts.ECharts | null = null
let scoreChart: echarts.ECharts | null = null
let playbackTimer: number | undefined

const categoryNames: Record<string, string> = {
  NORMAL: '正常', POROSITY: '气孔', BURN_THROUGH: '焊漏',
  WELD_MISALIGNMENT: '焊偏', LACK_OF_FUSION: '未熔合',
  INCOMPLETE_PENETRATION: '未焊透',
}
const scoreColors: Record<string, string> = {
  正常: '#4dd4ac', 未焊透: '#a68cff', 焊漏: '#ff5c70', 焊偏: '#ffb454', 气孔: '#5cb8ff',
}

const currentFrame = computed<FrameMeta | null>(() => metadata.value?.frames?.[currentPosition.value] || null)
const candidate = computed(() => diagnosisState.value?.candidate || {})
const activeEvent = computed(() => diagnosisState.value?.active_event)
const folderReady = computed(() => Boolean(signalsFile.value && audioFile.value && frameFiles.size))
const progressPercent = computed(() => {
  if (!metadata.value?.frame_count) return 0
  return Math.min(100, Math.round((currentPosition.value + 1) / metadata.value.frame_count * 100))
})
const predictedScore = computed(() => {
  const prediction = currentPrediction.value
  return prediction?.class_scores?.[prediction?.predicted_label] ?? null
})
const detectionMethodLabel = computed(() => (
  detectionMethods.find(item => item.value === detectionMethod.value)?.label || detectionMethod.value
))

function categoryName(code?: string) {
  return code ? (categoryNames[code] || code) : '等待识别'
}

function mean(values: unknown[]) {
  const numbers = values.map(Number).filter(Number.isFinite)
  return numbers.length ? numbers.reduce((sum, value) => sum + value, 0) / numbers.length : 0
}

function waveformContext(data: any) {
  const sound = Array.isArray(data?.sound) ? data.sound.map(Number).filter(Number.isFinite) : []
  return {
    process: {
      current: mean(data?.current_A || []),
      voltage: mean(data?.voltage_V || []),
    },
    signal: {
      sound_rms: sound.length
        ? Math.sqrt(sound.reduce((sum: number, value: number) => sum + value * value, 0) / sound.length)
        : 0,
    },
  }
}

function extractFrameNumber(file: File) {
  const match = file.name.match(/^frame_(\d+)\.(png|jpg|jpeg|bmp|tif|tiff|webp)$/i)
  return match ? Number(match[1]) : null
}

async function chooseFolder(event: Event) {
  pausePlayback()
  await closeSessions()
  const files = Array.from((event.target as HTMLInputElement).files || [])
  signalsFile.value = files.find(file => file.name === '电流电压.npz') || null
  audioFile.value = files.find(file => file.name === '音频.wav') || null
  frameFiles.clear()
  for (const file of files) {
    const frameNumber = extractFrameNumber(file)
    if (frameNumber !== null) frameFiles.set(frameNumber, file)
  }
  const relative = files[0]?.webkitRelativePath || ''
  selectedFolder.value = relative.split('/')[0] || '已选择文件夹'
  metadata.value = null
  trend.value = []
  currentPrediction.value = null
  waveform.value = null
  if (!folderReady.value) {
    ElMessage.error('请选择包含相机图片、电流电压.npz和音频.wav的单条记录文件夹')
    return
  }
  await prepareFolder()
}

async function prepareFolder() {
  if (!signalsFile.value || !audioFile.value) return
  preparing.value = true
  try {
    const data = new FormData()
    data.append('signals', signalsFile.value)
    data.append('audio', audioFile.value)
    const response = await prepareContinuousDiagnosis(projectId.value, data)
    metadata.value = response.data
    continuousSessionId.value = response.data.continuous_session_id
    await createFreshDiagnosisSession()
    currentPosition.value = firstRunnablePosition()
    previewCurrentImage()
    await nextTick()
    renderCharts()
    ElMessage.success(`记录已就绪：${response.data.frame_count} 帧`)
  } catch (error: any) {
    ElMessage.error(error.response?.data?.error?.message || error.message)
    await closeSessions()
  } finally {
    preparing.value = false
  }
}

async function createFreshDiagnosisSession() {
  const session = await createDiagnosisSession(projectId.value, {
    context: {
      source: 'continuous_folder_demo',
      record_folder: selectedFolder.value,
      detection_method: detectionMethod.value,
    },
    policy: {
      consecutive_anomaly_images: consecutiveImages.value,
      recovery_normal_images: recoveryImages.value,
      minimum_class_score: minimumScore.value,
    },
  })
  diagnosisSessionId.value = session.data.session_id
  diagnosisState.value = session.data
}

async function changeDetectionMethod() {
  pausePlayback()
  const previousSession = diagnosisSessionId.value
  diagnosisSessionId.value = ''
  diagnosisState.value = null
  latestDiagnosis.value = null
  currentPrediction.value = null
  trend.value = []
  processedCount.value = 0
  alarmVisible.value = false
  alarmEvent.value = null
  alarmDiagnosis.value = null
  renderCharts()
  if (previousSession) {
    try { await closeDiagnosisSession(projectId.value, previousSession) } catch { /* already closed */ }
  }
  if (metadata.value) {
    try {
      await createFreshDiagnosisSession()
      ElMessage.success(`已切换为${detectionMethodLabel.value}，报警计数已重新开始`)
    } catch (error: any) {
      ElMessage.error(error.response?.data?.error?.message || error.message)
    }
  }
}

function firstRunnablePosition() {
  const frames: FrameMeta[] = metadata.value?.frames || []
  const first = Number(metadata.value?.first_runnable_position || 0)
  for (let position = first; position < frames.length; position += 1) {
    const frame = frames[position]
    if (frame && frameFiles.has(frame.frame_number)) return position
  }
  return first
}

function previewCurrentImage() {
  const frame = currentFrame.value
  if (!frame) return
  const file = frameFiles.get(frame.frame_number)
  if (!file) return
  if (currentImageUrl.value) URL.revokeObjectURL(currentImageUrl.value)
  currentImageUrl.value = URL.createObjectURL(file)
}

function jumpToTime() {
  const frames: FrameMeta[] = metadata.value?.frames || []
  if (!frames.length) return
  const first = Number(metadata.value.first_runnable_position || 0)
  const last = Number(metadata.value.last_runnable_position ?? frames.length - 1)
  let nearest = first
  let distance = Number.POSITIVE_INFINITY
  frames.slice(first, last + 1).forEach((frame, offset) => {
    const index = first + offset
    const next = Math.abs(frame.time_s - startTime.value)
    if (next < distance && frameFiles.has(frame.frame_number)) {
      nearest = index
      distance = next
    }
  })
  currentPosition.value = nearest
  previewCurrentImage()
}

function onSliderChange() {
  pausePlayback()
  previewCurrentImage()
}

function startPlayback() {
  if (!continuousSessionId.value || !diagnosisSessionId.value) {
    ElMessage.warning('请先选择并载入记录文件夹')
    return
  }
  playing.value = true
  void processCurrentFrame()
}

function pausePlayback() {
  playing.value = false
  if (playbackTimer !== undefined) window.clearTimeout(playbackTimer)
  playbackTimer = undefined
}

async function stepOnce() {
  pausePlayback()
  await processCurrentFrame()
}

async function processCurrentFrame() {
  if (processing.value || !metadata.value || !continuousSessionId.value || !diagnosisSessionId.value) return
  const continuousId = continuousSessionId.value
  const diagnosisId = diagnosisSessionId.value
  const frame = currentFrame.value
  if (!frame) {
    pausePlayback()
    return
  }
  const image = frameFiles.get(frame.frame_number)
  if (!image) {
    currentPosition.value += 1
    scheduleNext()
    return
  }
  processing.value = true
  previewCurrentImage()
  const started = performance.now()
  try {
    const form = new FormData()
    form.append('image', image)
    form.append('frame_position', String(frame.position))
    form.append('detection_method', detectionMethod.value)
    const inference = await inferContinuousFrame(
      projectId.value, continuousId, form,
    )
    if (continuousSessionId.value !== continuousId || diagnosisSessionId.value !== diagnosisId) return
    waveform.value = inference.data.waveform
    currentPrediction.value = inference.data.prediction
    lastLatencyMs.value = Math.round(performance.now() - started)
    trend.value.push({
      frame: frame.frame_number,
      time: frame.time_s,
      scores: inference.data.prediction.class_scores,
    })
    if (trend.value.length > 120) trend.value.shift()
    processedCount.value += 1
    renderCharts()

    const diagnosis = await submitDiagnosisFrame(
      projectId.value,
      diagnosisId,
      {
        frame_id: `frame_${String(frame.frame_number).padStart(6, '0')}`,
        prediction: inference.data.prediction,
        context: waveformContext(inference.data.waveform),
      },
    )
    diagnosisState.value = diagnosis.data.state
    if (diagnosis.data.diagnosis) latestDiagnosis.value = diagnosis.data.diagnosis
    if (diagnosis.data.new_event) {
      alarmEvent.value = diagnosis.data.new_event
      alarmDiagnosis.value = diagnosis.data.diagnosis
      alarmVisible.value = true
      pausePlayback()
    }
    if (!diagnosis.data.new_event) {
      if (currentPosition.value < metadata.value.last_runnable_position) currentPosition.value += 1
      else pausePlayback()
    }
  } catch (error: any) {
    pausePlayback()
    ElMessage.error(error.response?.data?.error?.message || error.message)
  } finally {
    processing.value = false
    scheduleNext()
  }
}

function scheduleNext() {
  if (!playing.value || alarmVisible.value) return
  playbackTimer = window.setTimeout(() => void processCurrentFrame(), playbackDelay.value)
}

function renderCharts() {
  if (waveformChart && waveform.value) {
    const data = waveform.value
    waveformChart.setOption({
      animation: false,
      backgroundColor: 'transparent',
      tooltip: { trigger: 'axis' },
      legend: { data: ['电流 A', '电压 V', '声音'], textStyle: { color: '#94a9b8' }, top: 0 },
      grid: [
        { left: 54, right: 18, top: 36, height: '18%' },
        { left: 54, right: 18, top: '40%', height: '18%' },
        { left: 54, right: 18, top: '68%', height: '18%' },
      ],
      xAxis: [0, 1, 2].map((gridIndex) => ({
        type: 'category', gridIndex, data: data.time_ms,
        axisLabel: { color: '#647b8c', show: gridIndex === 2 },
        axisLine: { lineStyle: { color: '#29414f' } }, axisTick: { show: false },
      })),
      yAxis: [
        { type: 'value', gridIndex: 0, name: 'A', nameTextStyle: { color: '#5cb8ff' } },
        { type: 'value', gridIndex: 1, name: 'V', nameTextStyle: { color: '#ffb454' } },
        { type: 'value', gridIndex: 2, name: '声', nameTextStyle: { color: '#4dd4ac' } },
      ].map(axis => ({ ...axis, axisLabel: { color: '#647b8c' }, splitLine: { lineStyle: { color: '#203642' } } })),
      series: [
        { name: '电流 A', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: data.current_A, showSymbol: false, lineStyle: { width: 1.5, color: '#5cb8ff' } },
        { name: '电压 V', type: 'line', xAxisIndex: 1, yAxisIndex: 1, data: data.voltage_V, showSymbol: false, lineStyle: { width: 1.5, color: '#ffb454' } },
        { name: '声音', type: 'line', xAxisIndex: 2, yAxisIndex: 2, data: data.sound, showSymbol: false, lineStyle: { width: 1.2, color: '#4dd4ac' } },
      ],
    }, true)
  }
  if (scoreChart) {
    const points = trend.value
    const labels = points.map(item => item.time.toFixed(2))
    const classes = ['正常', '未焊透', '焊漏', '焊偏', '气孔']
    scoreChart.setOption({
      animationDuration: 200,
      tooltip: { trigger: 'axis' },
      legend: { data: classes, textStyle: { color: '#94a9b8' }, top: 0 },
      grid: { left: 46, right: 18, top: 40, bottom: 35 },
      xAxis: { type: 'category', data: labels, name: '时间/s', nameTextStyle: { color: '#647b8c' }, axisLabel: { color: '#647b8c' }, axisLine: { lineStyle: { color: '#29414f' } } },
      yAxis: { type: 'value', min: 0, max: 1, axisLabel: { color: '#647b8c' }, splitLine: { lineStyle: { color: '#203642' } } },
      series: classes.map(name => ({
        name, type: 'line', data: points.map(item => item.scores[name] ?? null),
        showSymbol: false, connectNulls: true, lineStyle: { width: 2, color: scoreColors[name] },
      })),
    }, true)
  }
}

async function closeSessions() {
  const continuous = continuousSessionId.value
  const diagnosis = diagnosisSessionId.value
  continuousSessionId.value = ''
  diagnosisSessionId.value = ''
  if (continuous) {
    try { await closeContinuousDiagnosis(projectId.value, continuous) } catch { /* already closed */ }
  }
  if (diagnosis) {
    try { await closeDiagnosisSession(projectId.value, diagnosis) } catch { /* already closed */ }
  }
}

function acknowledgeAlarm() {
  alarmVisible.value = false
}

function resizeCharts() {
  waveformChart?.resize()
  scoreChart?.resize()
}

onMounted(() => {
  if (waveformChartEl.value) waveformChart = echarts.init(waveformChartEl.value)
  if (scoreChartEl.value) scoreChart = echarts.init(scoreChartEl.value)
  renderCharts()
  window.addEventListener('resize', resizeCharts)
})

onUnmounted(() => {
  pausePlayback()
  if (currentImageUrl.value) URL.revokeObjectURL(currentImageUrl.value)
  waveformChart?.dispose()
  scoreChart?.dispose()
  window.removeEventListener('resize', resizeCharts)
  void closeSessions()
})
</script>

<template>
  <div class="monitor-page">
    <header class="topbar">
      <div class="brand-block">
        <el-button text class="back" @click="router.push(`/project/${projectId}`)">← 返回项目</el-button>
        <div>
          <span class="eyebrow">MULTIMODAL WELDING MONITOR</span>
          <h1>多模态焊接实时诊断台</h1>
        </div>
      </div>
      <div class="system-status">
        <span class="live-dot" :class="{ active: playing }"></span>
        <div><small>运行状态</small><strong>{{ playing ? '实时推理中' : processing ? '正在处理' : '待机' }}</strong></div>
        <div><small>当前会话</small><strong>{{ diagnosisSessionId ? diagnosisSessionId.slice(0, 8) : '—' }}</strong></div>
      </div>
    </header>

    <section class="control-strip">
      <input ref="folderInput" class="hidden-input" type="file" webkitdirectory directory multiple @change="chooseFolder" />
      <el-button type="primary" size="large" :loading="preparing" @click="folderInput?.click()">
        <el-icon><FolderOpened /></el-icon>选择记录文件夹
      </el-button>
      <div class="source-info">
        <strong>{{ selectedFolder || '尚未选择记录' }}</strong>
        <span v-if="folderReady">{{ frameFiles.size }} 张图片 · NPZ · WAV</span>
        <span v-else>文件夹需包含相机图片、电流电压.npz、音频.wav</span>
      </div>
      <label class="method-control">
        <span>检测方法</span>
        <el-select v-model="detectionMethod" :disabled="processing" style="width: 178px" @change="changeDetectionMethod">
          <el-option v-for="method in detectionMethods" :key="method.value" :label="method.label" :value="method.value">
            <div class="method-option"><strong>{{ method.label }}</strong><small>{{ method.description }}</small></div>
          </el-option>
        </el-select>
      </label>
      <div class="policy-control">
        <label>报警阈值 N <el-input-number v-model="consecutiveImages" :min="1" :max="30" size="small" :disabled="!!metadata" /></label>
        <label>定位到 <el-input-number v-model="startTime" :min="0" :max="metadata?.duration_s || 999" :step="1" size="small" /> 秒</label>
        <el-button :disabled="!metadata" @click="jumpToTime">跳转</el-button>
      </div>
      <div class="transport">
        <el-button :disabled="!metadata || processing" @click="stepOnce"><el-icon><VideoPlay /></el-icon>单步</el-button>
        <el-button v-if="!playing" type="success" :disabled="!metadata || processing" @click="startPlayback"><el-icon><VideoPlay /></el-icon>开始</el-button>
        <el-button v-else type="warning" @click="pausePlayback"><el-icon><VideoPause /></el-icon>暂停</el-button>
      </div>
    </section>

    <main class="dashboard">
      <section class="visual-column">
        <article class="panel camera-panel">
          <div class="panel-heading">
            <div><span class="panel-index">01</span><strong>焊接画面</strong></div>
            <div class="frame-meta" v-if="currentFrame">
              FRAME {{ String(currentFrame.frame_number).padStart(6, '0') }} · {{ currentFrame.time_s.toFixed(3) }} s
            </div>
          </div>
          <div class="camera-stage" :class="{ scanning: processing }">
            <img v-if="currentImageUrl" :src="currentImageUrl" alt="当前焊接帧" />
            <div v-else class="empty-stage">
              <el-icon><Picture /></el-icon><p>选择一条记录开始回放</p>
            </div>
            <div v-if="processing" class="scan-line"></div>
          </div>
          <div class="timeline" v-if="metadata">
            <el-slider v-model="currentPosition" :min="metadata.first_runnable_position" :max="metadata.last_runnable_position" :show-tooltip="false" @change="onSliderChange" />
            <div><span>{{ progressPercent }}%</span><span>{{ metadata.frame_count }} 帧 / {{ metadata.duration_s.toFixed(2) }} 秒</span></div>
          </div>
        </article>

        <article class="panel waveform-panel">
          <div class="panel-heading"><div><span class="panel-index">02</span><strong>同步信号窗口</strong></div><span>当前帧 ±100 ms</span></div>
          <div ref="waveformChartEl" class="waveform-chart"></div>
          <div v-if="!waveform" class="chart-placeholder">推理后显示电流、电压与声音波形</div>
        </article>
      </section>

      <section class="analysis-column">
        <article class="panel result-panel" :class="{ danger: activeEvent }">
          <div class="panel-heading"><div><span class="panel-index">03</span><strong>当前推理 · {{ detectionMethodLabel }}</strong></div><span>{{ lastLatencyMs ? `${lastLatencyMs} ms` : '等待数据' }}</span></div>
          <div class="prediction-hero">
            <div>
              <span class="prediction-label">PREDICTED CLASS</span>
              <strong>{{ currentPrediction?.predicted_label || '—' }}</strong>
            </div>
            <div class="score-ring" :style="{ '--score': `${(predictedScore || 0) * 360}deg` }">
              <span>{{ predictedScore === null ? '—' : (predictedScore * 100).toFixed(1) }}<small v-if="predictedScore !== null">%</small></span>
            </div>
          </div>
          <div class="class-bars" v-if="currentPrediction">
            <div v-for="(score, name) in currentPrediction.class_scores" :key="name" class="class-row">
              <span>{{ name }}</span>
              <div><i :style="{ width: `${Number(score) * 100}%`, background: scoreColors[String(name)] || '#5cb8ff' }"></i></div>
              <b>{{ (Number(score) * 100).toFixed(1) }}</b>
            </div>
          </div>
          <div v-else class="waiting-copy">选择文件夹并开始播放后，这里会显示真实权重的逐帧结果。</div>
        </article>

        <article class="panel trend-panel">
          <div class="panel-heading"><div><span class="panel-index">04</span><strong>推理结果趋势</strong></div><span>最近 {{ trend.length }}/120 帧</span></div>
          <div ref="scoreChartEl" class="score-chart"></div>
        </article>

        <article class="panel alarm-panel" :class="{ armed: candidate.count, active: activeEvent }">
          <div class="panel-heading"><div><span class="panel-index">05</span><strong>报警状态</strong></div><span>{{ processedCount }} 帧已推理</span></div>
          <div class="alarm-state">
            <div class="alarm-icon"><el-icon><Bell /></el-icon></div>
            <div>
              <small>{{ activeEvent ? 'ALARM ACTIVE' : candidate.count ? 'ANOMALY ACCUMULATING' : 'SYSTEM ARMED' }}</small>
              <strong>{{ activeEvent ? `${categoryName(activeEvent.category)}报警${activeEvent.low_confidence ? ' · 类别分数接近' : ''}` : candidate.count ? `连续异常计数 · 当前倾向${categoryName(candidate.category)}` : '监测正常' }}</strong>
            </div>
            <b>{{ candidate.count || (activeEvent ? candidate.required : 0) }} / {{ candidate.required || consecutiveImages }}</b>
          </div>
          <el-progress :percentage="activeEvent ? 100 : Math.min(100, Math.round((candidate.count || 0) / (candidate.required || consecutiveImages) * 100))" :status="activeEvent ? 'exception' : undefined" :show-text="false" />
          <div class="cause-placeholder">
            <span>知识图谱融合诊断</span>
            <p v-if="latestDiagnosis?.status === 'matched'">
              {{ latestDiagnosis.cause_candidates?.[0]?.path?.map((item: any) => item.name).join(' → ') }}
              · 匹配分 {{ latestDiagnosis.cause_candidates?.[0]?.match_score }}
            </p>
            <p v-else-if="latestDiagnosis">{{ latestDiagnosis.message }}</p>
            <p v-else>达到报警阈值后检索原因链与典型案例。</p>
          </div>
        </article>
      </section>
    </main>

    <el-dialog v-model="alarmVisible" width="720px" class="alarm-dialog" :close-on-click-modal="false" :show-close="false">
      <div class="alarm-modal">
        <div class="alarm-modal-icon"><el-icon><WarningFilled /></el-icon></div>
        <span>WELDING DEFECT ALARM</span>
        <h2>{{ alarmEvent?.low_confidence ? `检测到异常 · 类别倾向${categoryName(alarmEvent?.category)}` : `检测到${categoryName(alarmEvent?.category)}` }}</h2>
        <p>连续 {{ diagnosisState?.policy?.consecutive_anomaly_images || consecutiveImages }} 帧异常达到报警条件，回放已自动暂停。{{ alarmEvent?.low_confidence ? '最近窗口的前两类分数接近，类别置信度较低。' : '' }}</p>
        <div class="alarm-details">
          <div><small>触发帧</small><strong>{{ alarmEvent?.triggered_at_frame_id }}</strong></div>
          <div><small>模型分数</small><strong>{{ Number(alarmEvent?.trigger_score || 0).toFixed(3) }}</strong></div>
          <div><small>类别状态</small><strong>{{ alarmEvent?.low_confidence ? '置信度较低' : '相对稳定' }}</strong></div>
        </div>
        <section class="knowledge-result">
          <div class="knowledge-title">
            <strong>知识图谱原因候选</strong>
            <span v-if="alarmDiagnosis?.knowledge_schema === 'reviewed_v2'">已审核知识</span>
            <span v-else-if="alarmDiagnosis?.knowledge_schema === 'legacy_compatibility'" class="pending">旧版图谱候选</span>
          </div>
          <div v-if="alarmDiagnosis?.cause_candidates?.length" class="cause-list">
            <article v-for="candidateItem in alarmDiagnosis.cause_candidates" :key="candidateItem.path_id">
              <div><strong>{{ candidateItem.path.map((item: any) => item.name).join(' → ') }}</strong><b>{{ candidateItem.match_score }} 分</b></div>
              <small v-if="candidateItem.matched_conditions?.length">已命中：{{ candidateItem.matched_conditions.join('、') }}</small>
              <small v-else>当前连续数据没有可直接验证该原因的条件，需人工复核</small>
            </article>
          </div>
          <p v-else class="knowledge-empty">{{ alarmDiagnosis?.message || '未检索到原因候选' }}</p>
          <div v-if="alarmDiagnosis?.similar_cases?.length" class="case-list">
            <strong>典型案例</strong>
            <span v-for="caseItem in alarmDiagnosis.similar_cases" :key="caseItem.id">{{ caseItem.name }}</span>
          </div>
        </section>
        <el-button type="danger" size="large" @click="acknowledgeAlarm">确认报警</el-button>
      </div>
    </el-dialog>
  </div>
</template>

<style scoped>
.monitor-page { min-height: 100vh; color: #d8e5ec; background: #08131a; }
.topbar { min-height: 86px; display: flex; align-items: center; justify-content: space-between; padding: 14px 26px; border-bottom: 1px solid #1d3441; background: linear-gradient(110deg, #0c202b 0%, #0a1820 58%, #17242a 100%); }
.brand-block { display: flex; align-items: center; gap: 20px; }.back { color: #8da4b2; }.eyebrow { color: #4dd4ac; font: 700 10px/1.2 ui-monospace, monospace; letter-spacing: .2em; }
h1 { margin: 4px 0 0; font-size: 24px; letter-spacing: .04em; }.system-status { display: flex; align-items: center; gap: 24px; }.system-status > div { display: flex; flex-direction: column; gap: 3px; }.system-status small { color: #6f8795; font-size: 11px; }.system-status strong { font-size: 13px; }.live-dot { width: 10px; height: 10px; border-radius: 50%; background: #65747c; box-shadow: 0 0 0 5px #65747c22; }.live-dot.active { background: #4dd4ac; box-shadow: 0 0 0 5px #4dd4ac22, 0 0 16px #4dd4ac; animation: pulse 1.2s infinite; }
.control-strip { display: flex; align-items: center; gap: 16px; padding: 14px 22px; border-bottom: 1px solid #1a303b; background: #0d1d26; }.hidden-input { display: none; }.source-info { min-width: 210px; display: flex; flex-direction: column; gap: 3px; }.source-info strong { color: #fff; }.source-info span { color: #6f8795; font-size: 12px; }.method-control { display: flex; align-items: center; gap: 8px; color: #8da4b2; font-size: 12px; }.method-option { display: flex; flex-direction: column; line-height: 1.25; }.method-option small { color: #8799a4; }.policy-control { display: flex; align-items: center; gap: 12px; margin-left: auto; }.policy-control label { display: flex; align-items: center; gap: 7px; color: #8da4b2; font-size: 12px; }.transport { display: flex; gap: 8px; }
.dashboard { display: grid; grid-template-columns: minmax(520px, 1.15fr) minmax(440px, .85fr); gap: 14px; padding: 14px; }.visual-column, .analysis-column { display: flex; flex-direction: column; gap: 14px; }.panel { position: relative; overflow: hidden; border: 1px solid #1b3441; border-radius: 10px; background: #0d1d26; box-shadow: 0 12px 30px #00000024; }.panel-heading { height: 45px; display: flex; align-items: center; justify-content: space-between; padding: 0 15px; border-bottom: 1px solid #19313e; color: #708896; font: 12px ui-monospace, monospace; }.panel-heading > div { display: flex; align-items: center; gap: 10px; }.panel-heading strong { color: #dce8ed; font: 600 14px/1 sans-serif; }.panel-index { color: #4dd4ac; }
.camera-stage { position: relative; height: 430px; display: grid; place-items: center; overflow: hidden; background: radial-gradient(circle at center, #17333d, #071016 70%); }.camera-stage::before { content: ''; position: absolute; inset: 0; z-index: 1; pointer-events: none; background: linear-gradient(#ffffff08 1px, transparent 1px), linear-gradient(90deg, #ffffff08 1px, transparent 1px); background-size: 32px 32px; }.camera-stage img { width: 100%; height: 100%; object-fit: contain; image-rendering: auto; }.empty-stage { color: #49606c; text-align: center; }.empty-stage .el-icon { font-size: 48px; }.scan-line { position: absolute; z-index: 2; left: 0; right: 0; height: 2px; background: #4dd4ac; box-shadow: 0 0 14px #4dd4ac; animation: scan 1.3s linear infinite; }.timeline { padding: 5px 18px 10px; }.timeline > div { display: flex; justify-content: space-between; color: #657d8b; font-size: 11px; }
.waveform-panel { min-height: 370px; }.waveform-chart { height: 320px; }.chart-placeholder { position: absolute; inset: 45px 0 0; display: grid; place-items: center; color: #48606d; pointer-events: none; }
.result-panel { min-height: 310px; }.result-panel.danger { border-color: #7a2835; }.prediction-hero { display: flex; align-items: center; justify-content: space-between; padding: 22px; }.prediction-hero > div:first-child { display: flex; flex-direction: column; gap: 8px; }.prediction-label { color: #617986; font: 10px ui-monospace, monospace; letter-spacing: .14em; }.prediction-hero strong { color: #fff; font-size: 36px; }.score-ring { --score: 0deg; width: 92px; height: 92px; display: grid; place-items: center; border-radius: 50%; background: radial-gradient(circle at center, #0d1d26 57%, transparent 59%), conic-gradient(#4dd4ac var(--score), #1a303a 0); }.score-ring span { font: 700 21px ui-monospace, monospace; }.score-ring small { font-size: 11px; }.class-bars { padding: 0 22px 18px; }.class-row { display: grid; grid-template-columns: 52px 1fr 42px; align-items: center; gap: 9px; margin: 7px 0; color: #8da4b2; font-size: 11px; }.class-row > div { height: 5px; overflow: hidden; border-radius: 5px; background: #1b313d; }.class-row i { display: block; height: 100%; border-radius: 5px; transition: width .25s; }.class-row b { text-align: right; font: 11px ui-monospace, monospace; }.waiting-copy { padding: 10px 22px 24px; color: #607683; line-height: 1.7; }
.trend-panel { min-height: 290px; }.score-chart { height: 245px; }.alarm-panel { min-height: 215px; }.alarm-panel.armed { border-color: #775a2a; }.alarm-panel.active { border-color: #a53c4c; box-shadow: 0 0 25px #a53c4c22; }.alarm-state { display: grid; grid-template-columns: 46px 1fr auto; align-items: center; gap: 12px; padding: 18px; }.alarm-icon { width: 42px; height: 42px; display: grid; place-items: center; border-radius: 8px; color: #4dd4ac; background: #4dd4ac14; }.armed .alarm-icon { color: #ffb454; background: #ffb45415; }.active .alarm-icon { color: #ff5c70; background: #ff5c7018; }.alarm-state > div:nth-child(2) { display: flex; flex-direction: column; gap: 4px; }.alarm-state small { color: #677f8c; font: 9px ui-monospace, monospace; letter-spacing: .12em; }.alarm-state strong { font-size: 16px; }.alarm-state > b { color: #fff; font: 20px ui-monospace, monospace; }.alarm-panel :deep(.el-progress) { margin: 0 18px 14px; }.cause-placeholder { margin: 0 18px 16px; padding: 11px 13px; border: 1px dashed #29434f; border-radius: 7px; background: #0a171e; }.cause-placeholder span { color: #88a1ae; font-size: 12px; }.cause-placeholder p { margin: 4px 0 0; color: #58717f; font-size: 11px; }
.alarm-modal { text-align: center; padding: 8px 16px 18px; }.alarm-modal-icon { width: 78px; height: 78px; display: grid; place-items: center; margin: -58px auto 14px; border: 6px solid #fff; border-radius: 50%; color: #fff; background: #e14355; box-shadow: 0 8px 24px #e1435566; font-size: 34px; }.alarm-modal > span { color: #e14355; font: 700 11px ui-monospace, monospace; letter-spacing: .16em; }.alarm-modal h2 { margin: 8px 0; color: #263640; font-size: 28px; }.alarm-modal p { color: #6d7c84; }.alarm-details { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin: 20px 0; }.alarm-details > div { padding: 12px 8px; border-radius: 7px; background: #f3f5f6; }.alarm-details small, .alarm-details strong { display: block; }.alarm-details small { color: #89969d; font-size: 10px; }.alarm-details strong { margin-top: 5px; color: #253842; font-size: 13px; }.knowledge-result { margin: 0 0 20px; padding: 14px; border: 1px solid #dce5e9; border-radius: 8px; text-align: left; background: #f7fafb; }.knowledge-title { display: flex; align-items: center; justify-content: space-between; color: #263640; }.knowledge-title span { padding: 3px 7px; border-radius: 10px; color: #17785e; background: #dff4ed; font-size: 10px; }.knowledge-title span.pending { color: #60727b; background: #e8eef1; }.cause-list { display: grid; gap: 7px; margin-top: 9px; }.cause-list article { padding: 9px 10px; border-radius: 6px; background: #fff; }.cause-list article > div { display: flex; gap: 12px; justify-content: space-between; color: #324750; }.cause-list article b { flex: none; color: #16866a; }.cause-list small { display: block; margin-top: 4px; color: #788a92; }.knowledge-empty { margin: 10px 0 0; font-size: 12px; }.case-list { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; margin-top: 12px; color: #52666f; font-size: 11px; }.case-list span { padding: 4px 7px; border-radius: 4px; background: #e9f0f3; }
@keyframes scan { from { top: 0; } to { top: 100%; } } @keyframes pulse { 50% { opacity: .45; } }
@media (max-width: 1100px) { .dashboard { grid-template-columns: 1fr; }.control-strip { flex-wrap: wrap; }.policy-control { margin-left: 0; }.camera-stage { height: 360px; } }
@media (max-width: 700px) { .topbar { align-items: flex-start; flex-direction: column; }.system-status { width: 100%; justify-content: space-between; }.control-strip { align-items: stretch; flex-direction: column; }.method-control { justify-content: space-between; }.policy-control { align-items: flex-start; flex-direction: column; }.dashboard { padding: 8px; }.camera-stage { height: 290px; } }
</style>
