<script setup lang="ts">
import { ref, watch, onMounted, onUnmounted, nextTick, computed } from 'vue'
import * as echarts from 'echarts'
import type { EChartsOption } from 'echarts'

interface GraphNode {
  id: string
  name: string
  label: string
  properties?: Record<string, any>
}

interface GraphEdge {
  source: string
  target: string
  type: string
  properties?: Record<string, any>
}

interface RuntimeState {
  active_nodes?: { id: string; severity: number }[]
  active_edges?: { source: string; target: string; severity: number; signal_key: string }[]
  filtered?: { node_id: string; signal_key: string }[]
  defects?: { id: string; count: number; threshold: number; alarmed: boolean }[]
}

const props = defineProps<{
  nodes: GraphNode[]
  edges: GraphEdge[]
  runtimeState?: RuntimeState | null
  stableLayout?: boolean
}>()

const emit = defineEmits(['nodeClick', 'edgeClick'])

const chartRef = ref<HTMLDivElement>()
let chart: echarts.ECharts | null = null
let renderTimer: number | null = null
const hiddenCategories = new Set<string>()
const hoveredCategory = ref<string | null>(null)
const legendVersion = ref(0)
const graphCategories = computed(() => [...new Set(props.nodes.map((node) => node.label))])

// Color palette for different labels
const COLORS: Record<string, string> = {}
const PALETTE: [string, ...string[]] = [
  '#5470c6', '#91cc75', '#fac858', '#ee6666', '#73c0de',
  '#3ba272', '#fc8452', '#9a60b4', '#ea7ccc', '#48b8d0',
  '#c23531', '#2f4554', '#61a0a8', '#d48265', '#749f83',
]

function getColor(label: string): string {
  let color = COLORS[label]
  if (!color) {
    const idx = Object.keys(COLORS).length % PALETTE.length
    color = PALETTE[idx] ?? PALETTE[0]
    COLORS[label] = color
  }
  return color
}

function visibleGraphNodes() {
  return props.nodes.filter((node) => !hiddenCategories.has(node.label))
}

function isCategoryHidden(category: string) {
  void legendVersion.value
  return hiddenCategories.has(category)
}

function setHoveredCategory(category: string) {
  if (hiddenCategories.has(category) || hoveredCategory.value === category) return
  hoveredCategory.value = category
  renderChart()
}

function clearHoveredCategory(category: string) {
  if (hoveredCategory.value !== category) return
  hoveredCategory.value = null
  renderChart()
}

function handleCategoryMouseOut(event: MouseEvent, category: string) {
  const current = event.currentTarget as HTMLElement
  if (event.relatedTarget instanceof Node && current.contains(event.relatedTarget)) return
  clearHoveredCategory(category)
}

function toggleCategory(category: string) {
  if (hiddenCategories.has(category)) {
    hiddenCategories.delete(category)
  } else {
    hiddenCategories.add(category)
    if (hoveredCategory.value === category) hoveredCategory.value = null
  }
  legendVersion.value += 1
  renderChart()
}

