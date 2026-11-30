import { Activity, FlaskConical, History, Menu, MessageSquare, Plus, Settings, Shield, UserRound, Workflow } from 'lucide-react';
import { Brand, CustomSelect } from './Ui';
import type { Recent, Role } from './api';

export type WorkspacePage = 'chat' | 'settings' | 'admin';

const roles = [
  { value: 'business_user', label: 'Предприниматель', icon: <UserRound size={16} /> },
  { value: 'admin', label: 'Администратор', icon: <Shield size={16} /> },
] as const;

export function Topbar({ compact, role, busy, menuOpen, detailsOpen, openMenu, openDetails, changeRole, home }: {
  compact: boolean; role: Role; busy: boolean; menuOpen: boolean; detailsOpen: boolean;
  openMenu: () => void; openDetails: () => void; changeRole: (role: Role) => void; home: () => void;
}) {
  const isAdmin = role === 'admin';
  return <header className="topbar">
    <div className="topbar-brand">
      <Brand navigate={home} />
    </div>
    <div className="topbar-product"><span>Бизнес-банк</span></div>
    <div className="topbar-end">
      {!compact && <span className="environment"><FlaskConical size={14} />Демо-режим</span>}
      {compact && <button className="icon-button" type="button" aria-expanded={detailsOpen}
        aria-label={isAdmin ? 'Открыть трассировку' : 'Открыть бизнес-счёт'} onClick={openDetails}>
        {isAdmin ? <Activity size={20} /> : <Workflow size={19} />}
      </button>}
      <CustomSelect<Role> className="role-select" label="Переключить роль" options={roles} value={role}
        disabled={busy} onChange={changeRole} />
      {compact && <button className="icon-button" type="button" aria-expanded={menuOpen}
        aria-label="Меню" onClick={openMenu}><Menu size={21} /></button>}
    </div>
  </header>;
}

const navigation = [
  { page: 'chat', label: 'AI-ассистент', icon: MessageSquare },
  { page: 'settings', label: 'Настройки', icon: Settings },
  { page: 'admin', label: 'Администрирование', icon: Shield },
] as const;

function recentTitle(item: Recent) {
  try { return (JSON.parse(item.first || '{}') as { text?: string }).text || 'Диалог'; }
  catch { return 'Диалог'; }
}

export function NavigationDock({ page, isAdmin, disabled, historyOpen, openHistory, newChat, navigate }: {
  page: WorkspacePage; isAdmin: boolean; disabled: boolean; historyOpen: boolean; openHistory: () => void;
  newChat: () => void; navigate: (page: WorkspacePage) => void;
}) {
  const sections = navigation.filter((item) => item.page !== 'admin' || isAdmin);
  return <div className="dock-wrapper">
    <nav className="navigation-dock" aria-label="Рабочее пространство">
      <button className="dock-button dock-add" type="button" aria-label="Новый диалог" data-label="Новый диалог"
        disabled={disabled} onClick={newChat}><Plus size={23} /></button>
      <span className="dock-separator" aria-hidden="true" />
      {sections.map(({ page: target, label, icon: Icon }) =>
        <button className="dock-button" key={target} type="button" aria-label={label} data-label={label}
          aria-current={page === target ? 'page' : undefined} onClick={() => navigate(target)}><Icon size={20} /></button>)}
      <button className="dock-button" type="button" aria-label="История диалогов" data-label="История диалогов"
        aria-expanded={historyOpen} onClick={openHistory}><History size={21} /></button>
    </nav>
  </div>;
}

export function Sidebar({ page, isAdmin, busy, disabled, recent, chatId, newChat, navigate, openChat, historyOnly }: {
  page: WorkspacePage; isAdmin: boolean; busy: boolean; disabled: boolean; recent: Recent[]; chatId?: string;
  newChat: () => void; navigate: (page: WorkspacePage) => void; openChat: (id: string) => void; historyOnly: boolean;
}) {
  return <nav className="sidebar" aria-label="Рабочее пространство">
    <button type="button" className="button primary new-chat" onClick={newChat} disabled={disabled || busy}>
      <Plus size={19} />Новый диалог
    </button>
    {!historyOnly && <div className="nav-section">
      {navigation.filter((item) => item.page !== 'admin' || isAdmin).map(({ page: target, label, icon: Icon }) =>
        <button type="button" className="nav-item" key={target} aria-current={page === target ? 'page' : undefined}
          onClick={() => navigate(target)}><Icon size={18} />{label}</button>)}
    </div>}
    <section className="nav-section recent" aria-label="Недавние диалоги">
      <h2>Недавние диалоги</h2>
      {!recent.length && <p>Здесь появятся ваши запросы.</p>}
      {recent.map((item) => {
        const title = recentTitle(item);
        return <button key={item.id} type="button" title={title} disabled={busy}
          className="recent-item" aria-current={chatId === item.id && page === 'chat' ? 'true' : undefined}
          onClick={() => openChat(item.id)}><MessageSquare size={15} /><span>{title}</span></button>;
      })}
    </section>
    {!historyOnly && <div className="sandbox-note">
      <FlaskConical size={17} />
      <div><strong>Демонстрационный банк</strong><small>Платежи выполняются в симуляторе.</small></div>
    </div>}
  </nav>;
}
