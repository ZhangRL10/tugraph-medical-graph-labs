<script setup lang="ts">
import { ref, onMounted, computed } from 'vue'
import { ElMessage } from 'element-plus'
import {
  Network,
  LayoutDashboard,
  Share2,
  ChartNoAxesCombined,
  MessagesSquare,
  ClipboardPlus,
  History,
  Database,
  BookOpen,
  ArrowRight,
  ChevronRight,
  Menu,
  UserRound,
  LogOut,
  RefreshCw,
  Search,
  ArrowUpRight,
  Boxes,
} from 'lucide-vue-next'
import GraphView from './GraphView.vue'
import Lab from './Lab.vue'
import Result from './Result.vue'
import Bars from './Bars.vue'
import DialogueMetrics from './DialogueMetrics.vue'
import { dialogueMethodName, referenceMethods, useDialogueOverview } from './dialogue'
import { api, format, when, warn, labs, names, statuses, type Row, type Pair } from './api'

const icons = [
  LayoutDashboard,
  Share2,
  ChartNoAxesCombined,
  MessagesSquare,
  ClipboardPlus,
  History,
  Database,
  BookOpen,
]
const links = [0, 1, 2, 3, 4, 5, 6, 7]
const captions = ['', '样本图构建与查询', 'PageRank · Node2Vec', 'Text2Cypher', '时序 GraphRAG']
const route = () => {
  const n = Number(new URLSearchParams(location.search).get('lab'))
  return links.includes(n) ? n : 0
}
const tab = ref(route()),
  menu = ref(false),
  me = ref<{ name?: string }>({})
const counts = ref<Record<number, { nodes: number; edges: number }>>({})
const { overview: autoGraph, error: autoError, reload: loadAutoGraph } = useDialogueOverview()
const pairs = ref<Pair[]>([]),
  recent = ref<Row[]>([]),
  total = ref(0),
  detail = ref<Row>()
const term = ref(''),
  filter = ref(0),
  page = ref(1),
  error = ref(''),
  busy = ref(0)
const auth = ref(false),
  register = ref(false),
  username = ref(''),
  password = ref('')
const dialog = ref(false),
  evaluation = ref(3),
  report = ref<any>()
const stats = computed<[string, number][]>(() => {
  const data = report.value
  if (!data) return []
  if (evaluation.value === 1) return data.steps.at(-1).rows
  if (evaluation.value === 2)
    return data.node2vec.nearest.map((x: any) => [x.name, +x.cosine.toFixed(4)])
  if (evaluation.value === 3)
    return referenceMethods.map(([key, label]) => [
      label,
      data.runs[key].filter((r: { correct: boolean }) => r.correct).length,
    ])
  return Object.entries(data.backends).map(([k, v]: [string, any]) => [
    k,
    v.runs.filter((r: any) => r.exact).length,
  ])
})
const reportLink = (i: number) =>
  'https://github.com/ZhangRL10/tugraph-medical-graph-labs/blob/main/reports/experiment-0' + i + '.md'
