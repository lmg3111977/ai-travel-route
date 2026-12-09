<script setup lang="ts">
import { nextTick, ref } from "vue";
import {
  HttpError, REPORT_NOTE_MAX, REPORT_REASONS, feedbackErrorText, reportRequest, sendFeedback, type ReportReason,
} from "@ai-travel/core";

// L7 장소 신고(시안 v2-11 "무엇이 틀렸나요?" 시트): 사유 넷 중 하나만 고른다. '그 밖의 문제'를 고르면 글 칸(선택, 300자)이 열린다.
// 좁은 화면은 아래에서 올라오는 시트, 넓은 화면은 가운데 창(모양은 App.vue dialog.report).
const props = defineProps<{ apiBase: string; recId: string | null }>();
const dlg = ref<HTMLDialogElement>();
const place = ref<{ id: string; name_ko: string } | null>(null);
const reason = ref<ReportReason | null>(null);
const note = ref("");
const phase = ref<"open" | "sending" | "sent">("open");
const error = ref("");
let opener: HTMLElement | null = null;
const doneBtn = ref<HTMLButtonElement>();

function open(p: { id: string; name_ko: string }) {
  opener = document.activeElement as HTMLElement | null;
  place.value = p;
  reason.value = null;
  note.value = "";
  phase.value = "open";
  error.value = "";
  const d = dlg.value!;
  if (typeof d.showModal === "function") d.showModal(); else d.setAttribute("open", "");
}
function close() {
  const d = dlg.value!;
  if (typeof d.close === "function") d.close(); else d.removeAttribute("open");
}
function onClose() { opener?.focus?.(); } // 닫으면 연 버튼으로 초점을 돌려준다(접근성 M8)

async function send() {
  const recId = props.recId;
  if (!recId || !place.value || !reason.value || phase.value !== "open") return;
  phase.value = "sending";
  error.value = "";
  try {
    await sendFeedback(props.apiBase, reportRequest(recId, place.value.id, reason.value, note.value));
    phase.value = "sent";
    await nextTick();
    doneBtn.value?.focus(); // 보내기 버튼이 사라져 초점이 BODY로 떨어지지 않게 창의 [닫기]로(감사 A7)
  } catch (e) {
    if (!(e instanceof HttpError)) console.error("신고 보내기 실패", e);
    error.value = feedbackErrorText(e);
    phase.value = "open";
  }
}
defineExpose({ open });
</script>

<template>
  <dialog ref="dlg" class="report" aria-labelledby="rp-title" data-testid="report-dialog" @close="onClose"
          @cancel="phase === 'sending' && $event.preventDefault()">
    <template v-if="phase === 'sent'">
      <h2 id="rp-title">보냈어요</h2>
      <p class="sub" role="status">확인 후 고칠게요. 알려 주셔서 고마워요.</p>
      <div class="row2"><button ref="doneBtn" type="button" class="btn2" data-testid="report-done" @click="close">닫기</button></div>
    </template>
    <form v-else @submit.prevent="send">
      <fieldset>
        <legend id="rp-title">{{ place?.name_ko }} — 무엇이 틀렸나요?</legend>
        <label v-for="r in REPORT_REASONS" :key="r.value" class="radio">
          <input v-model="reason" type="radio" name="report-reason" :value="r.value" />
          <strong v-if="r.value === 'closed'">{{ r.label }}</strong><template v-else>{{ r.label }}</template>
        </label>
      </fieldset>
      <div v-if="reason === 'other'" class="note-field">
        <label for="rp-note">무엇이 틀렸는지 적어 주세요 (선택)</label>
        <textarea id="rp-note" v-model="note" data-testid="report-note" rows="3" :maxlength="REPORT_NOTE_MAX"
                  aria-describedby="rp-note-hint" :disabled="phase === 'sending'"></textarea>
        <p id="rp-note-hint" class="note-hint"><span>이름·연락처 같은 개인정보는 적지 말아 주세요.</span>
          <span class="count">{{ note.length }}/{{ REPORT_NOTE_MAX }}</span></p>
      </div>
      <p v-if="error" class="status error" role="alert">{{ error }}</p>
      <div class="row2">
        <button type="submit" class="btn1" data-testid="report-send" :disabled="!reason || phase === 'sending'">
          {{ phase === "sending" ? "보내는 중…" : "신고 보내기" }}</button>
        <button type="button" class="btn2" :disabled="phase === 'sending'" @click="close">닫기</button>
      </div>
    </form>
  </dialog>
</template>
