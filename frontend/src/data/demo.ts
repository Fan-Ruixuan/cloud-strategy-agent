export type Evidence = { id:number; type:'文档'|'海报'|'数据'; title:string; excerpt:string; meta:string }
export type Activity = { id:string; name:string; type:string; channel:string; date:string; metric:string; metricLabel:string; color:string; summary:string }

export const evidences: Evidence[] = [
  { id:1, type:'文档', title:'AI 工具体验营复盘.pdf', excerpt:'开发者社群定向邀请带来 41% 的报名转化，核心利益点应在首屏直接呈现。', meta:'第 3 页 · 活动效果复盘' },
  { id:2, type:'数据', title:'渠道转化数据.xlsx', excerpt:'社群渠道报名 286 人，转化率 41.2%；小红书渠道报名 174 人，转化率 23.8%。', meta:'数据表 · 渠道表现' },
  { id:3, type:'海报', title:'限时免费体验海报.png', excerpt:'主标题「7 天解锁 AI 工作流」，使用限时名额与成果承诺双重驱动。', meta:'1080×1440 · 小红书' },
  { id:4, type:'文档', title:'七天打卡 SOP.docx', excerpt:'第 3 天设置阶段成果展示，可显著降低中途流失并提升社群互动。', meta:'第 6 节 · 留存机制' },
]

export const activities: Activity[] = [
  { id:'ai-camp', name:'AI 工具体验营', type:'拉新', channel:'社群 + 小红书', date:'2026.07.18—07.24', metric:'41.2%', metricLabel:'报名转化率', color:'#3D5BB5', summary:'以 7 天实操任务吸引一线开发者，沉淀高意向社群用户。' },
  { id:'seven-day', name:'七天效率打卡', type:'促活', channel:'企业微信', date:'2026.06.03—06.10', metric:'68%', metricLabel:'完课率', color:'#E89653', summary:'通过阶段成果展示与同伴激励，提升连续参与率。' },
  { id:'dev-talk', name:'开发者线上分享', type:'品牌', channel:'直播 + 社群', date:'2026.05.16', metric:'1,842', metricLabel:'直播观看', color:'#7950A4', summary:'围绕真实项目复盘打造技术影响力，并承接私域转化。' },
  { id:'referral', name:'好友邀请裂变季', type:'转化', channel:'小程序 + 社群', date:'2026.04.08—04.15', metric:'2.7', metricLabel:'裂变系数', color:'#C95D5D', summary:'双边激励机制驱动老用户邀请，成本低于常规投放。' },
  { id:'open-source', name:'开源共创计划', type:'留存', channel:'GitHub + 社群', date:'2026.03.12—04.12', metric:'126', metricLabel:'有效贡献者', color:'#3BB599', summary:'任务认领与周榜机制推动贡献，形成长期社区资产。' },
  { id:'llm-course', name:'大模型训练营', type:'转化', channel:'公众号 + 社群', date:'2026.02.20—03.06', metric:'¥18.6万', metricLabel:'活动营收', color:'#2A3F6E', summary:'免费公开课承接正价训练营，内容与销售节奏协同。' },
]

export const questions = [
  '找出过去转化率最高的拉新活动', '哪些海报最强调免费体验？', '上次同类活动为什么有效？',
  '总结开发者活动常见的流失节点', '为 7 天社群拉新推荐活动机制', '哪些话术的点击率表现最好？',
  '哪类活动最适合在小红书获客？', '对比社群与公众号渠道的转化表现', '找出完课率最高的训练营',
  '哪些活动使用了限时名额机制？', '总结高转化首屏文案的共同点', '哪些活动适合复用阶段成果展示？',
  '过去活动中最常见的三个风险是什么？', '开发者用户更关注哪些利益点？', '找出预算低于 3000 元的高表现活动',
  '哪些复盘提到社群互动下降？', '邀请裂变活动的最佳激励方式是什么？', '总结活动 D1 到 D3 的关键动作',
  '哪些海报使用了成果承诺？', '对比免费活动与付费活动的转化路径', '找出最适合新人运营复用的 SOP',
  '过去哪场活动的私域承接最好？', '总结直播活动的预热节奏', '哪些渠道带来的用户质量最高？',
  '提炼大模型训练营的销售转化经验', '开源共创计划为什么能提升留存？', '如何降低七天打卡活动的中途流失？',
  '找出适合活动结营日使用的话术', '历史活动中哪些指标低于预期？', '总结社群拉新的避坑清单',
  '为 2000 元预算推荐渠道组合', '哪些活动值得作为新策划的参考？'
]
