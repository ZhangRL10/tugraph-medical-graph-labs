<script setup lang="ts">
import { computed } from 'vue'
import { CheckCheck, ScanSearch } from 'lucide-vue-next'
import {
  adaptiveMethod, benchmarkMethods, qualityMetrics, semanticMethod, type DialogueOverview,
} from './dialogue'

const props = defineProps<{ overview: DialogueOverview }>()
const scores = computed(() => props.overview.quality)
const tests = computed(() => props.overview.evaluation)
const comparison = computed(() => props.overview.robustness)
const generalization = computed(() => props.overview.generalization)
const controls = [
  ['cues_only', '仅规则与模板'],
  benchmarkMethods[0],
] as const
const comparisonMethods = [...controls, benchmarkMethods[1]] as const
const generalizationMethods = [...controls, semanticMethod, adaptiveMethod] as const
const generalizationRows = computed(() =>
  generalizationMethods.flatMap(([mode, label]) => {
    const counts = generalization.value?.methods[mode]
    return counts ? [{ mode, label, counts }] : []
  }),
)
const scoredMethods = computed(() =>
  benchmarkMethods.flatMap(([mode, label]) => {
    const correct = tests.value.correct[mode]
    return correct == null ? [] : [{ mode, label, correct }]
  }),
)
const percent = (value: number) => Number((value * 100).toFixed(2)) + '%'
</script>

