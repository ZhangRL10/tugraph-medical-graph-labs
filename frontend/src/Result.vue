<script setup lang="ts">
import { computed } from 'vue'
import Bars from './Bars.vue'
import GraphView from './GraphView.vue'
const props = defineProps<{ result: Record<string, any>; mode: string; drug?: string }>()
const x = computed(() => props.result)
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
      <h3>查询结果</h3>
      <p v-if="!x.rows.length">
        {{ x.status === 'rejected' ? '生成的查询未通过验证' : '当前图谱没有可引用的记录' }}
      </p>
      <div class="answer" v-for="r in x.rows" :key="r.join()">{{ r.join('　') }}</div>
      <h3 v-if="Object.keys(x.sources || {}).length">语料证据</h3>
      <p v-for="(source, key) in x.sources" :key="key">
        <strong>{{ key }}</strong
        >　{{ source }}
      </p>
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
      <pre
        >{{ x.query || x.attempts.map((a: any) => a.query).join('\n')
        }}{{ x.ranking_query ? '\n' + x.ranking_query : '' }}</pre
      >
    </details>
  </div>
</template>
