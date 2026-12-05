import { Link, useRouterState } from '@tanstack/react-router'
import { Database, Compass, FolderKanban, LayoutDashboard, Settings, Sparkles } from 'lucide-react'
import type { ReactNode } from 'react'

export function BrandMark({ subtle = false }: { subtle?: boolean }) {
  return <span className={`brand-mark${subtle ? ' brand-mark-subtle' : ''}`} aria-hidden="true">
    <svg viewBox="0 0 32 32" fill="none">
      <path d="M7.5 9.5 16 5l8.5 4.5v8.4L16 27l-8.5-9.1V9.5Z"/>
      <path d="m10.5 11.5 5.5 3 5.5-3M16 14.5V22"/>
      <circle cx="10.5" cy="11.5" r="1.45"/><circle cx="21.5" cy="11.5" r="1.45"/><circle cx="16" cy="22" r="1.45"/>
    </svg>
  </span>
}

export function Brand() {
  return <Link to="/" className="brand"><BrandMark/><span>云策<em>Agent</em></span></Link>
}

export function AppShell({ children, status = '6 个活动 · 42 份资料' }: { children: ReactNode; status?: string }) {
  const path = useRouterState({ select: s => s.location.pathname })
  const links = [
    { to: '/app', label: '工作台', icon: LayoutDashboard },
    { to: '/library', label: '活动资料库', icon: FolderKanban },
    { to: '/explore', label: '经验广场', icon: Compass },
    { to: '/settings', label: '设置', icon: Settings },
  ] as const
  return <div className="app-shell">
    <header className="topbar">
      <Brand />
      <nav className="main-nav">{links.map(({to,label,icon:Icon}) => <Link key={to} to={to} className={path.startsWith(to) ? 'active' : ''}><Icon size={16}/>{label}</Link>)}</nav>
      <div className="kb-status"><span/><Database size={14}/>{status}</div>
      <button className="avatar" aria-label="用户菜单" onClick={()=>window.alert('当前为演示账号：云策运营人')}>云</button>
    </header>
    {children}
  </div>
}

export function Tag({ children, tone='blue' }: { children: ReactNode; tone?: string }) { return <span className={`tag tag-${tone}`}>{children}</span> }
export function PrimaryButton({ children, onClick, className='' }: { children: ReactNode; onClick?:()=>void; className?:string }) { return <button className={`btn btn-primary ${className}`} onClick={onClick}><Sparkles size={16}/>{children}</button> }
