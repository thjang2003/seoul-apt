// 접고 펼 수 있는 상세 항목 (v0.27~): 소제목 옆 접기·펼치기 버튼. 접은 항목은 이 기기에 기억하고(lib/folds.ts),
// 제목 줄은 그 항목을 읽는 동안 화면 위에 붙어 있어 어디서든 접을 수 있다.
import { useEffect, useRef, type ReactNode } from 'react';
import { anyOpen, mount, setAllOpen, setOpen, useAnyOpen, useFoldOpen } from '../lib/folds';

interface Props {
  id: string;
  title: string;
  /** 제목 줄에 함께 둘 것 (펼쳤을 때만, 예: 차트 단위) */
  extra?: ReactNode;
  /** 제목에 붙일 id (바로 가기용) */
  headId?: string;
  className?: string;
  children: ReactNode;
}

export function Fold({ id, title, extra, headId, className, children }: Props) {
  const open = useFoldOpen(id);
  const ref = useRef<HTMLElement>(null);
  const head = useRef<HTMLDivElement>(null);
  useEffect(() => mount(id), [id]);
  useEffect(() => {
    const s = ref.current;
    const h = head.current;
    return s && h ? watchStuck(s, h) : undefined;
  }, []);
  useEffect(() => {
    queueStuck();
  }, [open]);
  const hid = headId ?? `fh-${id}`;
  const bodyId = `fb-${id}`;
  const toggle = () => {
    const el = ref.current;
    // 읽던 항목을 접으면(제목이 화면 위에 붙어 있었으면) 그 제목으로 돌아온다
    const back = open && el != null && el.getBoundingClientRect().top < 0;
    setOpen(id, !open);
    if (back) requestAnimationFrame(() => el.scrollIntoView({ block: 'start' }));
  };
  return (
    <section ref={ref} className={`fold${open ? '' : ' shut'}${className ? ` ${className}` : ''}`} aria-labelledby={hid}>
      <div className="fhead" ref={head}>
        <h2 id={hid}>{title}</h2>
        {open && extra}
        <button type="button" className="fbtn" aria-expanded={open} aria-controls={bodyId} onClick={toggle}>
          <Chevron />
          {open ? '접기' : '펼치기'}
          <span className="sr"> {title}</span>
        </button>
      </div>
      <div className="fbody" id={bodyId} hidden={!open}>
        {children}
      </div>
    </section>
  );
}

/** 화면의 항목을 모두 접거나 펴는 버튼 (항목이 없으면 그리지 않는다) */
export function FoldAll() {
  const any = useAnyOpen();
  if (any == null) return null;
  return (
    <button type="button" className={`fbtn all${any ? ' up' : ''}`} onClick={() => setAllOpen(!anyOpen())}>
      <Chevron />
      {any ? '모두 접기' : '모두 펼치기'}
    </button>
  );
}

/** 접힌 항목을 펴고 그 제목으로 간다 (예: "지도에서 위치 보기") */
export function openAndGo(id: string, headId: string) {
  setOpen(id, true);
  requestAnimationFrame(() => {
    // 제목 줄이 화면 위에 붙어 있을 수 있어 항목(section) 자체로 간다
    const h = document.getElementById(headId);
    (h?.closest('.fold') ?? h)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  });
}

// 붙은 제목 줄 표시: 화면 맨 위에 걸친 항목의 제목 줄(붙어 있는 줄)에만 아래 줄을 긋는다.
// 스크롤마다 한 번(다음 그리기 전) 항목 위치를 읽는다. IntersectionObserver는 앱이 다른 사이트 안(아티팩트)에서 열리면
// 화면 경계를 줄여 잡는 값(rootMargin)이 듣지 않아 쓰지 않는다.
const heads = new Map<HTMLElement, HTMLElement>();
let queued = false;
function checkStuck() {
  queued = false;
  for (const [s, h] of heads) {
    const r = s.getBoundingClientRect();
    h.classList.toggle('stuck', r.top < 0 && r.bottom > 0);
  }
}
function queueStuck() {
  if (queued || !heads.size) return;
  queued = true;
  requestAnimationFrame(checkStuck);
}
function watchStuck(s: HTMLElement, h: HTMLElement) {
  if (!heads.size) {
    addEventListener('scroll', queueStuck, { passive: true });
    addEventListener('resize', queueStuck, { passive: true });
  }
  heads.set(s, h);
  queueStuck();
  return () => {
    heads.delete(s);
    h.classList.remove('stuck');
    if (!heads.size) {
      removeEventListener('scroll', queueStuck);
      removeEventListener('resize', queueStuck);
    }
  };
}

const Chevron = () => (
  <svg className="chev" viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
    <path d="M4 6.5l4 4 4-4" />
  </svg>
);
