// 대중교통 [추정] 구간 보정(D-074·D-082, 결과.md 5-1): 사용자가 구글 지도에서 복사해 붙인 글을 규칙으로 읽는 순수 함수.
// Vue·DOM·네트워크 의존 0, AI·서버 호출 0. 붙여넣은 글(원문)은 이 함수 안에서만 읽고 어디에도 저장·출력·반환하지 않는다
// (반환값에는 "출발:" 뒤에서 읽은 줄만 있고, 오류에 글을 싣지 않는다).

/** 역(타는 곳·내리는 곳). platform은 "3번" 같은 글, 없으면 null. */
export interface TransitStop { station: string; platform: string | null }
/** 이동 한 구간. headsign(행선)은 글에 나오지 않아 읽을 때는 늘 null이고 사용자가 [고치기]로 채울 수 있다. */
export interface RideSegment {
  kind: "ride"; board: TransitStop; line: string; service: string | null; headsign: string | null;
  minutes: number; stops: number | null; alight: TransitStop | null;
}
export interface WalkSegment { kind: "walk"; minutes: number; meters: number | null }
export type TransitSegment = RideSegment | WalkSegment;
/** 못 읽은 줄: after = 그 줄을 읽은 때 완결된 구간 수(원래 자리를 찾는 데 쓴다). */
export interface UnreadLine { after: number; text: string }
export interface ParsedTransit {
  ok: boolean;
  reason?: "no_start" | "no_segments";
  totalMinutes: number | null;
  transfers: number;
  fare: number | null;
  attribution: string | null;
  segments: TransitSegment[];
  unread: UnreadLine[];
}

const EMPTY = (reason: "no_start" | "no_segments"): ParsedTransit =>
  ({ ok: false, reason, totalMinutes: null, transfers: 0, fare: null, attribution: null, segments: [], unread: [] });

const SERVICES = new Set(["쾌속", "신쾌속", "급행", "특급", "준급", "구간급행", "보통", "완행"]);
const RE_TIME = /^(?:오전|오후)\s*\d{1,2}:\d{2}$/;
const RE_SUMMARY_A = /^(?:오전|오후)\s*\d{1,2}:\d{2}\s*-\s*(?:오전|오후)\s*\d{1,2}:\d{2}\s*\(\s*(?:(\d+)\s*시간)?\s*(?:(\d+)\s*분)?\s*\)$/;
const RE_SUMMARY_B = /^[A-Za-z]{0,3}¥([\d,]+)\s+(\d+)\s*분$/;
const RE_FARE = /^요금:\s*[A-Za-z]{0,3}¥([\d,]+)$/;
const RE_PLATFORM = /^승강장\s*(\d+)$/;
const RE_WALK_VALUE = /^약\s*(\d+)\s*분(?:\s*,\s*(\d+(?:\.\d+)?)\s*(km|m))?$/i;
const RE_STOPS = /^\(\s*[^\d()]*?(\d+)\s*개\s*\)$/;
const RE_STOPS_NAME = /^\([^()]*\)$/;
const RE_ATTRIBUTION = /©|\(c\)|Jorudan|대중교통 데이터 생산자/i;

const num = (s: string) => Number(s.replace(/,/g, ""));
/** `{n}분` · `{h}시간 {m}분` · `{h}시간` → 분. 아니면 null. */
function duration(line: string): number | null {
  const m = /^(?:(\d+)\s*시간)?\s*(?:(\d+)\s*분)?$/.exec(line);
  if (!m || (m[1] === undefined && m[2] === undefined)) return null;
  return Number(m[1] ?? 0) * 60 + Number(m[2] ?? 0);
}
/** 아이콘 줄·`〒` 줄·정거장 코드 줄·알림 줄·빈 줄: 읽은 줄도 못 읽은 줄도 아니다. */
const isIgnored = (l: string) =>
  l === "" || /^[^\p{L}\p{N}]+$/u.test(l) || l.includes("〒") || /^·.*:\s*\S+$/.test(l) || l.includes(" 및 ");
const summaryOf = (l: string): { total: number | null; fare: number | null } | null => {
  const a = RE_SUMMARY_A.exec(l);
  if (a && (a[1] !== undefined || a[2] !== undefined)) return { total: Number(a[1] ?? 0) * 60 + Number(a[2] ?? 0), fare: null };
  const b = RE_SUMMARY_B.exec(l);
  return b ? { total: Number(b[2]), fare: num(b[1]) } : null;
};

