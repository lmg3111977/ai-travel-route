// 대중교통 [추정] 구간 보정의 화면 상태 묶음(결과.md 5-1). 값 규칙은 core(transit-fix-state·transit-correction), 여기는 시간·초점·움직임만 맡는다.
// 보정 값·붙여넣은 글은 이 파일의 메모리에만 있다(저장소·서버 0).
import { computed, nextTick, onBeforeUnmount, ref, watch, type Ref } from "vue";
import {
  bannerOf, correctedCount, correctionFor, dayView, dismissBanner, emptyFix, estimatedLegs, fixText, isCorrected, isMultiDay, motion, pendingLegs, reconcileFix,
  setCorrection, transitFixUrl, type Banner, type Correction, type EstLeg, type FixState, type RouteState,
} from "@ai-travel/core";

export const DESKTOP_QUERY = "(pointer: fine) and (min-width: 641px)";
export const DONE_HOLD_MS = 3000; // 완료 문구가 머무는 시간(M9 ①, 결과.md 5-1-4)
const ms = (t: string) => parseFloat(t);
const reduceMotion = () => !!window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;

/** 한 구간의 화면 키(구간 줄 data-fix-key와 같음): 날(단일 루트 0)|from|to */
export const legKey = (day: number | null, leg: { from: string; to: string }) => `${day ?? 0}|${leg.from}|${leg.to}`;

export interface FlyChip { id: number; text: string; left: number; top: number; dx: number; dy: number; delay: number; go: boolean }

