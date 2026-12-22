<script setup lang="ts">
import { ref, computed, onMounted, watch } from 'vue'
import { Search, FileText, Hospital, Network, Share2 } from 'lucide-vue-next'
import { api, format, warn, type Pair } from './api'
import { autoMethods, referenceMethods, type Dataset, type DialogueOverview } from './dialogue'
import DialogueMetrics from './DialogueMetrics.vue'
import Result from './Result.vue'
import Editor from './Editor.vue'
const props = defineProps<{ lab: number; overview?: DialogueOverview; overviewError?: string }>()
defineEmits<{ retry: [] }>()
const figures = [
  ['records', '问答记录', FileText],
  ['departments', '科室', Hospital],
  ['nodes', '节点', Network],
  ['edges', '关系', Share2],
] as const
const samples: Record<number, string[]> = {
  3: ['高血压有哪些症状？', '糖尿病涉及几种不同症状？', '高血压属于哪个科室？'],
  4: [
    '2020年实际主要完成、使用短信干预的试验有哪些？',
    '2021年实际主要完成、研究手球训练的试验有哪些？',
    '2022年主要完成、研究肉毒毒素的试验？',
  ],
}
const title = [
  '',
  '按药品查询关联反应',
  '选择图算法',
  '查询语料图中的疾病关系',
  '按实际主要完成年份与干预主题检索',
]
const editor = ref(false),
  drugs = ref<Pair[]>([]),
  selected = ref('CID100003672')
const backend = ref('tugraph'),
  mode = ref(['', 'explore', 'pagerank', 'planned', 'GraphRAG'][props.lab])
const dataset = ref<Dataset>('auto')
const automatic = computed(() => props.lab === 3 && dataset.value === 'auto')
const methods = computed(() => automatic.value ? autoMethods : referenceMethods)
const examples = computed(() =>
  automatic.value ? props.overview?.samples || [] : samples[props.lab] || [],
)
const q = ref(examples.value[0] || '')
const loading = ref(false),
  result = ref<any>(),
  recordedMode = ref(''),
  anchor = ref('')