/** 노선 줄 → 노선·종류. 종류 단어를 떼고 영문 조각(ASCII뿐인 말)을 버린 나머지가 노선, 남은 말이 없으면 영문 조각이 노선. */
function lineAndService(text: string): { line: string; service: string | null } {
  const words = text.split(/\s+/).filter(Boolean);
  const service = words.find((w) => SERVICES.has(w)) ?? null;
  const rest = words.filter((w) => !SERVICES.has(w));
  const korean = rest.filter((w) => !/^[\x21-\x7e]+$/.test(w));
  return { line: (korean.length ? korean : rest.length ? rest : words).join(" "), service };
}

/** 복사한 글 → 구간들. "출발:" 줄이 없으면 아무것도 읽지 않고 실패한다(개인 정보가 섞였을 수 있음). */
export function parseTransitText(text: string): ParsedTransit {
  const lines = String(text ?? "").split(/\r?\n/).map((l) => l.trim());
  const start = lines.findIndex((l) => l.startsWith("출발:"));
  if (start < 0) return EMPTY("no_start");

  // 머리 요약(총 시간·요금)은 숫자뿐이라 "출발:" 앞에서도 읽는다. 같은 모양이 여럿이면 "출발:" 줄에 가장 가까운 것.
  let nearA: number | null = null, nearB: { total: number; fare: number } | null = null, da = Infinity, db = Infinity;
  lines.forEach((l, i) => {
    const s = summaryOf(l);
    if (!s) return;
    const d = Math.abs(i - start);
    if (s.fare === null) { if (d < da) { da = d; nearA = s.total; } }
    else if (d < db) { db = d; nearB = { total: s.total!, fare: s.fare }; }
  });
  const headerTotal: number | null = nearA ?? (nearB as { total: number } | null)?.total ?? null;
  let fare: number | null = null;

  const segments: TransitSegment[] = [];
  const unread: UnreadLine[] = [];
  const attrib: string[] = [];
  let pending: TransitStop | null = null;     // 다음 타는 곳 후보(대기 역)
  let last: TransitStop | null = null;        // 승강장 줄이 붙을 가장 최근 역
  let justAlighted: TransitStop | null = null;
  let slot = false;                           // 역 줄 자리가 열려 있는가
  type Open = { board: TransitStop; line: string; service: string | null; minutes: number | null; stops: number | null | undefined; alight: TransitStop | null };
  let open: Open | null = null;
  const finish = () => {
    if (!open || open.minutes === null) { open = null; return; }
    segments.push({ kind: "ride", board: open.board, line: open.line, service: open.service, headsign: null,
      minutes: open.minutes, stops: open.stops ?? null, alight: open.alight });
    open = null;
  };
  const skipsAhead = (from: number): string => {
    for (let j = from + 1; j < lines.length; j++) if (!isIgnored(lines[j])) return lines[j];
    return "";
  };

  // 머리 구역: "출발:" 줄부터 처음 나오는 시각 줄 또는 `도보` 줄 앞까지는 읽지 않는다.
  let head = true;
  for (let i = start; i < lines.length; i++) {
    const l = lines[i];
    if (head) {
      if (i > start && (RE_TIME.test(l) || l === "도보")) head = false;
      else {
        if (i > start && RE_ATTRIBUTION.test(l)) attrib.push(l);
        continue;
      }
    }
    if (i === start) continue;
    if (summaryOf(l)) continue; // 머리 요약은 위에서 읽었다
    if (RE_ATTRIBUTION.test(l)) { attrib.push(l); continue; }
    if (isIgnored(l)) continue;
    const fareLine = RE_FARE.exec(l);
    const platform = RE_PLATFORM.exec(l);
    // 승강장 줄은 "내리는 곳 직후" 상태를 지키고, 그 밖의 읽는 줄은 상태를 푼다
    const wasAlighted = justAlighted;
    if (!platform) justAlighted = null;

    if (RE_TIME.test(l)) { slot = true; continue; }
    if (fareLine) { fare = num(fareLine[1]); continue; }
    if (platform) {
      if (last) last.platform = `${platform[1]}번`;
      else unread.push({ after: segments.length, text: l });
      continue;
    }
    if (l === "도보") {
      const v = RE_WALK_VALUE.exec(skipBlank(lines, i));
      if (v) {
        finish();
        const km = v[3]?.toLowerCase() === "km";
        segments.push({ kind: "walk", minutes: Number(v[1]), meters: v[2] === undefined ? null : Math.round(Number(v[2]) * (km ? 1000 : 1)) });
        i = nextNonBlank(lines, i);
        slot = true;
      } else unread.push({ after: segments.length, text: l });
      continue;
    }
    const mins = duration(l);
    if (mins !== null) {
      if (open && open.minutes === null) { open.minutes = mins; slot = true; } else unread.push({ after: segments.length, text: l });
      continue;
    }
    const stops = RE_STOPS.exec(l);
    if (stops) {
      if (open && open.minutes !== null && open.stops === undefined) { open.stops = Number(stops[1]); slot = true; }
      else unread.push({ after: segments.length, text: l });
      continue;
    }
    if (RE_STOPS_NAME.test(l) && open && open.minutes !== null && open.stops === undefined) { open.stops = null; slot = true; continue; }

    // 노선 줄(역 줄 자리보다 먼저): 대기 역(또는 방금 내린 역)이 있고 열린 이동이 없을 때 다음 줄이 `{n}분`이면 이동 시작
    if (!open && (pending || wasAlighted) && duration(skipsAhead(i)) !== null) {
      const board = wasAlighted ? { ...wasAlighted } : pending!;
      const { line, service } = lineAndService(l);
      open = { board, line, service, minutes: null, stops: undefined, alight: null };
      pending = null;
      continue;
    }
    if (slot) {
      slot = false;
      if (open && open.minutes !== null) {
        open.alight = { station: l, platform: null };
        last = open.alight;
        const ride = open as Open;
        finish();
        justAlighted = ride.alight;
      } else {
        pending = { station: l, platform: null };
        last = pending;
      }
      continue;
    }
    unread.push({ after: segments.length, text: l });
  }
  finish();
  if (!segments.length) return EMPTY("no_segments");

  const rides = segments.filter((s) => s.kind === "ride").length;
  const sum = segments.reduce((a, s) => a + s.minutes, 0);
  const fromB = (nearB as { fare: number } | null)?.fare ?? null;
  return {
    ok: true, totalMinutes: headerTotal ?? sum, transfers: Math.max(0, rides - 1), fare: fare ?? fromB,
    attribution: attrib.length ? attrib.join(" · ") : null, segments, unread,
  };
}

