import { Activity, CreditCard, FlaskConical, History, MessageSquare, Plus, Settings, Shield, UserRound } from 'lucide-react';
import { Brand, CustomSelect } from './Ui';
import type { Recent, Role } from './api';

export type WorkspacePage = 'chat' | 'settings' | 'admin';

const roles = [
  { value: 'business_user', label: 'Предприниматель', icon: <UserRound size={16} /> },
  { value: 'admin', label: 'Администратор', icon: <Shield size={16} /> },
] as const;

export function Topbar({ role, busy, ready, newChat, changeRole, home }: {
  role: Role; busy: boolean; ready: boolean;
  newChat: () => void; changeRole: (role: Role) => void; home: () => void;
}) {
  return <header className="topbar">
    <div className="topbar-brand">
      <Brand navigate={home} />
    </div>
    <div className="topbar-end">
      <CustomSelect<Role> className="role-select" label="Переключить роль" options={roles} value={role}
        disabled={busy} onChange={changeRole} />
      <button className="icon-button topbar-add" type="button" aria-label="Новый диалог" title="Новый диалог"
        disabled={busy || !ready} onClick={newChat}><Plus size={20} /></button>
    </div>
  </header>;
}

function recentTitle(item: Recent) {
  try { return (JSON.parse(item.first || '{}') as { text?: string }).text || 'Диалог'; }
  catch { return 'Диалог'; }
}

export function WorkspaceNavigation({ page, isAdmin, historyOpen, detailsOpen, openHistory, openDetails, navigate }: {
  page: WorkspacePage; isAdmin: boolean; historyOpen: boolean; detailsOpen: boolean;
  openHistory: () => void; openDetails: () => void; navigate: (page: WorkspacePage) => void;
}) {
  const DetailsIcon = isAdmin ? Activity : CreditCard;
  return <nav className="app-navigation" aria-label="Рабочее пространство">
    <button type="button" aria-current={page === 'chat' ? 'page' : undefined} onClick={() => navigate('chat')}>
      <MessageSquare size={19} aria-hidden="true" />Ассистент
    </button>
    <button type="button" aria-label={isAdmin ? 'Открыть трассировку' : 'Открыть бизнес-счёт'}
      aria-haspopup="dialog" aria-expanded={detailsOpen} onClick={openDetails}>
      <DetailsIcon size={19} aria-hidden="true" />{isAdmin ? 'Трассировка' : 'Счёт'}
    </button>
    <button type="button" aria-label="История диалогов" aria-haspopup="dialog" aria-expanded={historyOpen} onClick={openHistory}>
      <History size={19} aria-hidden="true" />История
    </button>
    <button type="button" aria-current={page === 'settings' ? 'page' : undefined} onClick={() => navigate('settings')}>
      <Settings size={19} aria-hidden="true" />Настройки
    </button>
    {isAdmin && <button type="button" aria-label="Администрирование"
      aria-current={page === 'admin' ? 'page' : undefined} onClick={() => navigate('admin')}>
      <Shield size={19} aria-hidden="true" />Админ
    </button>}
  </nav>;
}

export function HistoryList({ busy, disabled, recent, chatId, newChat, openChat }: {
  busy: boolean; disabled: boolean; recent: Recent[]; chatId?: string;
  newChat: () => void; openChat: (id: string) => void;
}) {
  return <div className="sidebar">
    <button type="button" className="button primary new-chat" onClick={newChat} disabled={disabled || busy}>
      <Plus size={19} />Новый диалог
    </button>
    <section className="nav-section recent" aria-label="Недавние диалоги">
      <h2>Недавние диалоги</h2>
      {!recent.length && <p>Здесь появятся ваши запросы.</p>}
      {recent.map((item) => {
        const title = recentTitle(item);
        return <button key={item.id} type="button" title={title} disabled={busy}
          className="recent-item" aria-current={chatId === item.id ? 'true' : undefined}
          onClick={() => openChat(item.id)}><MessageSquare size={15} /><span>{title}</span></button>;
      })}
    </section>
    <div className="sandbox-note">
      <FlaskConical size={17} />
      <div><strong>Демонстрационный банк</strong><small>Платежи выполняются в симуляторе.</small></div>
    </div>
  </div>;
}
