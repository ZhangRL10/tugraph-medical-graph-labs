import { ElMessage } from 'element-plus'

export const labs = [
  '工作台',
  '图谱管理',
  '图算法分析',
  '医疗语料问答',
  '临床试验检索',
  '查询历史',
  '数据集管理',
  '实验评测',
]
export const names = ['', 'SIDER 样本', 'SIDER 全量', '中文医疗问答', '临床试验登记']
export const statuses: Record<string, string> = {
  executed: '已完成',
  rejected: '查询被拒绝',
  failed: '失败',
  running: '处理中',
  abstain: '无证据',
  interrupted: '已中断',
}
export type Pair = [string, string]
export interface Row {
  id: number
  lab: number
  mode: string
  backend: string
  status: string
  question: string
  created: number
  ms: number
  tokens: number
  result?: Record<string, any>
}
export const format = (n: number) => n.toLocaleString('zh-CN')
export const when = (t: number) => new Date(t * 1000).toLocaleString('zh-CN', { hour12: false })
export async function api(path: string, data?: unknown) {
  const response = await fetch(
    '/api/' + path,
    data === undefined
      ? {}
      : {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(data),
        },
  )
  const json = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = json?.detail
    throw Error(
      typeof detail === 'string'
        ? detail
        : response.status === 422
          ? '输入格式有误，请核对后重试'
          : '无法读取数据，请检查服务与数据集',
    )
  }
  return json
}
export function warn(error: unknown) {
  ElMessage.error(error instanceof Error ? error.message : '无法连接服务')
}
