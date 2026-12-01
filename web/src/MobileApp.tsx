// Одно мобильное приложение: и полноэкранное (≤767px / PWA), и внутри телефона на desktop.
import { FileText, Home as HomeIcon, MoreHorizontal, Sparkles } from 'lucide-react';
import { Assistant } from './screens/Assistant';
import { Documents } from './screens/Documents';
import { Home } from './screens/Home';
import { More } from './screens/More';
import { useApp, type Tab } from './state';
import { OfflineBanner } from './ui/kit';

export function MobileApp() {
  const { route, go, t, overview } = useApp();
  const tabs: { id: Tab; label: string; icon: typeof HomeIcon; badge?: number }[] = [
    { id: 'home', label: t.home, icon: HomeIcon },
    { id: 'documents', label: t.documents, icon: FileText, badge: overview?.to_sign.length },
    { id: 'assistant', label: t.assistant, icon: Sparkles },
    { id: 'more', label: t.more, icon: MoreHorizontal },
  ];
  return (
    <div className="mobile-app" data-tab={route.tab}>
      <OfflineBanner />
      <main className="app-main" id="main">
        {route.tab === 'home' && <Home />}
        {route.tab === 'documents' && <Documents />}
        {route.tab === 'assistant' && <Assistant />}
        {route.tab === 'more' && <More />}
      </main>
      <nav className="tabbar" aria-label="Navigation">
        {tabs.map(tb => (
          <button key={tb.id} className={route.tab === tb.id ? 'on' : ''} aria-current={route.tab === tb.id ? 'page' : undefined}
            onClick={() => go({ tab: tb.id, convId: tb.id === 'assistant' ? undefined : undefined })}>
            <tb.icon size={22} aria-hidden="true" />
            <span>{tb.label}</span>
            {!!tb.badge && <i className="badge">{tb.badge}</i>}
          </button>
        ))}
      </nav>
    </div>
  );
}
