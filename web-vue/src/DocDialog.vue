<script setup lang="ts">
import { nextTick, ref } from "vue";
import { DOC_TITLE, docLinkPath, type DocPath } from "./docs";
import LegalPage from "./LegalPage.vue";
import AttributionsPage from "./AttributionsPage.vue";

// 출처·방침·약관 팝업(2026-12-09 민규): 화면 가운데·비율 --doc-ratio(App.vue dialog.doc)·바깥 어둡게.
// 바깥 클릭·X·Esc로 닫고, 닫으면 연 링크로 초점을 돌려준다(접근성 M8과 같음). 본문은 /privacy 등 페이지와 같은 부품(정본 문구 그대로).
const dlg = ref<HTMLDialogElement>();
const body = ref<HTMLElement>();
const path = ref<DocPath | null>(null);
let opener: HTMLElement | null = null;
let downOnBackdrop = false;
const openCount = ref(0); // 팝업을 열 때마다 +1: LegalPage의 판 선택(이전판·새 판)이 다음에 열 때 남지 않게 key에 넣음

async function show(p: DocPath) {
  path.value = p;
  await nextTick();
  if (body.value) body.value.scrollTop = 0;
}
// 이름·본문을 먼저 그린 뒤 연다(화면 읽기가 창 이름을 바로 읽게). opener: Safari는 클릭한 링크에 초점을 주지 않아 직접 받는다
async function open(p: DocPath, from?: HTMLElement | null) {
  opener = from ?? (document.activeElement as HTMLElement | null);
  openCount.value++;
  await show(p);
  const d = dlg.value!;
  if (typeof d.showModal === "function") d.showModal(); else d.setAttribute("open", "");
  if (body.value) body.value.scrollTop = 0; // 닫혀 있던 창은 스크롤을 못 맞추므로 연 뒤 한 번 더
}
function close() {
  const d = dlg.value!;
  if (typeof d.close === "function") d.close(); else d.removeAttribute("open");
}
function onClose() { opener?.focus?.(); }
// 창 바깥(::backdrop)을 누르면 대상이 dialog 자신이다. 글을 고르다 바깥에서 손을 뗀 경우는 닫지 않는다.
function onDown(e: PointerEvent) { downOnBackdrop = e.target === dlg.value; }
function onClick(e: MouseEvent) {
  if (e.target === dlg.value) {
    if (downOnBackdrop) close();
    return;
  }
  const p = docLinkPath(e); // 문서 안의 /privacy 같은 링크는 팝업 내용만 바꾼다
  if (p) { e.preventDefault(); void show(p).then(() => body.value?.focus()); } // 누른 링크가 사라지므로 초점은 본문 칸으로
}
defineExpose({ open });
</script>

<template>
  <dialog ref="dlg" class="doc" :aria-label="path ? DOC_TITLE[path] : undefined" data-testid="doc-dialog"
          @close="onClose" @pointerdown="onDown" @click="onClick">
    <div class="doc-in">
      <button type="button" class="doc-x" aria-label="닫기" data-testid="doc-close" @click="close">✕</button>
      <div ref="body" class="doc-body" tabindex="0" role="region" :aria-label="path ? `${DOC_TITLE[path]} 본문` : undefined">
        <template v-if="path">
          <AttributionsPage v-if="path === '/attributions'" :in-dialog="true" />
          <LegalPage v-else :key="`${path}-${openCount}`" :path="path" :in-dialog="true" />
        </template>
      </div>
    </div>
  </dialog>
</template>
