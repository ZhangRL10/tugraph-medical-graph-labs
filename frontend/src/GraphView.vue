<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount, watch } from 'vue'
import { Minus, Plus, Maximize2 } from 'lucide-vue-next'
import type { Graph } from '@antv/g6'
import type { Pair } from './api'

const props = defineProps<{ pairs: Pair[]; focus?: string }>()
const host = ref<HTMLElement>()
const picked = ref('')
let graph: Graph | undefined
let observer: ResizeObserver
let serial = 0
async function draw() {
  const current = ++serial
  const { Graph } = await import('@antv/g6')
  if (current !== serial || !host.value || !host.value.clientWidth) return
  graph?.destroy()
  picked.value = ''
  const width = host.value.clientWidth,
    height = host.value.clientHeight
  const all = Array.from(new Set(props.pairs.map((p) => p[0])))
  const roots = props.focus
    ? [props.focus]
    : ['ibuprofen', 'naproxen', 'omeprazole'].filter((k) => all.includes(k))
  if (!roots.length) return
  const nodes: any[] = [],
    edges: any[] = []
  const positions = new Map<string, number[]>()
  function node(name: string, x: number, y: number, drug = false) {
    const id = (drug ? 'd:' : 'r:') + name
    const size = drug ? 34 : 15
    positions.set(id, [x, y])
    nodes.push({
      id,
      style: {
        x: x * width,
        y: y * height,
        size,
        fill: drug ? '#4667e9' : '#10ad96',
        stroke: drug ? '#dfe6ff' : '#c6f4ea',
        lineWidth: drug ? 6 : 3,
        labelText: name.length > 19 ? name.slice(0, 17) + '…' : name,
        labelPlacement: 'bottom',
        labelOffsetY: 5,
        labelFontSize: drug ? 13 : 11,
        labelFontWeight: drug ? 650 : 450,
        labelFill: drug ? '#2542a6' : '#364962',
      },
    })
  }
  const sorted = (a: string, b: string) => a.length - b.length || a.localeCompare(b)
  const reactions = [...new Set(props.pairs.map((p) => p[1]))].sort(sorted)
  const groups = roots.map((k) => new Set(props.pairs.filter((p) => p[0] === k).map((p) => p[1])))
  if (props.focus || width < 490 || roots.length < 3) {
    node(roots[0], 0.5, 0.45, true)
    const ring = [...groups[0]].sort(sorted).slice(0, width < 490 ? 8 : 12)
    ring.forEach((name, i) => {
      const theta = (i * 2 * Math.PI) / ring.length
      node(name, 0.5 + 0.36 * Math.cos(theta), 0.45 + 0.35 * Math.sin(theta))
    })
  } else {
    const centers = [
      [0.23, 0.36],
      [0.77, 0.36],
      [0.5, 0.72],
    ]
    const outer = [
      [
        [0.085, 0.15],
        [0.28, 0.09],
        [0.07, 0.49],
        [0.18, 0.69],
      ],
      [
        [0.915, 0.15],
        [0.72, 0.09],
        [0.93, 0.49],
        [0.82, 0.69],
      ],
      [
        [0.31, 0.86],
        [0.69, 0.86],
        [0.5, 0.9],
      ],
    ]
    const bridges = [
      [0.5, 0.19],
      [0.34, 0.56],
      [0.66, 0.56],
      [0.5, 0.4],
    ]
    roots.forEach((root, i) => {
      node(root, centers[i][0], centers[i][1], true)
      const unique = reactions.filter(
        (r) => groups[i].has(r) && groups.filter((g) => g.has(r)).length === 1,
      )
      outer[i].forEach(([x, y], j) => {
        if (unique[j]) node(unique[j], x, y)
      })
    })
    ;[
      [0, 1],
      [0, 2],
      [1, 2],
      [0, 1, 2],
    ].forEach((indices, i) => {
      const r = reactions.find((k) => groups.every((g, j) => g.has(k) === indices.includes(j)))
      if (r) node(r, bridges[i][0], bridges[i][1])
    })
  }
  for (const [d, r] of props.pairs) {
    if (positions.has('d:' + d) && positions.has('r:' + r))
      edges.push({ source: 'd:' + d, target: 'r:' + r })
  }
  graph = new Graph({
    container: host.value,
    width,
    height,
    animation: false,
    data: { nodes, edges },
    edge: { style: { stroke: '#a7bbdb', lineWidth: 1.35, endArrow: true, endArrowSize: 5 } },
    behaviors: ['drag-canvas', 'zoom-canvas', 'drag-element', 'hover-activate'],
  })
  graph.on('node:click', (e) => {
    if ('target' in e && e.target && 'id' in e.target) picked.value = String(e.target.id).slice(2)
  })
  await graph.render()
}
onMounted(() => {
  observer = new ResizeObserver(draw)
  observer.observe(host.value!)
})
watch(() => [props.pairs, props.focus], draw)
onBeforeUnmount(() => {
  serial++
  observer.disconnect()
  graph?.destroy()
})
</script>
<template>
  <div class="canvas">
    <div ref="host" class="graph"></div>
    <div class="graphcontrols">
      <button title="放大" @click="graph?.zoomBy(1.25)"><Plus /></button>
      <button title="缩小" @click="graph?.zoomBy(0.8)"><Minus /></button>
      <button title="重置视图" @click="draw"><Maximize2 /></button>
    </div>
    <span v-if="picked" class="picked">{{ picked }}</span>
  </div>
</template>
