/**
 * 后端 Activity → demo Activity 兼容形状映射
 * 用于 explore / library 等仍沿用 demo 卡片渲染逻辑的页面接入真实接口。
 * 仅做数据来源替换，不改 UI、不改卡片样式与字段语义。
 */
import type { Activity } from '../types/api'
import type { Activity as DemoActivity } from '../data/demo'

const DEMO_COLORS = ['#3D5BB5', '#E89653', '#7950A4', '#C95D5D', '#3BB599', '#2A3F6E']

// demo 6 类筛选按钮的语义关键字，用于从后端文本字段反推 type
const TYPE_KEYWORDS: Array<{ type: string; keywords: string[] }> = [
  { type: '拉新', keywords: ['拉新', '获客', '增长', '招募', '报名', '体验营'] },
  { type: '促活', keywords: ['促活', '激活', '打卡', '任务', '运营'] },
  { type: '留存', keywords: ['留存', '社区', '共创', '开源', '贡献'] },
  { type: '转化', keywords: ['转化', '付费', '营收', '训练营', '正价'] },
  { type: '品牌', keywords: ['品牌', '直播', '分享', '影响力', '传播'] },
]

function inferType(text: string): string {
  for (const { type, keywords } of TYPE_KEYWORDS) {
    if (keywords.some((k) => text.includes(k))) return type
  }
  // 兜底到「拉新」，保证 demo 6 类筛选按钮都有可命中数据
  return '拉新'
}

function formatDate(start: string | null, end: string | null): string {
  const fmt = (d: string | null) => (d ? d.slice(0, 10).replace(/-/g, '.') : '')
  const s = fmt(start)
  const e = fmt(end)
  if (s && e && s !== e) return `${s}—${e}`
  return s || e || '-'
}

function pickMetric(metrics: Record<string, unknown>): { metric: string; metricLabel: string } {
  if (!metrics || typeof metrics !== 'object') return { metric: '-', metricLabel: '活动指标' }
  const entries = Object.entries(metrics).filter(([, v]) => v !== null && v !== undefined && v !== '')
  if (entries.length === 0) return { metric: '-', metricLabel: '活动指标' }
  const [label, value] = entries[0]
  let metric: string
  if (typeof value === 'number') {
    metric = value >= 10000 ? `${(value / 10000).toFixed(1)}万` : String(value)
  } else {
    metric = String(value)
  }
  return { metric, metricLabel: label }
}

export function mapActivityToDemo(act: Activity, index: number = 0): DemoActivity {
  const text = `${act.name} ${act.activity_type} ${act.goal} ${act.core_mechanism} ${act.review_conclusion}`
  const { metric, metricLabel } = pickMetric(act.metrics)
  return {
    id: act.activity_id,
    name: act.name,
    type: inferType(text),
    channel: act.channels && act.channels.length > 0 ? act.channels.join(' + ') : '-',
    date: formatDate(act.start_date, act.end_date),
    metric,
    metricLabel,
    color: DEMO_COLORS[index % DEMO_COLORS.length],
    summary: act.goal || act.core_mechanism || act.review_conclusion || '暂无活动摘要',
  }
}

export function mapActivitiesToDemo(list: Activity[]): DemoActivity[] {
  return list.map((act, i) => mapActivityToDemo(act, i))
}
