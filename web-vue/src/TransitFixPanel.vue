<script setup lang="ts">
// 대중교통 [추정] 구간 보정 패널(결과.md 5-1-5·5-1-6, 모달 아님): 구글 지도에서 복사한 글을 붙여넣으면 규칙으로 읽어 미리보기를 보이고 확정한다.
// 붙여넣은 글은 읽는 즉시 칸을 비우고 어디에도 저장·전송·출력하지 않는다. 미리보기·못 읽은 줄은 이 컴포넌트 안 임시 상태일 뿐이다(닫기·확정·구간 이동 때 버림).
import { computed, nextTick, reactive, ref, watch } from "vue";
import {
  buildCorrection, canConfirm, editSegment, parseTransitText, previewHeader, previewItemsOf, rereadLine, segmentRows,
  type Correction, type DetailRow, type EditValues, type PreviewItem, type RowPart, type TransitSegment,
} from "@ai-travel/core";

const props = defineProps<{ legKey: string; from: string; to: string; url: string; remaining: number }>();
const emit = defineEmits<{
  close: []; move: [dir: 1 | -1]; read: [a: number, b: number];
  confirm: [c: Correction, chips: { text: string; rect: DOMRect }[]];
}>();

type Stage = "paste" | "preview" | "fail";
const stage = ref<Stage>("paste");
const failReason = ref<"no_start" | "no_segments">("no_start");
const items = ref<PreviewItem[]>([]);
const meta = reactive({ totalMinutes: null as number | null, fare: null as number | null, attribution: null as string | null });
const totalEdited = ref(false); // 시간을 고치거나 줄을 다시 읽으면 머리 요약 대신 구간 분의 합을 쓴다
const area = ref<HTMLTextAreaElement>();
const hasText = ref(false); // 붙여넣기 이벤트 없이 칸에 글이 들어온 경우([읽기] 버튼)
const root = ref<HTMLElement>();

function reset() {
  stage.value = "paste"; items.value = []; editing.value = null; totalEdited.value = false;
  meta.totalMinutes = null; meta.fare = null; meta.attribution = null;
  if (area.value) area.value.value = "";
  hasText.value = false;
}
watch(() => props.legKey, reset); // 다른 구간으로 가면 미리보기·못 읽은 줄을 버린다
function toPaste() { reset(); void nextTick(() => area.value?.focus()); }

/** 글을 읽고 칸을 곧바로 비운다. 원문은 이 함수 안에서만 쓰이고 어디에도 남지 않는다. */
function read(text: string) {
  const p = parseTransitText(text);
  if (area.value) area.value.value = "";
  hasText.value = false;
  if (!p.ok) { stage.value = "fail"; failReason.value = p.reason ?? "no_start"; items.value = []; return; }
  items.value = previewItemsOf(p);
  meta.totalMinutes = p.totalMinutes; meta.fare = p.fare; meta.attribution = p.attribution;
  totalEdited.value = false;
  stage.value = "preview";
  emit("read", p.segments.reduce((n, s) => n + segmentRows(s, true).length, 0), p.unread.length);
}
function onPaste(e: ClipboardEvent) {
  e.preventDefault(); // 글이 칸에 들어가지 않게(칸에 글자가 남지 않는다)
  read(e.clipboardData?.getData("text") ?? "");
}
const onInput = () => { hasText.value = !!area.value?.value; };
const readTyped = () => read(area.value?.value ?? "");

// ───── 미리보기 ─────
const correction = computed(() => buildCorrection(items.value, { totalMinutes: totalEdited.value ? null : meta.totalMinutes, fare: meta.fare, attribution: meta.attribution }));
const unreadCount = computed(() => items.value.filter((i) => i.kind === "unread").length);
const confirmable = computed(() => canConfirm(items.value));
const header = computed(() => (correction.value ? previewHeader(correction.value.minutes, correction.value.transfers, correction.value.kind === "walk") : ""));
type Row = DetailRow & { id: number };
const rowsOf = (i: Extract<PreviewItem, { kind: "seg" }>): Row[] => segmentRows(i.seg, true).map((r) => ({ ...r, id: i.id }));
const chipTexts = computed(() => {
  const c = correction.value;
  if (!c) return [];
  return c.kind === "walk" ? [`${c.minutes}분`] : [`${c.minutes}분`, c.transfers > 0 ? `환승 ${c.transfers}회` : "환승 없음"];
});