async function login() {
  try {
    await api('account/' + (register.value ? 'register' : 'login'), {
      name: username.value,
      password: password.value,
    })
    location.reload()
  } catch (e) {
    warn(e)
  }
}
async function logout() {
  try {
    await api('logout', {})
    location.reload()
  } catch (e) {
    warn(e)
  }
}
let request = 0
async function historyList() {
  const id = ++request
  const params = new URLSearchParams({
    lab: String(filter.value),
    page: String(page.value),
    size: tab.value === 0 ? '5' : '12',
    q: term.value,
  })
  const data = await api('history?' + params)
  if (id === request) {
    recent.value = data.items
    total.value = data.total
  }
}
async function search() {
  page.value = 1
  try {
    await historyList()
  } catch (e) {
    warn(e)
  }
}
async function show(id: number) {
  try {
    detail.value = await api('history/' + id)
    dialog.value = true
  } catch (e) {
    warn(e)
  }
}
async function evaluate(n: number) {
  evaluation.value = n
  report.value = null
  try {
    const data = await api('evaluation/' + n)
    if (n === evaluation.value) report.value = data
  } catch (e) {
    warn(e)
  }
}
async function reload() {
  const active = tab.value
  error.value = ''
  if ([3, 6, 7].includes(active)) void loadAutoGraph()
  try {
    if ([0, 6].includes(active)) {
      counts.value = await api('overview')
      if (active === 0 && counts.value[1]) pairs.value = await api('network')
    }
    if ([0, 5].includes(active)) await historyList()
    if (active === 7) await evaluate(evaluation.value)
  } catch (e) {
    error.value = e instanceof Error ? e.message : '加载失败'
  }
}
async function load(i: number) {
  busy.value = i
  try {
    if (i === 5) {
      const result = await api('train', {})
      ElMessage.success('已生成向量 ' + result.vectors.join(' × '))
    } else {
      await api('import/' + i, {})
      ElMessage.success(names[i] + ' 已导入并通过校验')
    }
    await reload()
  } catch (e) {
    warn(e)
  } finally {
    busy.value = 0
  }
}
function go(n: number, push = true) {
  if (push) window.history.pushState(null, '', n ? '/?lab=' + n : '/')
  tab.value = n
  menu.value = false
  term.value = ''
  filter.value = 0
  page.value = 1
  recent.value = []
  window.scrollTo(0, 0)
  reload()
}
onMounted(async () => {
  try {
    me.value = await api('me')
    await reload()
  } catch (e) {
    warn(e)
  }
  window.onpopstate = () => go(route(), false)
})
</script>

