import { useEffect, useState } from 'react';
import { Loading, ErrorBox } from './ui/kit';
import { Desktop } from './Desktop';
import { MobileApp } from './MobileApp';
import { Operator } from './Operator';
import { AppProvider, useApp } from './state';

// ≤767px (и узкие сенсорные экраны) — полноэкранное приложение; шире — desktop-оболочка с живым телефоном.
const QUERY = '(max-width: 767px), (max-width: 960px) and (hover: none)';

function useMobile() {
  const [m, setM] = useState(() => matchMedia(QUERY).matches);
  useEffect(() => {
    const q = matchMedia(QUERY);
    const on = () => setM(q.matches);
    q.addEventListener('change', on);
    return () => q.removeEventListener('change', on);
  }, []);
  return m;
}

function Tools() {
  const { go, send, online, busy } = useApp();
  const [dark, setDark] = useState(() => localStorage.getItem('sol62.theme') === 'dark');
  useEffect(() => { document.documentElement.dataset.theme = dark ? 'dark' : 'light'; localStorage.setItem('sol62.theme', dark ? 'dark' : 'light'); }, [dark]);
  return <details className="demo-tools"><summary>Демо ⚙</summary><div>
    <button className="btn btn-ghost" onClick={() => setDark(!dark)}>{dark ? 'Светлая тема' : 'Тёмная тема'}</button>
    {[['Пустой поиск','Найди последний платёж Альфе за январь 2020'],['Без реквизитов','Переведи денег'],['Ошибка суммы','Переведи Альфе -500 BYN']].map(([label, sample]) =>
      <button className="btn btn-ghost" key={label} disabled={!online || busy} onClick={e => { e.currentTarget.closest('details')?.removeAttribute('open'); go({tab:'assistant'}); void send(sample); }}>{label}</button>)}
    <a className="btn btn-primary" href="#/operator">Пульт оператора</a>
  </div></details>;
}

function Root() {
  const { route, session, overviewError, online } = useApp();
  const mobile = useMobile();
  if (online && !session && !route.operator && route.tab !== "assistant") return overviewError ? <ErrorBox text={overviewError} onRetry={() => location.reload()}/> : <Loading/>;
  if (route.operator) return <Operator />;
  return <>{mobile ? <div className="mobile-root"><MobileApp /></div> : <Desktop />}<Tools /></>;
}

export default function App() {
  return <AppProvider><Root /></AppProvider>;
}