// ───── 줄 고치기 ─────
const editing = ref<{ id: number; part: RowPart } | null>(null);
const form = reactive<EditValues>({});
const errors = ref<Record<string, string>>({});
const FIELDS: Record<RowPart, { key: keyof EditValues; label: string; numeric?: boolean }[]> = {
  board: [{ key: "station", label: "역 이름" }, { key: "platform", label: "승강장", numeric: true }],
  alight: [{ key: "station", label: "역 이름" }, { key: "platform", label: "승강장", numeric: true }],
  ride: [{ key: "line", label: "노선" }, { key: "service", label: "종류" }, { key: "headsign", label: "행선" }, { key: "minutes", label: "시간(분)", numeric: true }, { key: "stops", label: "정거장 수", numeric: true }],
  walk: [{ key: "minutes", label: "시간(분)", numeric: true }, { key: "meters", label: "거리(m)", numeric: true }],
};
const digits = (p: string | null | undefined) => /\d+/.exec(p ?? "")?.[0] ?? "";
function startEdit(r: Row) {
  const it = items.value.find((i) => i.id === r.id);
  if (!it || it.kind !== "seg") return;
  const s = it.seg;
  for (const k of Object.keys(form)) delete form[k as keyof EditValues];
  if (s.kind === "walk") Object.assign(form, { minutes: String(s.minutes), meters: s.meters == null ? "" : String(s.meters) });
  else if (r.part === "board") Object.assign(form, { station: s.board.station, platform: digits(s.board.platform) });
  else if (r.part === "alight") Object.assign(form, { station: s.alight?.station ?? "", platform: digits(s.alight?.platform) });
  else Object.assign(form, { line: s.line, service: s.service ?? "", headsign: s.headsign ?? "", minutes: String(s.minutes), stops: s.stops == null ? "" : String(s.stops) });
  errors.value = {};
  editing.value = { id: r.id, part: r.part };
}
async function endEdit(id: number, part: RowPart) {
  editing.value = null;
  await nextTick();
  root.value?.querySelector<HTMLElement>(`[data-edit-btn="${id}-${part}"]`)?.focus();
}
function applyEdit() {
  const e = editing.value;
  const it = e && items.value.find((i) => i.id === e.id);
  if (!e || !it || it.kind !== "seg") return;
  const r = editSegment(it.seg, e.part, form);
  if (!r.ok) { errors.value = r.errors; return; }
  if (r.seg.minutes !== it.seg.minutes) totalEdited.value = true;
  items.value = items.value.map((x) => (x.id === it.id ? { id: x.id, kind: "seg", seg: r.seg as TransitSegment } : x));
  void endEdit(e.id, e.part);
}
function reread(it: Extract<PreviewItem, { kind: "unread" }>) {
  const seg = rereadLine(it.text);
  if (!seg) return;
  totalEdited.value = true;
  items.value = items.value.map((x) => (x.id === it.id ? { id: x.id, kind: "seg", seg } : x));
}
const drop = (id: number) => { items.value = items.value.filter((x) => x.id !== id); };

function confirm() {
  const c = correction.value;
  if (!c || !confirmable.value) return;
  const chips = [...(root.value?.querySelectorAll<HTMLElement>("[data-chip]") ?? [])].map((el) => ({ text: el.textContent ?? "", rect: el.getBoundingClientRect() }));
  emit("confirm", c, chips);
}
defineExpose({ toPaste });
</script>

