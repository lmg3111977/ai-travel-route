<script setup lang="ts">
import { ref } from "vue";
import { SEG_LEN, checkDate, flowDigits, padSegment, parseDateText, submitDate, type DateSegs } from "@ai-travel/core";

// '다른 날짜' 연·월·일 세 칸(설계/디자인/screens/메인.md 3절). 계산은 core date-input.ts, 여기는 초점·커서만.
// 칸에 maxlength를 걸지 않는다(빠르게 친 여러 숫자가 한 입력에 묶여 들어오면 넘친 숫자를 버리므로).
const props = defineProps<{ min: string; max: string }>();
const emit = defineEmits<{ pick: [date: string] }>();
const segs = ref<HTMLInputElement[]>([]);
const error = ref("");
const invalid = ref<number[]>([]); // aria-invalid를 붙일 칸
const NAMES = ["연도", "월", "일"];

const values = (): DateSegs => segs.value.map((s) => s.value) as DateSegs;
function setValues(v: DateSegs) { v.forEach((x, i) => { segs.value[i].value = x; }); }
function to(k: number, end: boolean) {
  const s = segs.value[k];
  s.focus();
  const n = end ? s.value.length : 0;
  s.setSelectionRange?.(n, n);
}
function check() {
  const r = checkDate(values(), props.min, props.max);
  error.value = r.error ?? "";
  invalid.value = r.bad === undefined ? [] : [r.bad];
  if (r.date) emit("pick", r.date);
}

/** [루트 만들기] 때 검사: null = 세 칸이 비어 그 전 날짜로 보냄, false = 막음(안내·aria-invalid·첫 문제 칸 초점), 문자열 = 보낼 날짜.
 * 한 자리 월·일은 0을 붙여 칸에도 적는다. 맞아도 pick을 내지 않는다(다음 질문을 열지 않게). */
function validate(): string | null | false {
  const r = submitDate(values(), props.min, props.max);
  if (!r) return null;
  setValues(r.values);
  error.value = r.error ?? "";
  invalid.value = r.bad;
  if (r.date) return r.date;
  to(r.bad[0], true);
  return false;
}
defineExpose({ validate });

function onInput(e: Event, k: number) {
  const s = segs.value[k];
  if ((e as InputEvent).inputType?.startsWith("delete")) { // 지우기는 커서를 옮기지 않는다
    s.value = s.value.replace(/\D/g, "");
    check();
    return;
  }
  const r = flowDigits(values(), k, s.value);
  setValues(r.values);
  to(r.focus, true);
  check();
}

function onKeydown(e: KeyboardEvent, k: number) {
  const s = segs.value[k];
  if (["-", ".", "/", " "].includes(e.key)) { // 구분자: 한 자리 월·일을 채우고 다음 칸으로
    e.preventDefault();
    s.value = padSegment(s.value, k);
    if (k < 2 && s.value) to(k + 1, false);
    check();
  } else if (e.key === "Enter") {
    e.preventDefault(); // 폼 제출 막기(제출은 [루트 만들기]로만)
  } else if (k > 0 && s.selectionStart === 0 && s.selectionEnd === 0 && (e.key === "Backspace" || e.key === "ArrowLeft")) {
    e.preventDefault();
    to(k - 1, true);
  } else if (k < 2 && e.key === "ArrowRight" && s.selectionStart === s.value.length) {
    e.preventDefault();
    to(k + 1, false);
  }
}

function onPaste(e: ClipboardEvent) {
  const v = parseDateText(e.clipboardData?.getData("text") ?? "");
  if (!v) return;
  e.preventDefault();
  setValues(v);
  to(v[2] ? 2 : v[1] ? 1 : 0, true);
  check();
}

/** 상자 전체를 누르면 비어 있는 첫 칸으로(입력칸과 같은 방식, 접근성 M9). */
function onBoxClick(e: MouseEvent) {
  if ((e.target as Element).tagName === "INPUT") return;
  const k = segs.value.findIndex((s, i) => s.value.length < SEG_LEN[i]);
  to(k < 0 ? 2 : k, true);
}
</script>

<template>
  <div class="opt other" @click="onBoxClick">
    <span id="d-lab" class="b">다른 날짜</span>
    <span class="dseg" role="group" aria-labelledby="d-lab" data-testid="date-seg">
      <template v-for="(n, k) in NAMES" :key="n">
        <span v-if="k" class="sep" aria-hidden="true">-</span>
        <input :ref="(el) => { if (el) segs[k] = el as HTMLInputElement; }" :class="['num', { y: k === 0 }]" :aria-label="n"
               :placeholder="n" :aria-invalid="invalid.includes(k) ? 'true' : undefined" inputmode="numeric" pattern="[0-9]*" autocomplete="off" aria-describedby="d-err"
               @input="onInput($event, k)" @keydown="onKeydown($event, k)" @paste="onPaste" />
      </template>
    </span>
    <span id="d-err" class="derr" role="alert" data-testid="date-error">{{ error }}</span>
  </div>
</template>