function buildOption(): EChartsOption {
  const categories = [...new Set(props.nodes.map((n) => n.label))]
  const visibleNodes = visibleGraphNodes()
  const visibleNodeIds = new Set(visibleNodes.map((node) => node.id))
  const visibleNodeLabels = new Map(visibleNodes.map((node) => [node.id, node.label]))
  const visibleEdges = props.edges.filter(
    (edge) => visibleNodeIds.has(edge.source) && visibleNodeIds.has(edge.target)
  )
  const hasRuntime = Boolean(props.runtimeState)
  const activeNodes = new Map((props.runtimeState?.active_nodes || []).map((item) => [item.id, item.severity]))
  const alarmed = new Map((props.runtimeState?.defects || []).filter((item) => item.alarmed).map((item) => [item.id, item]))
  const filtered = new Set((props.runtimeState?.filtered || []).map((item) => item.node_id))
  const activeEdges = new Map((props.runtimeState?.active_edges || []).map((item) => [`${item.source}->${item.target}`, item]))

  const laneOrder = ['DataType', 'Checker', 'DetectionMethod', 'Anomaly', 'Feature', 'WeldingDefect']
  const laneByLabel = new Map<string, number>()
  for (const label of categories.filter((category) => !hiddenCategories.has(category))) {
    const preferred = laneOrder.indexOf(label)
    laneByLabel.set(label, preferred >= 0 ? preferred : laneByLabel.size)
  }
  const activeLanes = [...new Set([...laneByLabel.values()])].sort((a, b) => a - b)
  const compactLane = new Map(activeLanes.map((lane, index) => [lane, index]))
  const nodesByLabel = new Map<string, GraphNode[]>()
  for (const node of visibleNodes) {
    const group = nodesByLabel.get(node.label) || []
    group.push(node)
    nodesByLabel.set(node.label, group)
  }

  const nodes = visibleNodes.map((n) => {
    const severity = activeNodes.get(n.id)
    const alarm = alarmed.get(n.id)
    const categoryHighlighted = hoveredCategory.value === n.label
    const categoryDimmed = Boolean(hoveredCategory.value) && !categoryHighlighted
    const degreeSize = Math.max(30, Math.min(60, 30 + (visibleEdges.filter(
      (e) => e.source === n.id || e.target === n.id
    ).length) * 5))
    const lane = compactLane.get(laneByLabel.get(n.label) || 0) || 0
    const siblings = nodesByLabel.get(n.label) || [n]
    const row = siblings.findIndex((item) => item.id === n.id)
    const stablePosition = props.stableLayout ? {
      x: 110 + lane * (680 / Math.max(activeLanes.length - 1, 1)),
      y: 100 + (row + 1) * (440 / (siblings.length + 1)),
      fixed: true,
    } : {}
    return ({
    id: n.id,
    name: n.id,
    displayName: n.name,
    category: categories.indexOf(n.label),
    symbolSize: (alarm ? 72 : degreeSize + (severity ? severity * 14 : 0))
      + (categoryHighlighted ? 8 : 0),
    label: {
      show: true,
      formatter: (params: any) => params.data.displayName || params.data.name,
    },
    itemStyle: {
      color: alarm ? '#f04444' : getColor(n.label),
      opacity: categoryDimmed
        ? 0.12
        : hasRuntime && severity === undefined && !alarm
          ? (filtered.has(n.id) ? 0.34 : 0.16)
          : 1,
      borderColor: alarm ? '#7f1d1d' : categoryHighlighted || severity !== undefined ? '#fff' : undefined,
      borderWidth: alarm ? 5 : categoryHighlighted ? 4 : severity !== undefined ? 2 : 0,
      shadowBlur: alarm ? 28 : categoryHighlighted ? 18 : severity !== undefined ? 12 : 0,
      shadowColor: alarm ? '#ef4444' : '#60a5fa',
    },
    value: n.label,
    properties: n.properties,
    runtimeCount: alarm?.count,
    ...stablePosition,
  })})

  const edges = visibleEdges.map((e) => {
    const active = activeEdges.get(`${e.source}->${e.target}`)
    const touchesHoveredCategory = Boolean(hoveredCategory.value) && (
      visibleNodeLabels.get(e.source) === hoveredCategory.value
      || visibleNodeLabels.get(e.target) === hoveredCategory.value
    )
    return ({
    source: e.source,
    target: e.target,
    type: e.type,
    properties: e.properties,
    label: {
      show: true,
      formatter: e.type,
      fontSize: 11,
      color: '#666',
    },
    lineStyle: {
      color: active ? '#f59e0b' : '#aaa',
      opacity: hoveredCategory.value
        ? (touchesHoveredCategory ? 0.7 : 0.04)
        : hasRuntime ? (active ? 1 : 0.1) : 0.6,
      width: active ? 2 + active.severity * 4 : 2,
      curveness: 0.2,
    },
  })})

  return {
    tooltip: {
      trigger: 'item',
      formatter: (params: any) => {
        if (params.dataType === 'node') {
          let html = `<strong>${params.data.displayName || params.data.name}</strong><br/>类型: ${params.data.value}`
          if (params.data.runtimeCount !== undefined) html += `<br/><strong>异常信号: ${params.data.runtimeCount}</strong>`
          if (params.data.properties) {
            for (const [k, v] of Object.entries(params.data.properties)) {
              html += `<br/>${k}: ${v}`
            }
          }
          return html
        }
        return params.data.label?.formatter || ''
      },
    },
    animationDuration: 1500,
    animationDurationUpdate: props.stableLayout ? 250 : 800,
    animationEasingUpdate: 'quinticInOut' as const,
    series: [
      {
        type: 'graph',
        layout: props.stableLayout ? 'none' : 'force',
        data: nodes,
        links: edges,
        categories: categories.map((c) => ({
          name: c,
          itemStyle: { color: getColor(c) },
        })),
        roam: true,
        draggable: true,
        label: {
          show: true,
          position: 'right',
          fontSize: 13,
          fontWeight: 500,
        },
        force: {
          repulsion: 300,
          gravity: 0.1,
          edgeLength: [100, 250],
          layoutAnimation: !props.stableLayout,
        },
        emphasis: {
          focus: 'adjacency',
          lineStyle: { width: 4 },
          label: { fontSize: 16 },
        },
        edgeSymbol: ['circle', 'arrow'],
        edgeSymbolSize: [4, 10],
        lineStyle: {
          opacity: 0.6,
          width: 2,
          curveness: 0.2,
        },
      },
    ],
  }
}