<template>
  <aside ref="root" class="fix-panel" role="complementary" aria-label="대중교통 구간 보정" data-testid="fix-panel" @keydown.esc="emit('close')">
    <header class="fix-head">
      <h3 class="fix-title" tabindex="-1" data-fix-title data-testid="fix-title">대중교통 구간 보정</h3>
      <div v-if="remaining >= 2" class="fix-nav">
        <button type="button" class="fix-btn" data-testid="fix-prev" @click="emit('move', -1)">이전 구간</button>
        <button type="button" class="fix-btn" data-testid="fix-next" @click="emit('move', 1)">다음 구간</button>
      </div>
      <button type="button" class="fix-x" aria-label="보정 패널 닫기" data-testid="fix-close" @click="emit('close')"><span aria-hidden="true">✕</span></button>
    </header>
    <div class="fix-body">
      <p class="fix-leg" data-testid="fix-leg">{{ from }} → {{ to }}</p>
      <p class="fix-left" data-testid="fix-left">남은 추정 구간 {{ remaining }}곳</p>

      <template v-if="stage === 'paste'">
        <section class="fix-step">
          <h4>1. 구글 지도에서 열기</h4>
          <a v-if="url" class="fix-btn fix-primary" :href="url" target="_blank" rel="noopener noreferrer" data-testid="fix-open-maps">구글 지도 열기<span class="sr">(새 창)</span></a>
        </section>
        <section class="fix-step">
          <h4>2. 이동 방법 글 복사하기</h4>
          <p>열린 지도에서 경로 카드의 '세부정보'를 눌러 단계를 펼친 뒤, 이동 방법 목록의 글만 끌어서 선택하고 복사(Ctrl+C)해 주세요. Ctrl+A로 전체를 복사하면 저장한 장소·최근 항목 같은 내 정보가 섞여요.</p>
        </section>
        <section class="fix-step">
          <h4>3. 붙여넣기</h4>
          <label class="fix-lab" for="fix-paste">복사한 글 붙여넣기</label>
          <textarea id="fix-paste" ref="area" class="fix-area" data-testid="fix-paste" placeholder="여기에 붙여넣기 (Ctrl+V)" autocomplete="off" spellcheck="false"
                    @paste="onPaste" @input="onInput" />
          <button v-if="hasText" type="button" class="fix-btn" data-testid="fix-read" @click="readTyped">읽기</button>
          <p class="fix-note">붙여넣은 글은 읽은 뒤 바로 지워요. 이 기기 밖으로 보내거나 저장하지 않아요.</p>
        </section>
      </template>

      <section v-else-if="stage === 'fail'" class="fix-step" data-testid="fix-fail">
        <h4>{{ failReason === "no_start" ? "이동 방법 글을 찾지 못했어요" : "읽을 수 있는 줄이 없었어요" }}</h4>
        <p>{{ failReason === "no_start" ? "구글 지도에서 경로 카드의 '세부정보'를 눌러 단계를 펼친 뒤 이동 방법 목록의 글만 끌어서 복사해 다시 붙여넣어 주세요." : "복사한 글에 이동 방법이 들어 있는지 확인하고 다시 붙여넣어 주세요." }}</p>
        <button type="button" class="fix-btn" data-testid="fix-repaste" @click="toPaste">다시 붙여넣기</button>
      </section>

      <section v-else class="fix-step" data-testid="fix-preview">
        <p class="fix-head2" data-testid="fix-preview-head">
          <span>{{ header }}</span>
          <span class="fix-chips" aria-hidden="true"><span v-for="t in chipTexts" :key="t" class="fix-chip" data-chip>{{ t }}</span></span>
        </p>
        <p class="fix-sum" data-testid="fix-summary">{{ unreadCount ? `${unreadCount}줄을 읽지 못했어요` : "모두 읽었어요" }}</p>
        <ul class="fix-rows">
          <template v-for="it in items" :key="it.id">
            <li v-if="it.kind === 'unread'" class="pv-row unread" data-testid="fix-unread">
              <span class="pv-lab">읽지 못한 줄</span>
              <input v-model="it.text" class="fix-in" type="text" aria-label="읽지 못한 줄" autocomplete="off" spellcheck="false">
              <span class="pv-help">이 줄을 고친 뒤 [다시 읽기]를 누르거나, [빼기]로 제외할 수 있어요.</span>
              <span class="pv-btns">
                <button type="button" class="fix-btn" data-testid="fix-reread" @click="reread(it)">다시 읽기</button>
                <button type="button" class="fix-btn" data-testid="fix-drop" @click="drop(it.id)">빼기</button>
              </span>
            </li>
            <template v-else>
            <li v-for="r in rowsOf(it)" :key="`${it.id}-${r.part}`" class="pv-row" :class="r.part" data-testid="fix-row">
              <template v-if="editing && editing.id === r.id && editing.part === r.part">
                <span class="pv-lab">{{ r.label }}</span>
                <span v-for="f in FIELDS[r.part]" :key="f.key" class="pv-field">
                  <label :for="`fe-${r.id}-${f.key}`">{{ f.label }}</label>
                  <input :id="`fe-${r.id}-${f.key}`" v-model="form[f.key]" class="fix-in" type="text" :inputmode="f.numeric ? 'numeric' : undefined" autocomplete="off"
                         :aria-invalid="errors[f.key] ? 'true' : undefined" :aria-describedby="errors[f.key] ? `fe-err-${r.id}-${f.key}` : undefined"
                         @keydown.esc.stop.prevent="endEdit(r.id, r.part)" @keydown.enter.prevent="applyEdit">
                  <span v-if="errors[f.key]" :id="`fe-err-${r.id}-${f.key}`" class="pv-err" data-testid="fix-edit-error">{{ errors[f.key] }}</span>
                </span>
                <span class="pv-btns">
                  <button type="button" class="fix-btn" data-testid="fix-apply" @click="applyEdit">적용</button>
                  <button type="button" class="fix-btn" data-testid="fix-cancel" @click="endEdit(r.id, r.part)">취소</button>
                </span>
              </template>
              <template v-else>
                <span class="pv-lab">{{ r.label }}</span>
                <span class="pv-val" :lang="undefined">{{ r.value || "—" }}</span>
                <button type="button" class="fix-btn pv-edit" :data-edit-btn="`${r.id}-${r.part}`" data-testid="fix-edit" :aria-label="`${r.label} 고치기`" @click="startEdit(r)">고치기</button>
              </template>
            </li>
            </template>
          </template>
        </ul>
        <p v-if="correction?.fareText" class="pv-fare" data-testid="fix-fare">{{ correction.fareText }}</p>
        <p v-if="correction?.attribution" class="pv-fare" data-testid="fix-attribution">출처: {{ correction.attribution }}</p>
        <p v-if="!confirmable" id="fix-why" class="pv-help" data-testid="fix-cant">시간이 있는 이동이나 도보가 하나 이상 있어야 확정할 수 있어요.</p>
        <p v-if="unreadCount" class="pv-help" data-testid="fix-skip-note">읽지 못한 줄 {{ unreadCount }}개는 빼고 확정해요.</p>
        <div class="fix-actions">
          <button type="button" class="fix-btn fix-primary" data-testid="fix-confirm" :aria-disabled="confirmable ? undefined : 'true'" :aria-describedby="confirmable ? undefined : 'fix-why'" @click="confirm">이 구간 확정하기</button>
          <button type="button" class="fix-btn" data-testid="fix-repaste" @click="toPaste">다시 붙여넣기</button>
        </div>
      </section>
    </div>
  </aside>
