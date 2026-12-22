import { ref, shallowRef } from 'vue'
import { api } from './api'

export type Dataset = 'auto' | 'reference'

export const referenceMethods = [
  ['planned', '意图与模板'],
  ['schema', '结构感知生成'],
  ['plain', '直接生成'],
  ['keyword', '关键词基线'],
] as const

export const benchmarkMethods = [
  referenceMethods[0],
  ['guided', '示例引导生成'],
  ...referenceMethods.slice(1),
] as const

export const semanticMethod = ['semantic', '语义选路'] as const
export const adaptiveMethod = ['adaptive', '按需调用模型'] as const
export const autoMethods = [...benchmarkMethods, semanticMethod, adaptiveMethod] as const

export const dialogueMethodName = (mode: string) =>
  autoMethods.find(([key]) => key === mode)?.[1]

export const qualityMetrics = [
  ['S', '结构有效率'],
  ['C', '证据匹配率'],
  ['N', '节点规范率'],
  ['R', '关系微平均 F1'],
  ['T', '来源可定位率'],
  ['V', '标题覆盖率'],
] as const

type QuestionCounts = { original: number; challenge: number }

interface Generalization extends QuestionCounts {
  methods: Record<'cues_only' | 'planned' | 'semantic', QuestionCounts> & { adaptive?: QuestionCounts }
  calls?: { adaptive?: QuestionCounts }
}

export interface DialogueOverview {
  samples: string[]
  graph: { nodes: number; edges: number; records: number; departments: number }
  quality: Record<(typeof qualityMetrics)[number][0] | 'Q', number>
  robustness?: Record<
    'cues_only' | 'planned' | 'guided',
    { original_48: number; paired_21: number; paraphrased_21: number }
  >
  generalization?: Generalization
  evaluation: {
    total: number
    corrected?: number
    correct: Record<(typeof referenceMethods)[number][0], number> & {
      guided?: number
      intent_only?: number
    }
  }
}

export function useDialogueOverview() {
  const overview = shallowRef<DialogueOverview>()
  const error = ref('')
  let request = 0

  async function reload() {
    const id = ++request
    overview.value = undefined
    error.value = ''
    try {
      const data: DialogueOverview = await api('dialogue/overview')
      if (id === request) overview.value = data
    } catch (e) {
      if (id === request) error.value = e instanceof Error ? e.message : '自动图概览加载失败'
    }
  }
  return { overview, error, reload }
}
