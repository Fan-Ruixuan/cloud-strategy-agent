import { createFileRoute, useNavigate } from '@tanstack/react-router'
import { ArrowLeft, BarChart3, Calendar, Check, FileText, Image, LoaderCircle, MessageSquareText, RefreshCw, Sparkles, WandSparkles } from 'lucide-react'
import { useEffect, useState } from 'react'
import { AppShell, Tag } from '../components/AppShell'
import { activities } from '../data/demo'
import { kb } from '../api/kb'
import { showToast, withToast } from '../lib/toast'
import type { FileRecord } from '../types/api'
export const Route=createFileRoute('/library/$activityId')({component:Detail})
function Detail(){
 const {activityId}=Route.useParams();const nav=useNavigate();
 const isDemoCase=activities.some(x=>x.id===activityId);
 const a=activities.find(x=>x.id===activityId)||activities[0];
 const [tab,setTab]=useState('方案');
 const [files,setFiles]=useState<FileRecord[]>([]);
 const [loadingFiles,setLoadingFiles]=useState(false);
 const [building,setBuilding]=useState(false);
 const [vectorIndexed,setVectorIndexed]=useState(0);
 const loadFiles=async()=>{if(isDemoCase)return;setLoadingFiles(true);try{const s=await kb.status(activityId);setFiles(s.files||[]);setVectorIndexed(s.vector_indexed||0)}catch(e){showToast.error(`加载文件列表失败：${e instanceof Error?e.message:String(e)}`)}finally{setLoadingFiles(false)}};
 const build=async()=>{if(isDemoCase)return;setBuilding(true);try{await withToast(kb.build(activityId),{loading:'正在构建知识库（首次冷启动可能 30~60s）...',success:()=>'知识库构建完成，现在可以提问了',error:(e)=>`构建失败：${e.message}`});await loadFiles()}catch{/* withToast 已 toast 错误 */}finally{setBuilding(false)}};
 useEffect(()=>{void loadFiles()},[activityId]);
 const tabs=[['方案',FileText],['海报',Image],['话术',MessageSquareText],['数据',BarChart3],['复盘',Check]] as const;
 return <AppShell><main className="detail-page"><button className="back-button" onClick={()=>nav({to:'/library'})}><ArrowLeft/>返回活动资料库</button>
 {!isDemoCase&&<section className="settings-card" style={{margin:'0 0 24px',padding:'20px 24px'}}>
   <div className="settings-head" style={{marginBottom:16}}>
     <div style={{display:'flex',alignItems:'center',gap:10}}><FileText size={18}/><span><h2 style={{margin:0,fontSize:16}}>已上传资料 · {files.length} 份</h2><p style={{margin:'4px 0 0',fontSize:12,color:'#6b7280'}}>向量库已索引 {vectorIndexed} 条 · activity_id: {activityId}</p></span></div>
     <Tag tone={building?'orange':vectorIndexed>0?'green':'blue'}>{building?'构建中':vectorIndexed>0?'可检索':'待构建'}</Tag>
   </div>
   {loadingFiles?<div style={{display:'flex',alignItems:'center',gap:8,color:'#6b7280',padding:12}}><LoaderCircle size={16} className="spin"/>正在加载文件列表...</div>:
    files.length===0?<div style={{padding:12,color:'#6b7280'}}>暂无文件，请先在活动资料库上传素材</div>:
    <div className="selected-files" style={{display:'block'}}>
      {files.map(f=><div key={f.file_id} style={{display:'flex',alignItems:'center',gap:12,padding:'10px 0',borderBottom:'1px solid #f0f0f0'}}>
        <span style={{fontSize:20}}>{f.source_type==='image'?'🖼️':'📄'}</span>
        <div style={{flex:1,minWidth:0}}>
          <b style={{fontSize:13}}>{f.name}</b>
          <small style={{display:'block',marginTop:2,color:'#6b7280'}}>{(f.size_bytes/1024).toFixed(1)} KB · {f.file_type} · {f.chunk_count} 块</small>
          {f.summary&&<p style={{margin:'4px 0 0',fontSize:12,color:'#6b7280',overflow:'hidden',textOverflow:'ellipsis',whiteSpace:'nowrap'}}>{f.summary.slice(0,80)}</p>}
        </div>
        <Tag tone={f.parse_status==='ready'?'green':f.parse_status==='failed'?'orange':'blue'}>{f.parse_status}</Tag>
      </div>)}
    </div>}
   <div style={{marginTop:16,display:'flex',gap:8}}>
     <button className="btn btn-primary" disabled={building||files.length===0} onClick={build}><RefreshCw size={14} className={building?'spin':''}/>{building?'构建中...':'构建知识库'}</button>
     <button className="btn btn-outline" disabled={building} onClick={()=>void loadFiles()}>刷新</button>
   </div>
 </section>}
 <section className="detail-hero"><div className="detail-poster" style={{background:a.color}}><small>云策案例</small><b>{a.name}</b><i>{a.type} · {a.channel}</i></div><div className="detail-summary"><div><Tag>{a.type}</Tag><Tag tone="green">已沉淀经验</Tag></div><h1>{a.name}</h1><p>{a.summary}</p><span><Calendar/>{a.date}</span></div><div className="detail-kpi"><small>{a.metricLabel}</small><b>{a.metric}</b><em>高于同类平均 17.4%</em></div></section><nav className="detail-tabs">{tabs.map(([x,Icon])=><button className={tab===x?'active':''} onClick={()=>setTab(x)} key={x}><Icon/>{x}<span>{x==='方案'?2:x==='海报'?3:x==='话术'?8:x==='数据'?4:1}</span></button>)}</nav><section className="detail-content">{tab==='方案'&&<><h2>活动执行方案</h2><div className="doc-card"><span><FileText/></span><div><b>AI 工具体验营活动方案 V3.pdf</b><small>2.8 MB · 12 页 · 最后更新 2026.07.25</small><p>包含活动目标、受众洞察、7 天任务设计、社群 SOP 与数据指标。</p></div><button onClick={()=>window.alert('正在打开：AI 工具体验营活动方案 V3.pdf')}>查看原文</button></div><article className="document-preview"><h2>活动核心机制</h2><p>以「7 天完成一套可复用 AI 工作流」作为明确成果承诺，通过开发者社群定向招募，结合每日任务、阶段反馈和优秀案例展示完成用户激活。</p><h3>执行节奏</h3><ul><li>D-3 至 D-1：种子用户预热与首批案例露出</li><li>D1：开营直播、目标确认与任务发布</li><li>D3：阶段成果展示与集中点评</li><li>D7：结营展示与后续转化</li></ul></article></>}{tab==='海报'&&<div className="asset-grid">{[1,2,3].map((x,i)=><div className="asset-poster" style={{background:[a.color,'#F2994A','#1A2238'][i]}} key={x}><small>AI 工具体验营</small><b>{['7 天解锁\nAI 工作流','限时免费\n招募中','成果公开课\n立即预约'][i]}</b><span>开发者专属成长计划</span></div>)}</div>}{tab==='话术'&&<div className="script-list">{['招募首发话术','开营提醒话术','D3 成果展示提醒','结营转化话术'].map((x,i)=><div><b>{x}</b><p>{['想把 AI 真正用进工作流？这次不讲概念，7 天带你完成一套可复用方案。','今晚 20:00 正式开营，请提前准备一个你最想用 AI 解决的真实问题。','已经来到第 3 天，晒出你的阶段成果，优秀案例将获得导师一对一点评。','你的第一套工作流已经完成，下一步我们为你准备了进阶共创计划。'][i]}</p></div>)}</div>}{tab==='数据'&&<div className="data-board"><div><b>460</b><small>报名人数</small></div><div><b>392</b><small>入群人数</small></div><div><b>267</b><small>完成人数</small></div><div><b>38</b><small>付费转化</small></div></div>}{tab==='复盘'&&<div className="document-preview"><h2>活动复盘结论</h2><p>活动目标基本达成。精准社群渠道显著优于泛流量渠道；具体成果承诺降低了用户理解成本；第 3 天成果展示有效缓解中途流失。</p><div className="advice"><Sparkles/><div><b>已沉淀 5 条经验</b><p>渠道匹配、利益点表达、阶段反馈、社群节奏与转化承接已进入经验库。</p></div></div></div>}</section><div className="detail-cta"><div><WandSparkles/><span><b>复用这次活动的成功经验</b><small>云策会带上完整证据生成一份新策划。</small></span></div><button className="btn btn-cta" onClick={()=>nav({to:'/app',search:{mode:'plan',q:''}})}>基于此活动生成新策划</button></div></main></AppShell>}