</template>

<style scoped>
/* 지도 무대 오른쪽에 얹는 비모달 패널(결과.md 5-1-5): 막·초점 가두기 없음. 위치는 지도 칸(.map-wrap)과 같은 오른쪽 가장자리에 맞춘다(App.vue 틀 수치와 같은 계산) */
.fix-panel { position: absolute; z-index: 3; box-sizing: border-box; display: flex; flex-direction: column; background: var(--color-bg); color: var(--color-ink);
  border: 1px solid var(--color-line); border-radius: var(--radius-lg); box-shadow: 0 4px 16px var(--color-shadow);
  top: calc(var(--space-md) + var(--size-touch) + var(--space-lg)); bottom: calc(var(--space-xxl) + var(--size-ad-banner) + var(--space-lg));
  right: calc(var(--space-xxl) * 2 + var(--size-ad-side)); width: min(var(--size-panel), calc(100% - var(--size-panel) - var(--space-xxl) * 3 - var(--size-ad-side))); }
@media (max-width: 1100px) { .fix-panel { right: var(--space-xxl); width: min(var(--size-panel), calc(100% - var(--size-panel) - var(--space-xxl) * 2)); } }
.fix-head { flex: none; display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-xs); padding: var(--space-xs) var(--space-xs) var(--space-xs) var(--space-lg); border-bottom: 1px solid var(--color-line); }
.fix-title { flex: 1 1 auto; margin: 0; font-size: var(--font-size-lg); font-weight: 700; }
.fix-nav { display: flex; gap: var(--space-xs); order: 3; flex-basis: 100%; }
.fix-x { width: var(--size-touch); height: var(--size-touch); border: 0; border-radius: 50%; background: transparent; color: var(--color-ink); font-size: var(--font-size-lg); cursor: pointer; }
.fix-x:hover { background: var(--color-surface); }
.fix-body { flex: 1; min-height: 0; overflow-y: auto; padding: var(--space-md) var(--space-lg) var(--space-lg); }
.fix-leg { margin: 0; font-weight: 700; overflow-wrap: anywhere; }
.fix-left { margin: var(--space-xxs) 0 var(--space-md); font-size: var(--font-size-sm); color: var(--color-muted); }
.fix-step { margin: 0 0 var(--space-lg); }
.fix-step h4 { margin: 0 0 var(--space-xs); font-size: var(--font-size-md); font-weight: 700; }
.fix-step p { margin: 0 0 var(--space-sm); font-size: var(--font-size-md); }
.fix-btn { display: inline-flex; align-items: center; justify-content: center; min-height: var(--size-touch); padding: 0 var(--space-md); box-sizing: border-box; border: 1px solid var(--color-line-input); border-radius: var(--radius-md);
  background: var(--color-bg); color: var(--color-ink); font: inherit; font-size: var(--font-size-md); text-decoration: none; cursor: pointer; }
