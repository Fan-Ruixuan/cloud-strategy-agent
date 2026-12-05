import { createFileRoute, useNavigate } from '@tanstack/react-router'
import { ArrowRight, Bookmark, ChevronRight, Flame, Hash, MessageCircle, Radio, Sparkles, Target, TrendingUp, Users } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { AppShell, Tag } from '../components/AppShell'
import { activities as demoActivities, questions } from '../data/demo'
import { activity as activityApi } from '../api/activity'
import { mapActivitiesToDemo } from '../lib/activityMapper'
import { showToast } from '../lib/toast'
export const Route=createFileRoute('/explore')({component:Explore})
const topics=['全部','拉新增长','社群运营','内容转化','品牌活动']
// 广场筛选 topic → demo 6 类 type 映射（真实活动按字段匹配）
const TOPIC_TO_TYPES: Record<string, string[]> = {
  '拉新增长': ['拉新'],
  '社群运营': ['促活', '留存'],
  '内容转化': ['转化'],
  '品牌活动': ['品牌'],
}
const plazaTopics=[
  {title:'开发者活动，如何避免“叫好不叫座”？',cat:'热门讨论',heat:'2.8k',color:'coral',x:'6%',y:'13%',size:'lg'},
  {title:'低预算活动的渠道组合',cat:'实战问答',heat:'1.6k',color:'blue',x:'59%',y:'9%',size:'md'},
  {title:'七天打卡留存机制',cat:'方法共创',heat:'938',color:'green',x:'73%',y:'56%',size:'sm'},
  {title:'高转化首屏文案拆解',cat:'案例拆解',heat:'1.2k',color:'purple',x:'20%',y:'62%',size:'md'},
]
const communities=[
  {name:'社群增长研究所',members:'3,826 人',desc:'私域拉新、促活与留存机制',tone:'blue'},
  {name:'活动策划共创营',members:'2,419 人',desc:'一起拆解可落地的活动方案',tone:'orange'},
  {name:'开发者运营联盟',members:'1,860 人',desc:'技术社区与开发者活动实践',tone:'green'},
]
const methodTitles=['精准社群如何带来 41.2% 报名转化','7 天任务如何把完课率做到 68%','一场线上分享如何沉淀品牌资产','低成本裂变的双边激励设计','让社区贡献持续发生的任务机制','从免费公开课到正价产品转化']
const methodNames=['精准触达','阶段反馈','嘉宾背书','双边激励','任务认领','内容承接']
function Explore(){
  const nav=useNavigate();const [saved,setSaved]=useState<string[]>([]);const [topic,setTopic]=useState('全部')
  // 真实活动列表：后端空时回退 demo，保证广场仍有可逛内容
  const [realActivities,setRealActivities]=useState<typeof demoActivities|null>(null)
  useEffect(()=>{
    let cancelled=false
    activityApi.list(1,30).then((list)=>{
      if(cancelled)return
      setRealActivities(mapActivitiesToDemo(list))
    }).catch((e)=>{
      if(cancelled)return
      // 后端未启动或失败时静默回退 demo，不阻塞广场浏览
      setRealActivities(null)
      showToast.warning(`活动列表加载失败，已切换为示例数据：${e instanceof Error?e.message:String(e)}`)
    })
    return()=>{cancelled=true}
  },[])
  const baseList=realActivities&&realActivities.length>0?realActivities:demoActivities
  const useReal=!!(realActivities&&realActivities.length>0)
  const list=useMemo(()=>{
    if(topic==='全部')return baseList
    if(useReal){
      const types=TOPIC_TO_TYPES[topic]||[]
      return baseList.filter(a=>types.includes(a.type))
    }
    // demo 兜底：保留原 index 模数筛选逻辑，避免破坏 6 条卡片分布
    return baseList.filter((_,i)=>topic==='拉新增长'?i%3===0:topic==='社群运营'?i%3===1:topic==='内容转化'?i%2===0:i%2===1)
  },[topic,baseList,useReal])
  const ask=(q:string)=>nav({to:'/app',search:{q,mode:'search'}})
  return <AppShell><main className="page-wrap explore plaza-page">
    <section className="plaza-stage">
      <div className="plaza-intro"><span className="plaza-badge"><Radio/>云策经验广场 <i>LIVE</i></span><h1>运营人的经验，<br/><em>正在这里发生连接。</em></h1><p>逛热门话题、加入同路社群、拆解真实案例。每一条经验都来自实际活动结果，而不只是未经验证的灵感。</p><div className="plaza-actions"><button onClick={()=>ask('最近有哪些值得关注的运营方法？')}><Sparkles/>智能逛广场</button><span><b>128</b> 条可复用经验正在流动</span></div></div>
      <div className="topic-field" aria-label="热门话题广场">{plazaTopics.map((t,i)=><button key={t.title} className={`floating-topic ${t.color} ${t.size}`} style={{left:t.x,top:t.y,animationDelay:`-${i*1.3}s`}} onClick={()=>ask(t.title)}><span><Hash/>{t.cat}</span><b>{t.title}</b><small><Flame/>{t.heat} 热度 <ArrowRight/></small></button>)}<div className="plaza-center"><span>本周</span><b>经验<br/>雷达</b><small>持续更新</small></div></div>
      <div className="plaza-ticker"><span><Flame/>正在热议</span><div><b># 活动报名后如何降低爽约率</b><i/># 社群运营人的第一份复盘模板<i/># 免费公开课怎样承接正价产品</div></div>
    </section>

    <section className="community-strip"><header><div><span className="section-kicker">活跃社群</span><h2>和做同类事情的人，一起交换答案</h2></div><button onClick={()=>ask('有哪些适合运营人加入的经验社群？')}>查看全部社群 <ArrowRight/></button></header><div className="community-grid">{communities.map((c,i)=><article className={c.tone} key={c.name}><div className="community-avatar"><Users/></div><div><small>0{i+1} / COMMUNITY</small><h3>{c.name}</h3><p>{c.desc}</p><span><i/><b>{c.members}</b> 正在交流</span></div><button onClick={()=>ask(`${c.name}最近在讨论什么？`)}>逛一逛 <ChevronRight/></button></article>)}</div></section>

    <section className="question-ribbon"><div><Sparkles/><span><b>带着问题逛广场</b><small>云策会从案例、话题与历史资料中寻找有依据的答案。</small></span></div><div>{questions.slice(0,6).map(q=><button key={q} onClick={()=>ask(q)}>{q}<ArrowRight/></button>)}</div></section>

    <div className="explore-toolbar method-toolbar"><div><span className="section-kicker">方法案例库</span><h2>把好结果背后的方法，拆给你看</h2><p>不是整齐排列的普通卡片，而是一组可筛选、可收藏、可直接复用的活动方法档案。</p></div><nav>{topics.map(x=><button className={topic===x?'active':''} onClick={()=>setTopic(x)} key={x}>{x}</button>)}</nav></div>
    <div className="method-grid">{list.map((a,i)=><article className={`method-card tone-${i%6}`} key={a.id}>
      <div className="method-visual"><div className="method-number">0{i+1}</div><div className="method-orbit"><i/><i/><span>{a.type}</span></div><small>YUNCE VERIFIED CASE</small><b>{a.metric}</b><em>{a.metricLabel}</em></div>
      <div className="method-content"><header><div><Tag>{a.type}</Tag><span><TrendingUp/>历史结果已验证</span></div><button className={saved.includes(a.id)?'saved':''} aria-label="收藏案例" onClick={()=>setSaved(s=>s.includes(a.id)?s.filter(x=>x!==a.id):[...s,a.id])}><Bookmark fill={saved.includes(a.id)?'currentColor':'none'}/></button></header><small>{a.name} · {a.channel}</small><h3>{methodTitles[i]||'可复用的运营增长方法'}</h3><p>{a.summary}</p><div className="method-key"><Target/><span><small>关键机制</small><b>{methodNames[i]||'经验复用'}</b></span></div><footer><span><MessageCircle/>已被 {12+i*7} 位运营人复用</span><button onClick={()=>nav({to:'/library/$activityId',params:{activityId:a.id}})}>查看完整拆解 <ArrowRight/></button></footer></div>
    </article>)}</div>
  </main></AppShell>
}