function nextNonBlank(lines: string[], i: number): number {
  let j = i + 1;
  while (j < lines.length && lines[j] === "") j++;
  return j;
}
function skipBlank(lines: string[], i: number): string {
  return lines[nextNonBlank(lines, i)] ?? "";
}

// ───── 구글 지도 길찾기 링크(사용자가 누르는 새 탭 링크, 키·과금 없음) ─────

import type { Leg, Place, StartPoint } from "./contract";

export interface DirPoint { name: string; lat: number; lng: number; placeId?: string | null }

/**
 * Maps URLs 길찾기: origin·destination·origin_place_id·destination_place_id·travelmode는 공식 문서(developers.google.com/maps/documentation/urls)에 있고,
 * `hl`(화면 언어)은 문서에 없는 값이라 효과를 보장하지 않는다(안 먹어도 링크는 열린다). 해석 규칙은 한국어 화면 형식(hl=ko)을 기준으로 맞췄다.
 * origin_place_id·destination_place_id는 origin·destination이 함께 있어야 하므로 이름이 비면 좌표를 넣는다(빈 값 금지).
 */
export function transitDirectionsUrl(from: DirPoint, to: DirPoint): string {
  const q = new URLSearchParams({ api: "1" });
  for (const [key, p] of [["origin", from], ["destination", to]] as const) {
    q.set(key, p.name.trim() || `${p.lat},${p.lng}`);
    if (p.placeId) q.set(`${key}_place_id`, p.placeId);
  }
  q.set("travelmode", "transit");
  q.set("hl", "ko");
  return `https://www.google.com/maps/dir/?${q}`;
}

/** 구간 → 링크. 장소는 일본어 이름(없으면 한글 이름), 출발 지점은 좌표. 끝점을 못 찾으면 빈 글. */
export function transitFixUrl(leg: Pick<Leg, "from" | "to">, places: Place[], start: StartPoint | null): string {
  const point = (id: string): DirPoint | null => {
    if (id === "start") return start ? { name: "", lat: start.lat, lng: start.lng } : null;
    const p = places.find((x) => x.id === id);
    return p ? { name: p.name_local.trim() || p.name_ko, lat: p.lat, lng: p.lng, placeId: p.google_place_id } : null;
  };
  const a = point(leg.from), b = point(leg.to);
  return a && b ? transitDirectionsUrl(a, b) : "";
}

// ───── 미리보기·확정 값 ─────

/** 거리 표기(`legText`와 같음): 1000m 이상은 km 한 자리. */
export const formatDistance = (m: number): string => (m >= 1000 ? `${(m / 1000).toFixed(1)}km` : `${m}m`);