.fix-btn:hover { background: var(--color-surface); }
.fix-primary { background: var(--color-ink); color: var(--color-on-dark); border-color: var(--color-ink); font-weight: 700; }
.fix-primary:hover { background: var(--color-route-ink); border-color: var(--color-route-ink); }
.fix-primary[aria-disabled="true"] { background: var(--color-disabled-bg); color: var(--color-muted); border-color: var(--color-disabled-bg); cursor: default; }
.fix-lab { display: block; margin-bottom: var(--space-xxs); font-size: var(--font-size-md); font-weight: 600; }
.fix-area { display: block; width: 100%; box-sizing: border-box; min-height: 120px; padding: var(--space-sm); border: 1px solid var(--color-line-input); border-radius: var(--radius-md); font: inherit; font-size: var(--font-size-md); resize: vertical; background: var(--color-bg); }
.fix-note { margin: var(--space-xs) 0 0; font-size: var(--font-size-xs); color: var(--color-muted); }
.fix-head2 { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-sm); font-weight: 700; }
.fix-chips { display: inline-flex; gap: var(--space-xs); }
.fix-chip { display: inline-block; padding: 0 var(--space-sm); border-radius: var(--radius-pill); background: var(--color-route); color: var(--color-on-dark); font-size: var(--font-size-sm); font-weight: 700; }
.fix-sum { color: var(--color-muted); }
.fix-rows { list-style: none; margin: 0 0 var(--space-md); padding: 0; }
.pv-row { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-xs) var(--space-sm); min-height: var(--size-touch); padding: var(--space-xs) 0 var(--space-xs) var(--space-md); border-left: var(--size-line) solid var(--color-route); }
.pv-row.walk { border-left: 2px solid var(--color-line-input); }
.pv-row.unread { border-left: 2px dashed var(--color-line-input); background: var(--color-surface); }
.pv-lab { flex: none; min-width: 4.5em; font-size: var(--font-size-sm); color: var(--color-muted); }
.pv-val { flex: 1 1 8em; min-width: 0; overflow-wrap: anywhere; }
.pv-help { flex-basis: 100%; margin: 0; font-size: var(--font-size-sm); color: var(--color-muted); }
.pv-btns { display: flex; gap: var(--space-xs); flex-basis: 100%; }
.pv-field { display: flex; flex-direction: column; flex: 1 1 8em; min-width: 0; font-size: var(--font-size-sm); }
.pv-field label { color: var(--color-muted); }
.fix-in { box-sizing: border-box; width: 100%; min-height: var(--size-touch); padding: 0 var(--space-sm); border: 1px solid var(--color-line-input); border-radius: var(--radius-md); font: inherit; font-size: var(--font-size-md); }
.pv-err { color: var(--color-err); font-size: var(--font-size-sm); }
.pv-fare { margin: 0 0 var(--space-xs); font-size: var(--font-size-md); }
.fix-actions { display: flex; flex-wrap: wrap; gap: var(--space-sm); position: sticky; bottom: calc(var(--space-lg) * -1); padding: var(--space-sm) 0; background: var(--color-bg); }
</style>
