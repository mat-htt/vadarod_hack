import { useEffect, useState } from 'react';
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

function Root() {
  const { route } = useApp();
  const mobile = useMobile();
  if (route.operator) return <Operator />;
  return mobile ? <div className="mobile-root"><MobileApp /></div> : <Desktop />;
}

export default function App() {
  return <AppProvider><Root /></AppProvider>;
}