<template>
  <div v-if="menu" class="veil" @click="menu = false"></div>
  <aside :class="{ open: menu }">
    <div class="brand">
      <span><Network /></span>医图研习室
    </div>
    <nav>
      <template v-for="i in links" :key="i">
        <small v-if="i === 1">实验模块</small><small v-if="i === 5">数据与记录</small>
        <button :class="{ active: tab === i }" @click="go(i)">
          <component :is="icons[i]" />{{ labs[i] }}
        </button>
      </template>
    </nav>
    <div class="profile">
      <div class="avatar"><UserRound /></div>
      <div>
        <b>{{ me.name || '本机访客' }}</b>
        <button v-if="!me.name" @click="auth = true">登录或注册</button
        ><button v-else @click="logout"><LogOut />退出登录</button>
      </div>
    </div>
  </aside>
  <main>
    <header>
      <button class="mobile" @click="menu = true"><Menu /></button>
      <span>医疗知识图谱实验平台</span><ChevronRight /><b>{{ labs[tab] }}</b>
      <div class="spacer"></div>
      <a href="/docs" target="_blank">API 文档 <ArrowUpRight /></a>
    </header>
    <div class="content">
      <div class="sectionhead heading">
        <h1>{{ tab === 0 ? '实验概览' : labs[tab] }}</h1>
        <button v-if="[0, 6].includes(tab)" class="soft" @click="reload"><RefreshCw /> 刷新数据</button>
        <a v-else-if="tab < 5" :href="reportLink(tab)" target="_blank">阅读报告 <ArrowUpRight /></a>
      </div>
      <p v-if="error" class="error">{{ error }}</p>
      <template v-if="tab === 0">
        <div class="cards">
          <button v-for="n in 4" :key="n" @click="go(n)" class="metric" :class="'c' + n">
            <div>
              <span class="icon"><component :is="icons[n]" /></span>
              {{ n === 3 ? '问答参考图' : names[n] }}<ArrowUpRight />
            </div>
            <strong>{{ counts[n] ? format(counts[n].nodes) : '—' }}</strong> 节点
            <span class="edges">{{ counts[n] ? format(counts[n].edges) + ' 条关系' : '待连接' }}</span>
          </button>
        </div>
        <div class="overview">
          <section class="map">
            <div class="sectionhead">
              <h2>药品关联图谱</h2>
              <button @click="go(1)">探索图谱 <ArrowRight /></button>
            </div>
            <div class="legend"><i></i>药品<i></i>不良反应<span>SIDER 样本子图</span></div>
            <GraphView v-if="pairs.length" :pairs="pairs" />
            <p v-else class="empty">暂无图谱数据 <button @click="go(6)">检查数据集</button></p>
          </section>
          <section class="entries">
            <h2>实验入口</h2>
            <button v-for="n in 4" :key="n" :class="'c' + n" @click="go(n)">
              <span class="icon"><component :is="icons[n]" /></span>
              <span
                ><b>{{ labs[n] }}</b
                ><small>{{ captions[n] }}</small></span
              ><ChevronRight />
            </button>
          </section>
        </div>
      </template>
      <Lab v-if="tab > 0 && tab < 5" :key="tab" :lab="tab" :overview="autoGraph"
        :overview-error="autoError" @retry="loadAutoGraph" />
      <section v-if="tab === 5 || tab === 0">
        <div v-if="tab === 0" class="sectionhead">
          <h2>最近查询</h2>
          <button @click="go(5)">全部记录 <ArrowRight /></button>
        </div>
        <form v-else class="controls" @submit.prevent="search">
          <el-input v-model="term" placeholder="搜索问题或操作内容" clearable @clear="search" />
          <el-select v-model="filter" @change="search"
            ><el-option label="全部实验" :value="0" />
            <el-option v-for="n in 4" :key="n" :label="labs[n]" :value="n"
          /></el-select>
          <el-button native-type="submit" type="primary"><Search />搜索</el-button>
        </form>
        <div v-if="recent.length" class="table">
          <table>
            <thead>
              <tr>
                <th>问题 / 操作</th>
                <th>实验模块</th>
                <th>数据库</th>
                <th>状态</th>
                <th>查询时间</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in recent" :key="r.id" @click="show(r.id)">
                <td>{{ r.question }}</td>
                <td>
                  {{ labs[r.lab] }}
                  <small v-if="r.lab === 3 && dialogueMethodName(r.mode)">
                    · {{ dialogueMethodName(r.mode) }}
                  </small>
                </td>
                <td>
                  {{ r.backend === 'tugraph' ? 'TuGraph' : r.backend === 'neo4j' ? 'Neo4j' : r.backend }}
                </td>
                <td>
                  <span class="status" :class="r.status">{{ statuses[r.status] }}</span>
                </td>
                <td>{{ when(r.created) }}</td>
                <td><button @click.stop="show(r.id)">详情</button></td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="empty">
          <History />{{ term || filter ? '没有符合条件的记录' : '尚无查询记录'
          }}<button @click="go(3)">前往语料问答 <ArrowRight /></button>
        </div>
        <el-pagination
          v-if="tab === 5 && total > 12"
          layout="prev,pager,next"
          :total="total"
          :page-size="12"
          v-model:current-page="page"
          @current-change="historyList"
        />
      </section>
      <section v-if="tab === 6">
        <h2>实验数据源</h2>
        <p>导入后回查图中的节点及关系。实验三同时构建 TuGraph 自动语料图和双库参考图，实验四核对两套数据库。</p>
        <div class="dataset" v-for="n in 4" :key="n">
          <Boxes /><span
            ><b>{{ names[n] }}</b>
            <small v-if="n === 3 && autoGraph">
              自动图 · TuGraph 建图批次 · {{ format(autoGraph.graph.nodes) }} 节点 ·
              {{ format(autoGraph.graph.edges) }} 条关系
            </small>
            <small v-if="n === 3 && autoError">自动图概览暂不可用</small>
            <small>{{ n === 3 ? '参考图 · ' : '' }}{{
              counts[n]
                ? format(counts[n].nodes) + ' 节点 · ' + format(counts[n].edges) + ' 条关系'
                : '请先启动数据库或导入数据'
            }}</small></span
          >
          <el-button :loading="busy === n" :disabled="!!busy" @click="load(n)">导入并校验</el-button>
        </div>
        <div class="dataset">
          <ChartNoAxesCombined /><span
            ><b>Node2Vec 向量索引</b>
            <small>首次使用药品近邻前训练。基于完整 SIDER 图，运行需要数分钟。</small></span
          >
          <el-button :loading="busy === 5" :disabled="!!busy" @click="load(5)">训练向量</el-button>
        </div>
      </section>
      <template v-if="tab === 7">
        <div class="tabs assessment-tabs">
          <button v-for="n in 4" :key="n" :class="{ on: evaluation === n }" @click="evaluate(n)">
            {{ labs[n] }}
          </button>
        </div>
        <template v-if="evaluation === 3">
          <DialogueMetrics v-if="autoGraph" :overview="autoGraph" />
          <p v-else-if="autoError" class="error">
            自动图概览暂不可用。{{ autoError }}
            <button @click="loadAutoGraph">重新加载</button>
          </p>
          <p v-else>正在读取自动图评测…</p>
        </template>
        <section id="archived-evaluation">
          <div class="sectionhead">
            <h2>
              {{
                [
                  '',
                  '样本反应种类数',
                  '布洛芬近邻相似度',
                  '参考图 · 问答完全正确题数 / ' + (report?.runs?.planned?.length ?? '—'),
                  '登记号完全匹配题数 / 7',
                ][evaluation]
              }}
            </h2>
            <a :href="reportLink(evaluation)" target="_blank">阅读报告 ↗</a>
          </div>
          <p v-if="evaluation === 3">
            原实验使用 11 条人工标注片段构建参考图。下图展示该批次的 TuGraph 查询评测。
          </p>
          <p v-else>以下为实验报告对应的归档批次。</p>
          <Bars v-if="report" :items="stats" />
          <div class="examples">
            <a :href="'/api/evaluation/' + evaluation" target="_blank">
              {{ evaluation === 3 ? '参考图评测记录' : '原始评测记录' }} ↗
            </a>
            <template v-if="evaluation === 3">
              <a href="/evidence" target="_blank">语料建图 ↗</a>
              <a href="/evaluation" target="_blank">抽取与查询评测 ↗</a>
            </template>
          </div>
        </section>
      </template>
    </div>
  </main>
  <el-drawer v-model="dialog" title="查询详情" size="min(640px, 100%)">
    <template v-if="detail">
      <h2>{{ detail.question }}</h2>
      <p>#{{ detail.id }} · {{ when(detail.created) }} · {{ statuses[detail.status] }}</p>
      <p>
        {{ labs[detail.lab] }} · {{ detail.backend }} ·
        {{ detail.lab === 3 ? dialogueMethodName(detail.mode) || detail.mode : detail.mode }} ·
        {{ detail.ms }} ms ·
        {{ detail.tokens }} tokens
      </p>
      <p v-if="detail.result?.model">{{ detail.result.model }}</p>
      <Result
        v-if="detail.result"
        :mode="detail.mode"
        :result="detail.result"
        :drug="detail.question.split(' · ')[1]"
      />
    </template>
  </el-drawer>
  <el-dialog
    v-model="auth"
    :title="register ? '注册本地账户' : '登录本地账户'"
    width="min(430px, 92%)"
    @closed="password = ''"
  >
    <form class="auth" @submit.prevent="login">
      <p>
        {{
          register
            ? '注册后保留本次访客历史与练习数据。'
            : '登录后查看账户的历史记录。访客记录可通过注册保存到新账户。'
        }}
      </p>
      <el-input
        v-model="username"
        placeholder="用户名，2 至 30 个字母、汉字、数字或 _ -"
        maxlength="30"
        required
      />
      <el-input
        v-model="password"
        type="password"
        maxlength="128"
        placeholder="密码，至少 8 个字符"
        show-password
        required
      />
      <el-button native-type="submit" type="primary">{{ register ? '注册并登录' : '登录' }}</el-button>
      <button type="button" @click="register = !register">
        {{ register ? '已有账户，登录' : '注册新账户' }}
      </button>
    </form>
  </el-dialog>
</template>