<template>
  <section id="dialogue-metrics">
    <div class="sectionhead">
      <h2>自动语料图 · 质量与问答评测</h2>
      <a href="/api/dialogue/overview" target="_blank">查看数据 ↗</a>
    </div>
    <div class="assessments">
      <div>
        <div class="metric-title">
          <h3><ScanSearch />图谱质量</h3>
          <strong class="score">综合得分 Q　{{ scores.Q.toFixed(4) }}</strong>
        </div>
        <div class="quality">
          <div v-for="[key, name] in qualityMetrics" :key="key">
            <div class="metric-row">
              <span><b>{{ key }}</b>{{ name }}</span>
              <strong>{{ key === 'R' ? scores[key].toFixed(4) : percent(scores[key]) }}</strong>
            </div>
            <div class="track"><i :style="{ width: percent(scores[key]) }"></i></div>
          </div>
        </div>
        <p>R 来自独立的关系抽取参考集。V 统计抽样限额前，检出候选关系的标题占全部标题的比例。</p>
      </div>
      <div>
        <div class="metric-title">
          <h3><CheckCheck />问答正确题数</h3>
          <small>TuGraph · {{ tests.total }} 题</small>
        </div>
        <div class="methods" v-if="tests.total > 0">
          <div class="method" v-for="{ mode, label, correct } in scoredMethods" :key="mode"
            :data-method="mode">
            <span>{{ label }}</span>
            <div class="track">
              <i :style="{ width: percent(correct / tests.total) }"></i>
            </div>
            <strong>{{ correct }} / {{ tests.total }}</strong>
          </div>
        </div>
        <p v-else>当前批次暂未提供问答评测。</p>
        <p>
          <template v-if="tests.corrected != null">
            组合方法修正了 {{ tests.corrected }} 题的模型意图。
          </template>
          <template v-if="tests.correct.intent_only != null">
            取消措辞纠偏后，按原模型意图回放答对 {{ tests.correct.intent_only }} / {{ tests.total }} 题。
          </template>
          各方法共用自动图题集，与参考图分开计分。
        </p>
      </div>
    </div>
    <div v-if="comparison" class="robustness" id="dialogue-robustness">
      <div>
        <h3>无模型消融与改写对照</h3>
        <p>
          本次在不调用模型的条件下，仅用规则与模板答对
          <strong>{{ comparison.cues_only.original_48 }} / 48</strong> 题。
          另从原题中选取 21 道，比较改写前后的正确题数。
        </p>
      </div>
      <table aria-label="三种方法在原题与改写题上的正确题数">
        <thead>
          <tr>
            <th scope="col">方法</th>
            <th scope="col">全部原题</th>
            <th scope="col">配对原题</th>
            <th scope="col">改写题</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="[mode, label] in comparisonMethods" :key="mode" :data-control="mode">
            <th scope="row">{{ label }}</th>
            <td>{{ comparison[mode].original_48 }} / 48</td>
            <td>{{ comparison[mode].paired_21 }} / 21</td>
            <td>{{ comparison[mode].paraphrased_21 }} / 21</td>
          </tr>
        </tbody>
      </table>
    </div>
    <div v-if="generalization" class="robustness" id="dialogue-generalization">
      <div>
        <h3>语义选路 · 同题改写挑战</h3>
        <p>
          两列分别统计原题和挑战题的正确题数。挑战题只改变问法，保留原题题意，不计作新增的独立任务。
        </p>
        <p v-if="generalization.calls?.adaptive">
          按需模式在原题中调用模型 <strong>{{ generalization.calls.adaptive.original }}</strong> 次，
          在挑战题中调用 <strong>{{ generalization.calls.adaptive.challenge }}</strong> 次。
        </p>
      </div>
      <table aria-label="各方法在原题与挑战题上的正确题数">
        <thead>
          <tr>
            <th scope="col">方法</th>
            <th scope="col">原题</th>
            <th scope="col">挑战题</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="{ mode, label, counts } in generalizationRows" :key="mode" :data-generalization="mode">
            <th scope="row">{{ label }}</th>
            <td>{{ counts.original }} / {{ generalization.original }}</td>
            <td>{{ counts.challenge }} / {{ generalization.challenge }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<style scoped>
.assessments {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  margin-top: 20px;
  border-top: 1px solid var(--border);
  padding-top: 20px;
  gap: 26px;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
.assessments > div + div {
  border-left: 1px solid var(--border);
  padding-left: 26px;
}
.metric-title,
.metric-row,
h3 {
  display: flex;
  align-items: center;
  gap: 7px;
}
h3 {
  font-size: 15px;
  margin: 0;
}
h3 svg {
  color: var(--blue);
}
.metric-title,
.metric-row {
  justify-content: space-between;
}
.metric-title {
  min-height: 28px;
  flex-wrap: wrap;
  margin-bottom: 18px;
}
.score {
  color: #087968;
  background: #e6f8f1;
  padding: 5px 10px;
  border-radius: 7px;
}
.quality {
  display: grid;
  gap: 17px 24px;
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.metric-row {
  margin-bottom: 8px;
}
.metric-row b {
  display: inline-block;
  color: #087968;
  min-width: 17px;
}
.track {
  height: 7px;
  border-radius: 6px;
  background: #edf1f8;
  overflow: hidden;
}
.track i {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: #22ad96;
}
.method {
  display: grid;
  grid-template-columns: 90px minmax(0, 1fr) 62px;
  align-items: center;
  gap: 12px;
}
.method + .method {
  margin-top: 14px;
}
.method strong {
  text-align: right;
}
.method .track {
  height: 10px;
}
.method .track i {
  background: #5273ed;
}
.assessments p {
  margin: 18px 0 0;
  font-size: 12px;
}
.robustness {
  display: grid;
  grid-template-columns: minmax(220px, 1fr) minmax(410px, 1.8fr);
  align-items: center;
  gap: 22px;
  border-top: 1px solid var(--border);
  margin-top: 14px;
  padding-top: 14px;
}
.robustness p {
  margin: 7px 0 0;
}
.robustness strong {
  color: var(--blue);
}
.robustness table {
  margin: 0;
  font-variant-numeric: tabular-nums;
}
.robustness th,
.robustness td {
  text-align: center;
  padding: 5px 7px;
}
.robustness th:first-child {
  text-align: left;
}
.robustness tbody th,
.robustness tbody tr:hover {
  background: transparent;
  color: inherit;
}
.robustness tbody tr {
  cursor: default;
}
.robustness tbody tr[data-control='cues_only'],
.robustness tbody tr[data-generalization='semantic'] {
  color: #2851cf;
  background: #f1f5ff;
}
@media (max-width: 780px) {
  .robustness {
    grid-template-columns: 1fr;
    gap: 10px;
    overflow: auto;
  }
  .robustness th,
  .robustness td {
    font-size: 12px;
    padding: 5px 2px;
  }
}
@media (max-width: 1160px) {
  .assessments {
    grid-template-columns: 1fr;
    gap: 20px;
  }
  .assessments > div + div {
    padding: 20px 0 0;
    border: none;
    border-top: 1px solid var(--border);
  }
}
@media (max-width: 520px) {
  .quality {
    grid-template-columns: 1fr;
  }
  .sectionhead {
    flex-wrap: wrap;
  }
}
</style>