function renderChart() {
  if (!chartRef.value) return
  const { clientWidth, clientHeight } = chartRef.value
  if (clientWidth === 0 || clientHeight === 0) {
    if (renderTimer !== null) {
      window.clearTimeout(renderTimer)
    }
    renderTimer = window.setTimeout(renderChart, 50)
    return
  }
  if (!chart) {
    chart = echarts.init(chartRef.value)
    chart.on('click', (params: any) => {
      if (params.dataType === 'node') {
        const sourceNode = props.nodes.find((node) => node.id === params.data.id)
        if (!sourceNode || hiddenCategories.has(sourceNode.label)) return
        emit('nodeClick', {
          id: sourceNode.id,
          name: sourceNode.name,
          label: sourceNode.label,
          value: sourceNode.label,
          properties: sourceNode.properties || {},
        })
      } else if (params.dataType === 'edge') {
        const edgeType = params.data.type || params.data.label?.formatter
        const sourceEdge = props.edges.find((edge) =>
          edge.source === params.data.source
          && edge.target === params.data.target
          && edge.type === edgeType
        )
        if (!sourceEdge) return
        emit('edgeClick', {
          source: sourceEdge.source,
          target: sourceEdge.target,
          type: sourceEdge.type,
          properties: sourceEdge.properties || {},
        })
      }
    })
  }
  if (props.nodes.length === 0) {
    chart.clear()
    chart.setOption({
      title: {
        text: '暂无图谱数据',
        subtext: '请上传文件以生成知识图谱',
        left: 'center',
        top: 'center',
        textStyle: { fontSize: 20, color: '#909399' },
        subtextStyle: { fontSize: 14, color: '#c0c4cc' },
      },
    })
    return
  }
  chart.setOption(buildOption(), true)
}

function handleResize() {
  chart?.resize()
}

watch(
  () => [props.nodes, props.edges, props.runtimeState],
  () => {
    const currentCategories = new Set(props.nodes.map((node) => node.label))
    let legendChanged = false
    for (const category of hiddenCategories) {
      if (!currentCategories.has(category)) {
        hiddenCategories.delete(category)
        legendChanged = true
      }
    }
    if (hoveredCategory.value && !currentCategories.has(hoveredCategory.value)) {
      hoveredCategory.value = null
    }
    if (legendChanged) legendVersion.value += 1
    nextTick(renderChart)
  },
  { deep: true }
)

onMounted(() => {
  nextTick(renderChart)
  window.addEventListener('resize', handleResize)
})

onUnmounted(() => {
  if (renderTimer !== null) {
    window.clearTimeout(renderTimer)
  }
  window.removeEventListener('resize', handleResize)
  chart?.dispose()
})
</script>

<template>
  <div class="graph-wrapper">
    <div class="graph-legend" aria-label="节点类别">
      <button
        v-for="category in graphCategories"
        :key="category"
        type="button"
        class="legend-item"
        :class="{
          'is-hidden': isCategoryHidden(category),
          'is-hovered': hoveredCategory === category,
        }"
        :aria-pressed="!isCategoryHidden(category)"
        @mouseenter="setHoveredCategory(category)"
        @mouseleave="clearHoveredCategory(category)"
        @mouseover="setHoveredCategory(category)"
        @mouseout="handleCategoryMouseOut($event, category)"
        @pointerenter="setHoveredCategory(category)"
        @pointerleave="clearHoveredCategory(category)"
        @focus="setHoveredCategory(category)"
        @blur="clearHoveredCategory(category)"
        @click="toggleCategory(category)"
      >
        <span class="legend-dot" :style="{ backgroundColor: getColor(category) }"></span>
        <span>{{ category }}</span>
      </button>
    </div>
    <div ref="chartRef" class="graph-container"></div>
  </div>
</template>

<style scoped>
.graph-wrapper {
  position: relative;
  width: 100%;
  height: 100%;
  min-height: 500px;
}

.graph-container {
  width: 100%;
  height: 100%;
  min-height: 500px;
}

.graph-legend {
  position: absolute;
  top: 18px;
  left: 12px;
  z-index: 4;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 5px;
}

.legend-item {
  display: flex;
  align-items: center;
  gap: 9px;
  min-height: 18px;
  padding: 0;
  border: 0;
  background: transparent;
  color: #303133;
  font: inherit;
  font-size: 13px;
  cursor: pointer;
}

.legend-item:focus-visible {
  outline: 2px solid #409eff;
  outline-offset: 2px;
  border-radius: 3px;
}

.legend-item.is-hidden {
  color: #bfc3ca;
}

.legend-item.is-hovered {
  font-weight: 700;
}

.legend-item.is-hidden .legend-dot {
  background-color: #d6d8dc !important;
}

.legend-dot {
  width: 14px;
  height: 14px;
  flex: 0 0 14px;
  border-radius: 50%;
}
</style>