export type RowPart = "board" | "ride" | "alight" | "walk";
export interface DetailRow { part: RowPart; label: "타는 곳" | "이동" | "내리는 곳" | "도보"; value: string }
const stopText = (s: TransitStop) => (s.platform ? `${s.station} · ${s.platform} 승강장` : s.station);

/** 구간 하나 → 미리보기·[자세히] 줄(이동은 타는 곳·이동·내리는 곳 세 줄). 못 읽은 항목은 그 부분만 뺀다.
 * blankAlight: 내리는 곳을 못 읽은 이동도 빈 "내리는 곳" 줄을 내 [고치기]로 채울 수 있게 한다(미리보기용). */
export function segmentRows(seg: TransitSegment, blankAlight = false): DetailRow[] {
  if (seg.kind === "walk") return [{ part: "walk", label: "도보", value: `도보 ${seg.minutes}분${seg.meters != null ? ` · ${formatDistance(seg.meters)}` : ""}` }];
  const name = [seg.line, seg.service].filter(Boolean).join(" ");
  const move = [name, seg.headsign ? `${seg.headsign} 방면` : "", `${seg.minutes}분`, seg.stops != null ? `정거장 ${seg.stops}개` : ""].filter(Boolean).join(" · ");
  return [
    { part: "board", label: "타는 곳", value: stopText(seg.board) },
    { part: "ride", label: "이동", value: move },
    ...(seg.alight || blankAlight ? [{ part: "alight" as const, label: "내리는 곳" as const, value: seg.alight ? stopText(seg.alight) : "" }] : []),
  ];
}

/** 미리보기 한 줄 묶음: 읽은 구간 또는 못 읽은 줄(원문 순서 그대로, id는 화면 키). */
export type PreviewItem = { id: number; kind: "seg"; seg: TransitSegment } | { id: number; kind: "unread"; text: string };

/** 읽은 결과 → 원래 순서의 미리보기 묶음. after = 그 줄을 읽을 때 끝난 구간 수라 그 구간 뒤에 끼운다. */
export function previewItemsOf(p: Pick<ParsedTransit, "segments" | "unread">): PreviewItem[] {
  const out: PreviewItem[] = [];
  let id = 0;
  const unreadAt = (k: number) => p.unread.filter((u) => u.after === k).forEach((u) => out.push({ id: id++, kind: "unread", text: u.text }));
  unreadAt(0);
  p.segments.forEach((seg, i) => { out.push({ id: id++, kind: "seg", seg }); unreadAt(i + 1); });
  return out;
}

export const previewHeader = (minutes: number, transfers: number, walkOnly: boolean): string =>
  `총 ${minutes}분 · ${walkOnly ? "도보" : transfers > 0 ? `환승 ${transfers}회` : "환승 없음"}`;

/** 확정할 수 있나: 시간이 있는 이동이나 도보가 하나 이상. */
export const canConfirm = (items: PreviewItem[]): boolean => items.some((i) => i.kind === "seg" && i.seg.minutes > 0);

/** 확정한 구간 값(화면 메모리 전용). 분·환승 수만 구간 줄에 보이고 나머지는 [자세히]에 보인다. */
export interface Correction {
  kind: "transit" | "walk";
  minutes: number;
  transfers: number;
  route: string | null;      // "{타는 역} → {내리는 역}" (도보만이면 null)
  rows: DetailRow[];
  fareText: string | null;   // "요금 ¥1,240"
  attribution: string | null;
  meters: number | null;     // 도보만일 때 거리 합(없으면 null)
}

export function buildCorrection(items: PreviewItem[], meta: { totalMinutes: number | null; fare: number | null; attribution: string | null }): Correction | null {
  const segs = items.flatMap((i) => (i.kind === "seg" ? [i.seg] : []));
  if (!segs.some((s) => s.minutes > 0)) return null;
  const rides = segs.filter((s): s is RideSegment => s.kind === "ride");
  const known = segs.flatMap((s) => (s.kind === "walk" && s.meters != null ? [s.meters] : []));
  const first = rides[0], last = rides[rides.length - 1];
  return {
    kind: rides.length ? "transit" : "walk",
    minutes: meta.totalMinutes ?? segs.reduce((a, s) => a + s.minutes, 0),
    transfers: Math.max(0, rides.length - 1),
    route: first ? `${first.board.station}${last.alight ? ` → ${last.alight.station}` : ""}` : null,
    rows: segs.flatMap((s) => segmentRows(s)),
    fareText: meta.fare != null ? `요금 ¥${meta.fare.toLocaleString("en-US")}` : null,
    attribution: meta.attribution,
    meters: rides.length || !known.length || known.length < segs.length ? null : known.reduce((a, b) => a + b, 0),
  };
}

