<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { Search } from 'lucide-vue-next'
import { api, warn, type Pair } from './api'
import Result from './Result.vue'
import Editor from './Editor.vue'
const props = defineProps<{ lab: number }>()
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
const q = ref(samples[props.lab]?.[0] || '')
const loading = ref(false),
  result = ref<any>(),
  recordedMode = ref(''),
  anchor = ref('')
const selectedName = computed(() => drugs.value.find((r) => r[0] === selected.value)?.[1])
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
            question: q.value,
            lab: props.lab,
            backend: backend.value,
            mode: props.lab === 3 ? mode.value : 'planned',
          })
  } catch (e) {
    warn(e)
  } finally {
    loading.value = false
  }
}
</script>
<template>
  <section>
    <div v-if="lab === 1" class="tabs">
      <button :class="{ on: !editor }" @click="editor = false">样本图查询</button
      ><button :class="{ on: editor }" @click="editor = true">练习图编辑</button>
    </div>
    <Editor v-if="editor" />
    <form v-else @submit.prevent="submit">
      <h3>{{ title[lab] }}</h3>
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
        <el-select v-if="lab >= 3" v-model="backend" aria-label="数据库">
          <el-option value="tugraph" label="TuGraph" /><el-option value="neo4j" label="Neo4j" />
        </el-select>
        <el-select v-if="lab === 3" v-model="mode" aria-label="查询方式">
          <el-option value="planned" label="意图与模板" /><el-option
            value="schema"
            label="结构感知生成"
          />
          <el-option value="plain" label="直接生成" /><el-option value="keyword" label="关键词基线" />
        </el-select>
        <el-input v-if="lab >= 3" v-model="q" maxlength="400" placeholder="输入中文问题" clearable />
        <el-button
          native-type="submit"
          type="primary"
          :loading="loading"
          :disabled="lab >= 3 && !q.trim()"
          ><Search />{{ lab === 2 ? '运行分析' : '查询' }}</el-button
        >
      </div>
      <div class="examples" v-if="lab >= 3">
        <button type="button" v-for="s in samples[lab]" :key="s" @click="q = s">{{ s }}</button>
      </div>
      <p v-if="lab === 2">
        {{
          mode === 'pagerank'
            ? '在 TuGraph 全量 SIDER 图上执行 30 轮 PageRank。'
            : '在已训练的 64 维向量上计算近邻，回查共同反应。首次使用请在数据集管理中训练向量。'
        }}
      </p>
    </form>
  </section>
  <section v-if="result && !editor">
    <div class="sectionhead">
      <h2>运行结果</h2>
      <small>记录 #{{ result.record_id }}　{{ result.elapsed_ms }} ms</small>
    </div>
    <Result :result="result" :mode="recordedMode" :drug="anchor" />
  </section>
</template>
