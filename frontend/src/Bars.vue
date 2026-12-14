<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount, watch } from 'vue'
import { init, use, type ECharts } from 'echarts/core'
import { BarChart } from 'echarts/charts'
import { CanvasRenderer } from 'echarts/renderers'
import { GridComponent, TooltipComponent } from 'echarts/components'
use([BarChart, CanvasRenderer, GridComponent, TooltipComponent])
const props = defineProps<{ items: [string, number][] }>()
const el = ref<HTMLElement>()
let chart: ECharts
let observer: ResizeObserver
function draw() {
  chart.setOption({
    animation: false,
    grid: { left: 115, top: 8, bottom: 8, right: 68 },
    tooltip: { trigger: 'axis', renderMode: 'richText' },
    xAxis: { type: 'value', show: false },
    yAxis: {
      type: 'category',
      inverse: true,
      axisLabel: { color: '#344868', fontSize: 12 },
      axisLine: { show: false },
      axisTick: { show: false },
      data: props.items.map((x) => x[0]),
    },
    series: [
      {
        type: 'bar',
        barWidth: 13,
        showBackground: true,
        backgroundStyle: { color: '#eff3f9', borderRadius: 5 },
        label: { show: true, position: 'right', color: '#32466a' },
        itemStyle: { color: '#5273ed', borderRadius: 5 },
        data: props.items.map((x) => x[1]),
      },
    ],
  })
}
onMounted(() => {
  chart = init(el.value!)
  draw()
  observer = new ResizeObserver(() => chart.resize())
  observer.observe(el.value!)
})
watch(() => props.items, draw)
onBeforeUnmount(() => {
  observer.disconnect()
  chart.dispose()
})
</script>
<template><div ref="el" style="height: 235px"></div></template>