export function useTransitFix(o: {
  state: Ref<RouteState>;
  tab: Ref<"all" | number>;
  selectTab: (t: "all" | number) => void;
  /** 지금 구간을 지도·시간표에서 고른 것으로 표시(null이면 해제) */
  focusLeg: (to: string | null) => void;
}) {
  const fix = ref<FixState>(emptyFix());
  const msg = ref(""); // 눈에 안 보이는 role="status" 한 곳이 읽는다
  const hiding = ref(false); // 배너 높이가 접히는 중(M9)
  const flash = ref<string | null>(null); // 방금 바뀐 구간 줄(--color-route-soft 강조)
  /** 바꾸기로 보정이 사라졌다는 알림. 바꾸기 결과 알림과 같은 읽기 영역에서 그 뒤에 이어 읽도록 App이 붙인다(결과.md 5-1-8). */
  const drop = ref("");
  const chips = ref<FlyChip[]>([]);
  const open = ref(false);
  const cur = ref<EstLeg | null>(null);
  let opener: HTMLElement | null = null;
  const timers = new Set<ReturnType<typeof setTimeout>>();
  const later = (fn: () => void, t: number) => { const id = setTimeout(() => { timers.delete(id); fn(); }, t); timers.add(id); return id; };
  const cancel = (id?: ReturnType<typeof setTimeout>) => { if (id !== undefined) { clearTimeout(id); timers.delete(id); } };
  onBeforeUnmount(() => { timers.forEach(clearTimeout); timers.clear(); mq?.removeEventListener?.("change", onMq); });

  // ───── 기기 판별: 마우스(pointer: fine) + 폭 641px 이상일 때만 보정(결과.md 5-1-4). matchMedia가 없으면 보정 불가로 본다 ─────
  const mq = typeof window !== "undefined" ? window.matchMedia?.(DESKTOP_QUERY) : undefined;
  const desktop = ref(!!mq?.matches);
  const onMq = (e: MediaQueryListEvent) => { desktop.value = e.matches; };
  mq?.addEventListener?.("change", onMq);
  watch(desktop, (d) => { if (!d) closePanel(); }); // 폭이 640px 이하로 줄면 패널을 닫는다(확정한 값은 유지)

  // ───── 확정 값 정리: 새 결과가 오면 rec_id·from→to로 유지/버림(5-1-8) ─────
  watch(o.state, (s) => {
    const before = fix.value;
    const r = reconcileFix(before, s);
    fix.value = r.fix;
    if (r.dropped > 0 && s.phase === "done") drop.value = fixText.dropped(pendingLegs(s, r.fix).length); // 바꾸기 결과 알림(replace-status)에 이어 붙는다
    if (before.recId !== s.recId) { discard(); closePanel(false); }
    else if (cur.value && !estimatedLegs(s).some((e) => legKey(e.day, e.leg) === legKey(cur.value!.day, cur.value!.leg))) { // 열려 있던 구간이 사라짐
      cur.value = null;
      discard(); // 사라진 구간 키로 날아오던 칩은 보정을 넣지 않는다
      if (open.value) { const next = pendingLegs(s, r.fix)[0]; if (next) goto(next, false); else closePanel(false); }
    }
  }, { flush: "sync" });

  const banner = computed<Banner>(() => bannerOf(fix.value, o.state.value, desktop.value));
  const remaining = computed(() => pendingLegs(o.state.value, fix.value));
  /** 지도 선·구간 줄이 쓰는 "보정했나" 물음 */
  const corrected = (leg: { from: string; to: string }, day: number | null) => isCorrected(fix.value, day, leg);

  // 완료 문구는 3초 머문 뒤 접힌다(M9 ①). 3초는 reduced-motion에서도 그대로(읽을 시간), 접힘만 즉시
  let doneTimer: ReturnType<typeof setTimeout> | undefined, foldTimer: ReturnType<typeof setTimeout> | undefined;
  watch(() => banner.value.kind, (k) => {
    cancel(doneTimer); doneTimer = undefined; cancel(foldTimer); foldTimer = undefined;
    if (k === "done") doneTimer = later(() => collapse(() => { fix.value = { ...fix.value, doneHidden: true }; }), DONE_HOLD_MS);
    else hiding.value = false;
  }, { immediate: true });
  function collapse(done: () => void) {
    if (reduceMotion()) { done(); hiding.value = false; return; }
    hiding.value = true;
    cancel(foldTimer); foldTimer = later(() => { foldTimer = undefined; done(); hiding.value = false; }, ms(motion.settle));
  }
  /** 터치·모바일 안내 배너 [✕ 안내 닫기]: 3초 대기 없이 바로 접힌다(M9 ②). 같은 추천 안에서는 다시 안 보인다. */
  function dismissTouch() { collapse(() => { fix.value = dismissBanner(fix.value); }); }

  // ───── 패널 ─────
  const nameOf = (day: number | null, id: string): string => {
    const v = day == null ? o.state.value : dayView(o.state.value, day);
    return id === "start" ? v.start?.name_ko ?? "출발지" : v.places.find((p) => p.id === id)?.name_ko ?? id;
  };
  const info = computed(() => {
    const c = cur.value;
    if (!c) return null;
    const v = c.day == null ? o.state.value : dayView(o.state.value, c.day);
    return { key: legKey(c.day, c.leg), from: nameOf(c.day, c.leg.from), to: nameOf(c.day, c.leg.to), url: transitFixUrl(c.leg, v.places, v.start) };
  });

  function goto(t: EstLeg, focusTitle = true) {
    cur.value = t;
    if (t.day != null && o.tab.value !== t.day) o.selectTab(t.day);
    o.focusLeg(t.leg.to);
    open.value = true;
    if (focusTitle) void nextTick(() => document.querySelector<HTMLElement>("[data-fix-title]")?.focus());
  }
  /** 지금 날 → 다음 날 순서로 첫 남은 구간(배너 버튼). 구간 줄의 [이 구간 보정하기]는 그 구간을 직접 넘긴다. */
  function openPanel(from: HTMLElement | null, target?: { day: number | null; leg: { from: string; to: string } }) {
    if (!desktop.value) return;
    flush();
    opener = from;
    const all = estimatedLegs(o.state.value), pend = pendingLegs(o.state.value, fix.value);
    const t = target ? all.find((e) => legKey(e.day, e.leg) === legKey(target.day, target.leg)) : (pend.find((e) => e.day == null || e.day >= (typeof o.tab.value === "number" ? o.tab.value : 1)) ?? pend[0]);
    if (t) goto(t);
  }
  /** [이전 구간]·[다음 구간]: 남은 구간을 돌아가며(날을 넘나듦). */
  function move(dir: 1 | -1) {
    flush();
    const all = estimatedLegs(o.state.value), here = cur.value ? legKey(cur.value.day, cur.value.leg) : "";
    const at = all.findIndex((e) => legKey(e.day, e.leg) === here);
    for (let i = 1; i <= all.length; i++) {
      const e = all[(((at + dir * i) % all.length) + all.length) % all.length];
      if (legKey(e.day, e.leg) !== here && !isCorrected(fix.value, e.day, e.leg)) { goto(e); return; }
    }
  }
  function closePanel(restoreFocus = true, focusKey?: string) {
    flush();
    if (!open.value) return;
    open.value = false;
    cur.value = null;
    o.focusLeg(null);
    if (!restoreFocus && !focusKey) return;
    const el = opener;
    void nextTick(() => {
      const tgt = focusKey ? document.querySelector<HTMLElement>(`[data-fix-pick="${focusKey}"]`) : el && el.isConnected ? el : null;
      tgt?.focus();
    });
  }

  // ───── 확정: 칩 날아가기(M8) → 값 교체 → 다음 구간 ─────
  let pendingCommit: (() => void) | null = null, flyTimer: ReturnType<typeof setTimeout> | undefined, advanceTimer: ReturnType<typeof setTimeout> | undefined, flashTimer: ReturnType<typeof setTimeout> | undefined;
  /** 칩이 닿았다: 값·배지를 바꾼다(commit이 다음 구간으로 넘어갈 시간표도 잡는다). */
  function land() {
    cancel(flyTimer); flyTimer = undefined;
    const c = pendingCommit; pendingCommit = null;
    chips.value = [];
    c?.();
  }
  /** 날아가는 중이면 지금 바로 최종 상태로, 다음 구간으로 넘어가기는 하지 않는다(닫기·구간 이동·다시 확정은 사용자가 이끄는 중). */
  function flush() {
    land();
    cancel(advanceTimer); advanceTimer = undefined;
  }
  /** 새 추천이 오면 날아가던 값은 새 결과에 쓰지 않고 버린다. */
  function discard() { cancel(flyTimer); flyTimer = undefined; cancel(advanceTimer); advanceTimer = undefined; pendingCommit = null; chips.value = []; }
  function confirm(c: Correction, from: { text: string; rect: DOMRect }[]) {
    flush();
    const t = cur.value;
    if (!t) return;
    const key = legKey(t.day, t.leg);
    const commit = () => {
      pendingCommit = null;
      chips.value = [];
      fix.value = setCorrection(fix.value, t.day, t.leg, c);
      const left = pendingLegs(o.state.value, fix.value).length;
      msg.value = fixText.confirmed(nameOf(t.day, t.leg.from), nameOf(t.day, t.leg.to), c.kind === "walk", c.minutes, left, correctedCount(o.state.value, fix.value));
      if (!reduceMotion()) { flash.value = key; cancel(flashTimer); flashTimer = later(() => { flash.value = null; }, ms(motion.settle)); }
      // 줄이 바뀐 뒤에야 패널이 다음 구간으로(한 번에 한 곳)
      const next = () => { advanceTimer = undefined; if (!left) closePanel(true, key); else goto(pendingLegs(o.state.value, fix.value).find((e) => legKey(e.day, e.leg) !== key) ?? pendingLegs(o.state.value, fix.value)[0]); };
      if (reduceMotion()) next(); else advanceTimer = later(next, ms(motion.settle));
    };
    const target = document.querySelector<HTMLElement>(`[data-fix-target="${key}"]`)?.getBoundingClientRect();
    if (reduceMotion() || !target || !from.length) { commit(); return; } // 칩 DOM을 아예 만들지 않는다(M8 reduced-motion)
    pendingCommit = commit;
    chips.value = from.map((f, i) => ({ id: i, text: f.text, left: f.rect.left, top: f.rect.top, dx: target.left - f.rect.left, dy: target.top - f.rect.top, delay: i * 80, go: false }));
    void nextTick(() => requestAnimationFrame?.(() => { chips.value = chips.value.map((x) => ({ ...x, go: true })); }) ?? (chips.value = chips.value.map((x) => ({ ...x, go: true }))));
    flyTimer = later(land, ms(motion.fly) + 80 * (from.length - 1));
  }

  const correctionOf = (day: number | null, leg: { from: string; to: string }) => correctionFor(fix.value, day, leg);
  /** 여러 날 결과인지(구간 줄의 날 키 계산에 씀). */
  const multi = computed(() => isMultiDay(o.state.value));
  /** 화면 읽기 알림 한 줄(눈에 안 보이는 role="status")을 바꾼다. */
  const say = (t: string) => { msg.value = t; };
  return { say, fix, msg, drop, hiding, flash, chips, open, cur, info, banner, remaining, desktop, multi, corrected, correctionOf, openPanel, move, closePanel, confirm, flush, dismissTouch };
}