const selectedName = computed(() => drugs.value.find((r) => r[0] === selected.value)?.[1])
watch(examples, (items) => {
  if (automatic.value && !q.value) q.value = items[0] || ''
})
watch([q, mode, backend, dataset], () => {
  if (props.lab === 3) result.value = null
})
function chooseDataset(next: Dataset) {
  if (loading.value || dataset.value === next) return
  dataset.value = next
  backend.value = 'tugraph'
  mode.value = 'planned'
  q.value = examples.value[0] || ''
}
onMounted(async () => {
  if (props.lab < 3)
    try {
      drugs.value = await api('drugs/' + props.lab)
    } catch (e) {
      warn(e)
    }
})
async function submit() {
  if (loading.value) return
  loading.value = true
  result.value = null
  recordedMode.value = mode.value
  anchor.value = selectedName.value || ''
  try {
    result.value =
      props.lab < 3
        ? await api('analysis', { drug: selected.value, action: mode.value })
        : await api('ask', {
            question: q.value.trim(),
            lab: props.lab,
            backend: automatic.value ? 'tugraph' : backend.value,
            mode: props.lab === 3 ? mode.value : 'planned',
            ...(props.lab === 3 ? { dataset: dataset.value } : {}),
          })
  } catch (e) {
    warn(e)
  } finally {
    loading.value = false
  }
}
</script>
<template>
  <section :id="lab === 3 ? 'dialogue-query' : undefined">
    <div v-if="lab === 1" class="tabs">
      <button :class="{ on: !editor }" @click="editor = false">样本图查询</button
      ><button :class="{ on: editor }" @click="editor = true">练习图编辑</button>
    </div>
    <template v-if="lab === 3">
      <div class="tabs datasets" aria-label="语料图选择">
        <button id="dataset-auto" :class="{ on: automatic }" :aria-pressed="automatic"
          :disabled="loading" @click="chooseDataset('auto')">自动语料图</button>
        <button id="dataset-reference" :class="{ on: !automatic }" :aria-pressed="!automatic"
          :disabled="loading" @click="chooseDataset('reference')">参考图 · 11 条标注</button>
      </div>
      <template v-if="automatic">
        <div v-if="overview" class="graph-counts">
          <div v-for="[field, label, icon] in figures" :key="field">
            <component :is="icon" /><strong>{{ format(overview.graph[field]) }}</strong>{{ label }}
          </div>
        </div>
        <p v-else-if="overviewError" class="error">
          自动图概览暂不可用。{{ overviewError }}
          <button type="button" @click="$emit('retry')">重新加载</button>
        </p>
        <p v-else>正在加载语料图规模和示例问题…</p>
      </template>
      <p v-else>参考图由人工整理的问答片段构建。可切换 TuGraph 和 Neo4j，核对同一问题的结果与原句。</p>
    </template>
    <Editor v-if="editor" />
    <form v-else @submit.prevent="submit">
      <h3>{{ automatic ? '查询标题中的共现关系' : title[lab] }}</h3>
      <div class="controls">
        <el-select v-if="lab === 2" v-model="mode" aria-label="图算法">
          <el-option value="pagerank" label="PageRank 中心性" /><el-option
            value="node2vec"
            label="Node2Vec 近邻"
          />
        </el-select>
        <el-select
          v-if="lab === 1 || mode === 'node2vec'"
          v-model="selected"
          filterable
          aria-label="药品"
        >
          <el-option v-for="[id, name] in drugs" :key="id" :value="id" :label="name" />
        </el-select>
        <el-select v-if="lab >= 3" v-model="backend" aria-label="数据库"
          :class="{ fixed: automatic }" :disabled="loading || automatic">
          <el-option value="tugraph" label="TuGraph" />
          <el-option v-if="!automatic" value="neo4j" label="Neo4j" />
        </el-select>
        <el-select v-if="lab === 3" :key="dataset" v-model="mode" aria-label="查询方式" :disabled="loading">
          <el-option v-for="[value, label] in methods" :key="value" :value="value" :label="label" />
        </el-select>
        <el-input v-if="lab >= 3" v-model="q" maxlength="400" placeholder="输入中文问题"
          aria-label="中文问题" :disabled="loading" clearable />
        <el-button
          native-type="submit"
          type="primary"
          :loading="loading"
          :disabled="lab >= 3 && !q.trim()"
          ><Search />{{ lab === 2 ? '运行分析' : '查询' }}</el-button
        >
      </div>
      <div class="examples" v-if="lab >= 3 && examples.length">
        <button type="button" v-for="s in examples" :key="s" :disabled="loading"
          :class="{ chosen: lab === 3 && q === s }" @click="q = s">{{ s }}</button>
      </div>
      <p v-if="automatic && mode === 'semantic'">
        模型选择查询路径，并决定列出结果或统计数量。程序按图结构生成只读查询，不用关键词修正模型的选择。
      </p>
      <p v-if="automatic && mode === 'adaptive'">
        先用规则匹配查询路径。只有问题在支持范围内且规则无法确定路径时，才调用模型进行语义选路。
      </p>
      <p v-if="automatic" class="notice">自动图使用 TuGraph。标题中的共现关系不能用于诊断或用药决策。</p>
      <p v-if="lab === 2">
        {{
          mode === 'pagerank'
            ? '在 TuGraph 全量 SIDER 图上执行 30 轮 PageRank。'
            : '在已训练的 64 维向量上计算近邻，回查共同反应。首次使用请在数据集管理中训练向量。'
        }}
      </p>
    </form>
  </section>
  <section id="lab-result" v-if="result && !editor" aria-live="polite">
    <div class="sectionhead">
      <h2>运行结果</h2>
      <small>记录 #{{ result.record_id }}　{{ result.elapsed_ms }} ms</small>
    </div>
    <Result :result="result" :mode="recordedMode" :drug="anchor" />
  </section>
  <DialogueMetrics v-if="automatic && overview" :overview="overview" />
</template>

<style scoped>
.datasets button {
  font-weight: 600;
  font-size: 15px;
}
.graph-counts {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 22px;
}
.graph-counts > div {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 14px;
  background: #f5f8fe;
  border-radius: 9px;
  color: var(--muted);
  font-size: 13px;
}
.graph-counts strong {
  font-size: 20px;
  color: #1c3356;
  font-variant-numeric: tabular-nums;
}
.graph-counts svg {
  color: var(--blue);
}
.fixed :deep(.el-select__selected-item) {
  color: #344868;
}
.examples button.chosen,
.examples button:hover {
  color: var(--blue);
  border-color: #bacbfb;
  background: #f4f7ff;
}
.notice {
  margin: 0;
}
@media (max-width: 780px) {
  .graph-counts {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .graph-counts > div {
    padding: 10px;
    flex-wrap: wrap;
    gap: 5px;
  }
  .graph-counts strong {
    font-size: 17px;
  }
}
</style>
