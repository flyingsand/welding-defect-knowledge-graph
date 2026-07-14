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

const props = defineProps<{
  nodes: GraphNode[]
  edges: GraphEdge[]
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

  const nodes = props.nodes.map((n) => ({
    id: n.id,
    name: n.id,
    displayName: n.name,
    category: categories.indexOf(n.label),
    symbolSize: Math.max(30, Math.min(60, 30 + (props.edges.filter(
      (e) => e.source === n.id || e.target === n.id
    ).length) * 5)),
    label: {
      show: true,
      formatter: (params: any) => params.data.displayName || params.data.name,
    },
    itemStyle: { color: getColor(n.label) },
    value: n.label,
    properties: n.properties,
  }))

  const edges = props.edges.map((e) => ({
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
      color: '#aaa',
      curveness: 0.2,
    },
  }))

  return {
    tooltip: {
      trigger: 'item',
      formatter: (params: any) => {
        if (params.dataType === 'node') {
          let html = `<strong>${params.data.displayName || params.data.name}</strong><br/>类型: ${params.data.value}`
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
    animationEasingUpdate: 'quinticInOut' as const,
    series: [
      {
        type: 'graph',
        layout: 'force',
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
          layoutAnimation: true,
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
  () => [props.nodes, props.edges],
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
