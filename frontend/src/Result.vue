<script setup lang="ts">
import { computed } from 'vue'
import Bars from './Bars.vue'
import GraphView from './GraphView.vue'
import { dialogueMethodName } from './dialogue'
const props = defineProps<{ result: Record<string, any>; mode: string; drug?: string }>()
const x = computed(() => props.result)
const automatic = computed(() => x.value.dataset === 'auto')
const method = computed(() => dialogueMethodName(props.mode))
const citations = computed(() => Object.entries(x.value.sources || {}))
const intents: Record<string, string> = {
  symptoms: '查询症状',
  exams: '查询检查',
  drugs: '查询提及的药品',
  reverse: '按症状反查疾病',
  via: '经疾病反查检查',
  unsupported: '超出范围',
}
const generation = computed(() => {
  const row = x.value
  const adaptive = props.mode === 'adaptive'
  if (adaptive) {
    if (row.route === 'rule') return '规则已匹配，未调用模型'
    const calledModel = row.route ? row.route === 'model' : Object.keys(row.usage || {}).length > 0
    if (!calledModel) return ''
  }
  if (props.mode === 'semantic' || adaptive) {
    if (!row.decision) return adaptive ? '规则未确定路径，已调用模型' : ''
    const choice = (adaptive ? '规则未确定路径，' : '') + '模型选择「' + row.decision + '」'
    return row.query && row.query !== 'NO_EVIDENCE'
      ? choice + ' → 程序按图结构生成只读查询'
      : choice
  }
  if (row.model_intent) {
    const chosen = intents[row.model_intent] || row.model_intent
    const final = intents[row.intent] || row.intent
    const correction = row.corrected ? ' → 依据问题用词与实体类型修正为「' + final + '」' : ''
    return '模型识别为「' + chosen + '」' + correction +
      (row.query === 'NO_EVIDENCE' ? '' : ' → 套用查询模板')
  }
  if (row.query === 'NO_EVIDENCE' && !Object.keys(row.usage || {}).length)
    return '规则检查未找到可执行的查询'
  if (props.mode === 'keyword') return '按关键词匹配查询模板'
  if (props.mode === 'guided')
    return '向模型提供图结构、查询示例、实体与返回格式提示，由模型生成查询或拒答'
  if (props.mode === 'schema') return '向模型提供图结构说明，由模型直接生成查询或拒答'
  if (props.mode === 'plain') return '未提供图结构说明，由模型直接生成查询或拒答'
  return ''
})
const bars = computed<[string, number][]>(
  () => x.value.rows?.map((r: any[]) => [r[1], +r[2].toFixed(7)]) || [],
)
</script>
<template>
  <div class="result">
    <p v-if="x.detail || x.failure || x.error" class="error">{{ x.detail || x.error || x.failure }}</p>
    <template v-if="x.reactions">
      <h3>{{ drug }} · {{ x.reactions.length }} 种关联反应</h3>
      <small>图中展示部分关联，点击节点可查看全名。</small>
      <GraphView
        :pairs="x.reactions.map((r: string[]) => [drug || 'Drug', r[1]])"
        :focus="drug || 'Drug'"
      />
      <details>
        <summary>查看全部反应与概念编号</summary>
        <div class="scroll">
          <p v-for="r in x.reactions" :key="r[0]">{{ r[0] }}　{{ r[1] }}</p>
        </div>
      </details>
      <h3>样本药品关联反应数前五名</h3>
      <Bars :items="x.ranking" />
    </template>
    <template v-else-if="x.rows && ['pagerank', 'node2vec'].includes(mode)">
      <h3>{{ x.anchor ? x.anchor + ' 的五个近邻 · 余弦相似度' : 'TuGraph PageRank · 30 轮迭代' }}</h3>
      <Bars :items="bars" />
      <div v-if="x.anchor">
        <details v-for="row in x.rows" :key="row[0]">
          <summary>{{ row[1] }}　共有 {{ row[3] }} 种反应　Jaccard {{ row[4].toFixed(4) }}</summary>
          <p class="scroll">{{ row[5].join('、') }}</p>
        </details>
      </div>
    </template>
    <template v-else-if="x.rows">
      <h3 v-if="method">{{ automatic ? '自动语料图' : '参考图' }} · {{ method }}</h3>
      <h3 v-else>查询结果</h3>
      <template v-if="automatic">
        <p v-if="generation" class="generation">{{ generation }}</p>
        <small>结果仅表示问答标题中的共现关系，不构成医疗建议。</small>
      </template>
      <p v-if="!x.rows.length">
        {{
          x.reason ||
          (x.status === 'rejected' ? '生成的查询未通过验证' : '当前图谱没有可引用的记录')
        }}
      </p>
      <div v-if="x.rows.length" :class="{ 'row-list': automatic }">
        <div class="answer" v-for="(r, i) in x.rows" :key="i">{{ r.join('　') }}</div>
      </div>
      <div class="sources" v-if="citations.length">
        <h3>{{ automatic ? '证据标题' : '语料证据' }} · {{ citations.length }} 条</h3>
        <div class="scroll">
          <div class="source" v-for="[key, source] in citations" :key="key">
            <strong>{{ key }}</strong>
            <span>{{ source }}</span>
          </div>
        </div>
      </div>
    </template>
    <template v-else-if="x.answers">
      <h3>研究登记 · {{ x.answers.length }} 项</h3>
      <p v-if="!x.answers.length">当前窗口没有符合条件的登记证据</p>
      <div class="answer" v-for="r in x.answers" :key="r.id">
        <a :href="r.url" target="_blank" rel="noopener">{{ r.id }} ↗</a>　{{ r.title }}
        <p>{{ r.primary.date }} · {{ r.primary.type }} · {{ r.interventions.join(' / ') }}</p>
        <small>{{ r.field }} · {{ r.text }}</small>
      </div>
      <p>{{ x.start }}—{{ x.end }} 年 · 时间候选 {{ x.graph_ids.length }} 项 · {{ x.tokens }} tokens</p>
      <small>{{ x.terms }}</small>
    </template>
    <pre v-else-if="!x.detail">{{ JSON.stringify(x, null, 2) }}</pre>
    <details v-if="x.query || x.attempts || x.ranking_query">
      <summary>查看 Cypher 与执行记录</summary>
      <p v-if="x.query === 'NO_EVIDENCE'">未执行数据库查询。</p>
      <pre
        v-else
        >{{ x.query || x.attempts.map((a: any) => a.query).join('\n')
        }}{{ x.ranking_query ? '\n' + x.ranking_query : '' }}</pre
      >
    </details>
  </div>
</template>

<style scoped>
.generation {
  color: #29466d;
  border-left: 3px solid #5273ed;
  padding-left: 10px;
}
.row-list {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin: 14px 0;
  max-height: 210px;
  overflow: auto;
}
.row-list .answer {
  padding: 7px 12px;
  margin: 0;
  font-size: 13px;
  color: #244fa7;
}
.source {
  display: flex;
  align-items: baseline;
  gap: 12px;
  padding: 9px 0;
  line-height: 1.7;
  font-size: 13px;
}
.source + .source {
  border-top: 1px solid var(--border);
}
.source strong {
  padding: 1px 7px;
  border-radius: 5px;
  background: #e9f7f4;
  color: #087968;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
</style>
