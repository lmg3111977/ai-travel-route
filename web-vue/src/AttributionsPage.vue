<script setup lang="ts">
/** /attributions 출처 화면(S5, A-13·D-032·D-039). 모양은 시안 v2 1번(맨 위 돌아가기, 자료마다 같은 형식). */
defineProps<{ inDialog?: boolean }>(); // 바닥 링크 팝업 안이면 돌아가기 링크를 뺀다
const CDLA = "https://cdla.dev/permissive-2-0/";
const OVERTURE_CDLA_SOURCES = ["Meta", "Microsoft", "PinMeTo", "Krick", "RenderSEO", "DAC", "BrightQuery", "Birdeye",
  "Uberall", "OpenTravel Alliance"];
const GALLERY_MAP = "https://www.google.com/maps/d/viewer?mid=1EiQnB5tzN-QwCPq-X4FaB_MEifMj00c";
</script>

<template>
  <section class="attributions" data-testid="attributions">
    <a v-if="!inDialog" href="/" class="back" data-testid="home">← 루트로 돌아가기</a>
    <h2>출처와 라이선스</h2>
    <p>이 서비스의 장소·소개·지도는 아래 자료로 만들었습니다.</p>

    <h3>위키보이지 (Wikivoyage)</h3>
    <p>
      장소 목록과 소개 글의 근거는 <a href="https://en.wikivoyage.org/wiki/Osaka" target="_blank" rel="noopener">영어 위키보이지
      오사카 문서와 구별 문서<span class="sr">(새 창)</span></a>입니다. 글은
      <a href="https://creativecommons.org/licenses/by-sa/4.0/deed.ko" target="_blank" rel="noopener">CC BY-SA 4.0<span class="sr">(새 창)</span></a>이며,
      <strong>변경함</strong>: 이 서비스는 원문을 발췌·요약해 한국어 한 줄 소개를 만들었습니다. 그 한국어 소개도 같은 CC BY-SA 4.0입니다.
      글쓴이(기여자)는 각 장소 카드의 "위키보이지" 링크에서 원문 문서의 "역사(View history)" 탭으로 볼 수 있습니다.
    </p>

    <h3>Overture Maps Foundation — Places (릴리스 2026-11-18.0)</h3>
    <p>카페·식당 후보 일부는 <a href="https://overturemaps.org/" target="_blank" rel="noopener">Overture Maps<span class="sr">(새 창)</span></a> 장소 데이터입니다.
      장소마다 원래 출처가 다르며 출처별 고지는 다음과 같습니다.</p>
    <ul>
      <li v-for="s in OVERTURE_CDLA_SOURCES" :key="s">Data from {{ s }}. Available under
        <a :href="CDLA" target="_blank" rel="noopener">CDLA Permissive 2.0<span class="sr">(새 창)</span></a>.</li>
      <li>Data from <a href="https://foursquare.com/" target="_blank" rel="noopener">Foursquare<span class="sr">(새 창)</span></a>. Available under
        <a href="https://www.apache.org/licenses/LICENSE-2.0" target="_blank" rel="noopener">Apache 2.0<span class="sr">(새 창)</span></a>.
        Foursquare data was transformed to the Overture schema.</li>
      <li>Data from AllThePlaces. Available under
        <a href="https://creativecommons.org/publicdomain/zero/1.0/deed.en" target="_blank" rel="noopener">CC0 1.0<span class="sr">(새 창)</span></a>.</li>
    </ul>
    <div class="notice-txt" data-testid="foursquare-notice">
      <p><strong>Foursquare NOTICE</strong></p>
      <p>© 2026 Foursquare Labs, Inc. All rights reserved.</p>
      <p>The Foursquare OS Places dataset (the "Data") is licensed under the Apache License, Version 2.0 (the "License").</p>
      <p>전문: <a href="https://opensource.foursquare.com/places-notice-txt/" target="_blank" rel="noopener">NOTICE.txt<span class="sr">(새 창)</span></a></p>
    </div>

    <h3>일관갤 지도</h3>
    <p>"일관갤 추천" 배지가 붙은 장소는 디시인사이드 일본여행(관동 이외) 갤러리 이용자들이 만든
      <a :href="GALLERY_MAP" target="_blank" rel="noopener">구글 내 지도(My Maps)<span class="sr">(새 창)</span></a>에서 왔습니다.
      위치는 구글 장소 정보로 확인했고, 원본 지도의 핀 좌표는 30일 안에 지웁니다.</p>

    <h3>Google 지도</h3>
    <p>지도, 도보 경로, 신고된 장소의 영업 여부 확인, "구글 지도에서 열기"는 Google Maps Platform을 씁니다. 지도 데이터 © Google.
      <a href="https://maps.google.com/help/terms_maps/" target="_blank" rel="noopener">Google 지도 이용약관<span class="sr">(새 창)</span></a> ·
      <a href="https://policies.google.com/privacy" target="_blank" rel="noopener">Google 개인정보처리방침<span class="sr">(새 창)</span></a>.
      대중교통 시간은 구글 대중교통 경로가 아니라 주로 아래 역 데이터로 어림한 "추정"입니다(가까운 역이 없으면 직선거리로 어림).</p>

    <h3>OpenStreetMap — Overture Maps base 테마 (릴리스 2026-11-18.0)</h3>
    <p>대중교통 시간 추정에 쓰는 역 위치·노선은 <a href="https://overturemaps.org/" target="_blank" rel="noopener">Overture Maps<span class="sr">(새 창)</span></a>
      base 테마의 역 데이터이며, 이 데이터는 OpenStreetMap에서 만들어졌습니다.
      © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap contributors<span class="sr">(새 창)</span></a>,
      <a href="https://opendatacommons.org/licenses/odbl/1-0/" target="_blank" rel="noopener">ODbL 1.0<span class="sr">(새 창)</span></a>.</p>

    <h3>Cloudflare Turnstile</h3>
    <p>봇 차단은 Cloudflare Turnstile을 씁니다.</p>
  </section>
</template>
