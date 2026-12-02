import { Mic, Square } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useApp } from '../state';

interface Recognition {
  processLocally: boolean; lang: string; interimResults: boolean;
  onresult: ((e:{results:ArrayLike<ArrayLike<{transcript:string}>>})=>void)|null;
  onerror: ((e:{error:string})=>void)|null; onend:(()=>void)|null;
  start():void; stop():void; abort():void;
}
interface Engine {
  new():Recognition;
  available?(options:{langs:string[];processLocally:true}):Promise<string>;
  install?(options:{langs:string[];processLocally:true}):Promise<boolean>;
}

export function Voice({onText}:{onText:(text:string)=>void}) {
  const {locale}=useApp();
  const [active,setActive]=useState(false);
  const [note,setNote]=useState('');
  const ref=useRef<Recognition>();
  const recorder=useRef<MediaRecorder>();
  const [working,setWorking]=useState(false);
  const mounted=useRef(true);
  useEffect(()=>{
    mounted.current=true;
    return ()=>{
      mounted.current=false;
      const rec=recorder.current;
      if(rec && rec.state!=='inactive') rec.stop();
    };
  },[]);
  const russian=async()=>{
    setWorking(true);
    try {
      const stream=await navigator.mediaDevices.getUserMedia({audio:true});
      if(!mounted.current){stream.getTracks().forEach(t=>t.stop());return;}
      let rec:MediaRecorder;
      try { rec=new MediaRecorder(stream); }
      catch(e){stream.getTracks().forEach(t=>t.stop());throw e;}
      recorder.current=rec;
      const chunks:BlobPart[]=[];
      const timer=window.setTimeout(()=>{if(rec.state==='recording')rec.stop();},55000);
      rec.ondataavailable=e=>chunks.push(e.data);
      rec.onstop=async()=>{
        clearTimeout(timer);
        stream.getTracks().forEach(t=>t.stop());
        if(!mounted.current)return;
        setActive(false); setWorking(true); setNote('Распознаю запись на этом компьютере…');
        try {
          const decoder=new OfflineAudioContext(1,1,16000);
          const clip=await decoder.decodeAudioData(await new Blob(chunks).arrayBuffer());
          const pcm=new Int16Array(clip.length);
          const samples=clip.getChannelData(0);
          for(let i=0;i<pcm.length;i++)pcm[i]=Math.round(Math.max(-1,Math.min(1,samples[i]))*32767);
          const response=await fetch('/api/dictation',{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:pcm.buffer});
          if(!response.ok)throw Error('Локальный сервис диктовки недоступен');
          const {text}=await response.json();
          if(mounted.current){if(text)onText(text);setNote(text?'':'Речь не распознана. Попробуйте ещё раз.');}
        }catch(e){if(mounted.current)setNote((e as Error).message);}
        finally{if(mounted.current)setWorking(false);}
      };
      rec.start();setActive(true);setNote('Идёт запись. Нажмите ещё раз, чтобы закончить.');
    }catch(e){setNote((e as Error).message);}
    finally{if(mounted.current)setWorking(false);}
  };

  useEffect(()=>()=>{ref.current?.abort();},[]);
  const start=async()=>{
    if(active){if(recorder.current?.state==='recording')recorder.current.stop(); else ref.current?.stop();return;}
    if(locale==='ru'){await russian();return;}
    const host=window as Window & {SpeechRecognition?:Engine;webkitSpeechRecognition?:Engine};
    const Engine=host.SpeechRecognition || host.webkitSpeechRecognition;
    if(!Engine || !('processLocally' in Engine.prototype)){setNote('Для локальной диктовки нужен браузер с распознаванием на устройстве.');return;}
    const lang={ru:'ru-RU',be:'be-BY',en:'en-US'}[locale];
    try {
      const options={langs:[lang],processLocally:true as const};
      const status=await Engine.available?.(options);
      if(status==='downloadable' && Engine.install){setNote('Загрузка языкового пакета…'); if(!await Engine.install(options))throw Error('Языковой пакет недоступен');}
      if(status==='unavailable')throw Error('Локальный пакет для выбранного языка недоступен');
      const engine=new Engine();ref.current=engine;
      engine.processLocally=true;engine.lang=lang;engine.interimResults=false;
      engine.onresult=e=>onText(Array.from(e.results).map(r=>r[0].transcript).join(' '));
      engine.onerror=e=>setNote('Диктовка: '+e.error);
      engine.onend=()=>setActive(false);
      engine.start();setActive(true);setNote('');
    } catch(e){setActive(false);setNote((e as Error).message);}
  };
  return <><button type="button" disabled={working} className="icon-btn" aria-label="Диктовка" aria-pressed={active} onClick={()=>void start()}>{active?<Square size={17}/>:<Mic size={17}/>}</button>{note && <small className="voice-note" role="status" onClick={()=>setNote('')}>{note}</small>}</>;
}
