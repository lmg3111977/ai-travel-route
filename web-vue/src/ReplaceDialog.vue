<script setup lang="ts">
import { ref } from "vue";

// D-068 [다른 곳으로 바꾸기] 이유 묻기: '마음에 안 들어요'는 바로 바꾸고, '폐업했어요'는 폐업 신고(closed)도 함께 보낸다(App.vue).
// 서버는 실시간 영업 확인을 하지 않으므로 폐업 신고가 매일 작업의 영업 확인 계기다. 모양은 신고 창과 같다(App.vue dialog.report).
const emit = defineEmits<{ choose: [p: { id: string; name_ko: string }, closed: boolean] }>();
const dlg = ref<HTMLDialogElement>();
const place = ref<{ id: string; name_ko: string } | null>(null);
let opener: HTMLElement | null = null;
let chosen = false;
let downOnBackdrop = false;

function open(p: { id: string; name_ko: string }) {
  opener = document.activeElement as HTMLElement | null;
  place.value = p;
  chosen = false;
  const d = dlg.value!;
  if (typeof d.showModal === "function") d.showModal(); else d.setAttribute("open", "");
}
function close() {
  const d = dlg.value!;
  if (typeof d.close === "function") d.close(); else d.removeAttribute("open");
}
function choose(closed: boolean) {
  chosen = true;
  close();
  emit("choose", place.value!, closed);
}
function onClose() { if (!chosen) opener?.focus?.(); } // 고르면 초점은 바꾸기가 정한다(바뀐 카드·실패 문구)
// 바깥(::backdrop)을 누르면 대상이 dialog 자신이다. 창 안쪽 여백도 대상이 dialog라 누른 점이 창 사각형 밖인지도 본다
// (DocDialog는 여백 0이라 대상만 봄). 신고 창은 글 칸이 있어 바깥 클릭으로 닫지 않는다.
function outside(e: MouseEvent) {
  const r = dlg.value!.getBoundingClientRect();
  return e.target === dlg.value && (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom);
}
function onDown(e: PointerEvent) { downOnBackdrop = outside(e); }
function onClick(e: MouseEvent) { if (downOnBackdrop && outside(e)) close(); }
defineExpose({ open });
</script>

<template>
  <dialog ref="dlg" class="report" aria-labelledby="rd-title" data-testid="replace-dialog"
          @close="onClose" @pointerdown="onDown" @click="onClick">
    <h2 id="rd-title">{{ place?.name_ko }} — 왜 바꾸시나요?</h2>
    <p class="sub">폐업했다면 알려 주세요. 확인한 뒤 추천에서 뺄게요.</p>
    <div class="row2">
      <button type="button" class="btn2" data-testid="replace-dislike" @click="choose(false)">마음에 안 들어요</button>
      <button type="button" class="btn2" data-testid="replace-closed" @click="choose(true)">폐업했어요</button>
    </div>
    <div class="row2"><button type="button" class="btn2" data-testid="replace-cancel" @click="close">닫기</button></div>
  </dialog>
</template>
