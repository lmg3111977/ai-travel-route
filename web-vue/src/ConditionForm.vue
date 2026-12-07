<script setup lang="ts">
import { computed } from "vue";
import { NOTE_MAX, clampStartTime, latestStartTime, maxTripDate, minTripDate, type City, type RouteRequest, type Theme } from "@ai-travel/core";

const props = defineProps<{ cities: City[]; disabled: boolean }>();
const form = defineModel<Required<Omit<RouteRequest, "seed" | "turnstile_token" | "exclude_ids">>>({ required: true });
const emit = defineEmits<{ submit: [] }>();

const START_LABELS: Record<string, string> = { namba: "난바", umeda: "우메다" };
const THEMES: { value: Theme; label: string }[] = [
  { value: "sight", label: "관광지" }, { value: "food", label: "맛집" }, { value: "cafe", label: "카페" },
];
const chips = {
  budget: [["low", "아껴서"], ["mid", "보통"], ["high", "넉넉히"]],
  companion: [["solo", "혼자"], ["friends", "친구"], ["couple", "연인"], ["family", "가족"]],
  lesser_known: [["low", "유명한 곳 위주"], ["mid", "반반"], ["high", "덜 알려진 곳 위주"]],
} as const;

const city = computed(() => props.cities.find((c) => c.code === form.value.city));
const startPoints = computed(() => Object.keys(city.value?.start_points ?? { namba: 0, umeda: 0 }));
const canSubmit = computed(() => !props.disabled && form.value.themes.length > 0 && !!form.value.trip_date);

function setDuration(d: "half" | "full") {
  form.value.duration = d;
  form.value.start_time = clampStartTime(form.value.start_time, d);
}

function toggleTheme(t: Theme) {
  const has = form.value.themes.includes(t);
  form.value.themes = has ? form.value.themes.filter((x) => x !== t) : [...form.value.themes, t];
}
</script>

<template>
  <form class="conditions" @submit.prevent="canSubmit && emit('submit')">
    <label>도시
      <select v-model="form.city" data-testid="city">
        <option v-for="c in cities" :key="c.code" :value="c.code">{{ c.name_ko }}</option>
        <option v-if="!cities.length" value="osaka">오사카</option>
      </select>
    </label>
    <label>여행 날짜
      <input v-model="form.trip_date" type="date" :min="minTripDate()" :max="maxTripDate()" required data-testid="trip-date" />
    </label>
    <fieldset>
      <legend>기간</legend>
      <button v-for="[v, l] in [['half', '반나절'], ['full', '하루']]" :key="v" type="button" class="chip"
              :class="{ on: form.duration === v }" @click="setDuration(v as 'half' | 'full')">{{ l }}</button>
    </fieldset>
    <label>출발 시각
      <input v-model="form.start_time" type="time" min="06:00" :max="latestStartTime(form.duration)" step="600" required />
      <small>{{ form.duration === 'full' ? '하루' : '반나절' }} 일정은 {{ latestStartTime(form.duration) }}까지 출발할 수 있어요(자정 전에 끝나도록)</small>
    </label>
    <fieldset>
      <legend>출발 지점</legend>
      <button v-for="sp in startPoints" :key="sp" type="button" class="chip" :class="{ on: form.start_point === sp }"
              @click="form.start_point = sp as 'namba' | 'umeda'">{{ START_LABELS[sp] ?? sp }}</button>
    </fieldset>
    <fieldset>
      <legend>테마 (1개 이상)</legend>
      <button v-for="t in THEMES" :key="t.value" type="button" class="chip" :class="{ on: form.themes.includes(t.value) }"
              :data-testid="`theme-${t.value}`" @click="toggleTheme(t.value)">{{ t.label }}</button>
    </fieldset>
    <fieldset>
      <legend>예산</legend>
      <button v-for="[v, l] in chips.budget" :key="v" type="button" class="chip" :class="{ on: form.budget === v }"
              @click="form.budget = v">{{ l }}</button>
    </fieldset>
    <fieldset>
      <legend>동행</legend>
      <button v-for="[v, l] in chips.companion" :key="v" type="button" class="chip" :class="{ on: form.companion === v }"
              @click="form.companion = v">{{ l }}</button>
    </fieldset>
    <fieldset>
      <legend>덜 알려진 곳 비율</legend>
      <button v-for="[v, l] in chips.lesser_known" :key="v" type="button" class="chip" :class="{ on: form.lesser_known === v }"
              @click="form.lesser_known = v">{{ l }}</button>
    </fieldset>
    <label>하고 싶은 것 (선택)
      <input v-model="form.note" type="text" :maxlength="NOTE_MAX" placeholder="예: 비 오는 날이라 실내 위주, 야경 좋아함"
             data-testid="note" />
      <small>{{ (form.note ?? "").length }}/{{ NOTE_MAX }}자 · 장소 고르기와 소개에만 참고해요</small>
    </label>
    <button class="primary" type="submit" :disabled="!canSubmit" data-testid="submit">루트 만들기</button>
  </form>
</template>
