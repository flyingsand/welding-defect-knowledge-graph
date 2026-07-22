<script setup lang="ts">
import { ref, watch, onMounted, onUnmounted, nextTick } from 'vue'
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

function buildOption(): EChartsOption {
  const categories = [...new Set(props.nodes.map((n) => n.label))]
  const hasRuntime = Boolean(props.runtimeState)
  const activeNodes = new Map((props.runtimeState?.active_nodes || []).map((item) => [item.id, item.severity]))
  const alarmed = new Map((props.runtimeState?.defects || []).filter((item) => item.alarmed).map((item) => [item.id, item]))
  const filtered = new Set((props.runtimeState?.filtered || []).map((item) => item.node_id))
  const activeEdges = new Map((props.runtimeState?.active_edges || []).map((item) => [`${item.source}->${item.target}`, item]))

  const laneOrder = ['DataType', 'Checker', 'DetectionMethod', 'Anomaly', 'Feature', 'WeldingDefect']
  const laneByLabel = new Map<string, number>()
  for (const label of categories) {
    const preferred = laneOrder.indexOf(label)
    laneByLabel.set(label, preferred >= 0 ? preferred : laneByLabel.size)
  }
  const activeLanes = [...new Set([...laneByLabel.values()])].sort((a, b) => a - b)
  const compactLane = new Map(activeLanes.map((lane, index) => [lane, index]))
  const nodesByLabel = new Map<string, GraphNode[]>()
  for (const node of props.nodes) {
    const group = nodesByLabel.get(node.label) || []
    group.push(node)
    nodesByLabel.set(node.label, group)
  }

  const nodes = props.nodes.map((n) => {
    const severity = activeNodes.get(n.id)
    const alarm = alarmed.get(n.id)
    const degreeSize = Math.max(30, Math.min(60, 30 + (props.edges.filter(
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
    symbolSize: alarm ? 72 : degreeSize + (severity ? severity * 14 : 0),
    label: {
      show: true,
      formatter: (params: any) => params.data.displayName || params.data.name,
    },
    itemStyle: {
      color: alarm ? '#f04444' : getColor(n.label),
      opacity: hasRuntime && severity === undefined && !alarm ? (filtered.has(n.id) ? 0.34 : 0.16) : 1,
      borderColor: alarm ? '#7f1d1d' : severity !== undefined ? '#fff' : undefined,
      borderWidth: alarm ? 5 : severity !== undefined ? 2 : 0,
      shadowBlur: alarm ? 28 : severity !== undefined ? 12 : 0,
      shadowColor: alarm ? '#ef4444' : '#60a5fa',
    },
    value: n.label,
    properties: n.properties,
    runtimeCount: alarm?.count,
    ...stablePosition,
  })})

  const edges = props.edges.map((e) => {
    const active = activeEdges.get(`${e.source}->${e.target}`)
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
      opacity: hasRuntime ? (active ? 1 : 0.1) : 0.6,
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
    legend: {
      data: categories.map((c) => ({
        name: c,
        icon: 'circle',
      })),
      orient: 'vertical',
      left: 10,
      top: 20,
      textStyle: { fontSize: 13 },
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
        emit('nodeClick', {
          ...params.data,
          name: params.data.displayName || params.data.name,
        })
      } else if (params.dataType === 'edge') {
        emit('edgeClick', {
          source: params.data.source,
          target: params.data.target,
          type: params.data.type || params.data.label?.formatter,
          properties: params.data.properties || {},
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
  <div ref="chartRef" class="graph-container"></div>
</template>

<style scoped>
.graph-container {
  width: 100%;
  height: 100%;
  min-height: 500px;
}
</style>