/** 확정한 구간 줄 첫 줄: "대중교통 {M}분 · 환승 {k}회" / "환승 없음" / "도보 {m}분 · {거리}". */
export function correctionTitle(c: Correction): string {
  if (c.kind === "walk") return `도보 ${c.minutes}분${c.meters != null ? ` · ${formatDistance(c.meters)}` : ""}`;
  return `대중교통 ${c.minutes}분 · ${c.transfers > 0 ? `환승 ${c.transfers}회` : "환승 없음"}`;
}

// ───── 고치기 입력 검사·못 읽은 줄 다시 읽기 ─────

/** 정수 칸 검사(min~max). 틀리면 null. */
export function parseCount(text: string, min: number, max: number): number | null {
  const t = text.trim();
  if (!/^\d+$/.test(t)) return null;
  const n = Number(t);
  return n >= min && n <= max ? n : null;
}

/** 못 읽은 줄 [다시 읽기]: 줄 하나만으로 뜻이 정해지는 도보 줄(`도보 4분 · 250m`, `약 5분, 0.4 km`)만 읽힌다. 아니면 null. */
export function rereadLine(text: string): WalkSegment | null {
  const t = text.trim();
  const m = /^(?:도보\s*)?약?\s*(\d+)\s*분(?:\s*[,·]\s*(\d+(?:\.\d+)?)\s*(km|m))?$/i.exec(t);
  if (!m || !/^(도보|약)/.test(t)) return null;
  return { kind: "walk", minutes: Number(m[1]), meters: m[2] === undefined ? null : Math.round(Number(m[2]) * (m[3].toLowerCase() === "km" ? 1000 : 1)) };
}

/** [고치기] 입력 칸 이름 → 값(글). 칸 이름은 줄 수정 칸 이름(결과.md 5-1-12)과 같다. */
export type EditValues = Partial<Record<"station" | "platform" | "line" | "service" | "headsign" | "minutes" | "stops" | "meters", string>>;
export const EDIT_ERR = {
  minutes: "시간은 1~999 사이 숫자로 적어 주세요.",
  stops: "정거장 수는 1~99 사이 숫자로 적어 주세요.",
  meters: "거리는 숫자로 적어 주세요.",
} as const;
export type EditResult = { ok: true; seg: TransitSegment } | { ok: false; errors: Partial<Record<keyof typeof EDIT_ERR, string>> };

/** 줄 하나 고치기: 검사에 통과하면 고친 구간을, 아니면 칸별 오류 글을 돌려준다(원래 구간은 건드리지 않는다). 승강장은 숫자만 받아 "{n}번"으로, 빈 칸이면 없앤다. */
export function editSegment(seg: TransitSegment, part: RowPart, v: EditValues): EditResult {
  const errors: Partial<Record<keyof typeof EDIT_ERR, string>> = {};
  const blankNull = (t: string | undefined) => (t?.trim() ? t.trim() : null);
  const plat = (t: string | undefined) => { const d = /\d+/.exec(t ?? ""); return d ? `${Number(d[0])}번` : null; };
  const minutes = (): number => { const n = parseCount(v.minutes ?? "", 1, 999); if (n === null) errors.minutes = EDIT_ERR.minutes; return n ?? 0; };
  if (seg.kind === "walk") {
    const m = minutes();
    let meters: number | null = null;
    if (v.meters?.trim()) { meters = parseCount(v.meters, 0, 999999); if (meters === null) errors.meters = EDIT_ERR.meters; }
    return Object.keys(errors).length ? { ok: false, errors } : { ok: true, seg: { kind: "walk", minutes: m, meters } };
  }
  if (part === "board") return { ok: true, seg: { ...seg, board: { station: v.station?.trim() || seg.board.station, platform: plat(v.platform) } } };
  if (part === "alight") {
    const station = v.station?.trim() || seg.alight?.station || "";
    return { ok: true, seg: { ...seg, alight: station ? { station, platform: plat(v.platform) } : null } };
  }
  const m = minutes();
  let stops: number | null = null;
  if (v.stops?.trim()) { stops = parseCount(v.stops, 1, 99); if (stops === null) errors.stops = EDIT_ERR.stops; }
  if (Object.keys(errors).length) return { ok: false, errors };
  return { ok: true, seg: { ...seg, line: v.line?.trim() || seg.line, service: blankNull(v.service), headsign: blankNull(v.headsign), minutes: m, stops } };
}
