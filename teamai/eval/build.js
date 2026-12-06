#!/usr/bin/env node
// 과거 PR 평가 데이터셋 정제 (3-3) → 4-4 입력 포맷(dataset.jsonl) 생성
// 사용법: cd eval && npm install && node build.js
// 입력: raw/{FE,BE,QA}.csv (공유 시트 역할 탭을 CSV로 내려받은 것), exclusions.json, annotations.json
// 출력: dataset.jsonl, summary.md. gh CLI 로그인 필요.

const { execFileSync } = require('child_process');
const fs = require('fs');
const path = require('path');
const { getEncoding } = require('js-tiktoken');

const REPO = 'hoegidong-makgulli/hgm-workspace';
const ROLES = ['FE', 'BE', 'QA'];
const LARGE = 850;
const LOCKFILES = /(^|\/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|uv\.lock)$/;
const DETECTABILITY = ['diff 내', '맥락 필요', '운영 조건 필요'];
const VERDICTS = ['유효', '오탐', '미판정'];
const here = (p) => path.join(__dirname, p);
const enc = getEncoding('o200k_base');

const gh = (args, opts = {}) => execFileSync('gh', args, { encoding: 'utf8', maxBuffer: 256 << 20, ...opts });
const ghJson = (args) => JSON.parse(gh(args));

function parseCsv(text) {
  const rows = [];
  let row = [], cell = '', q = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (q) {
      if (c === '"' && text[i + 1] === '"') { cell += '"'; i++; }
      else if (c === '"') q = false;
      else cell += c;
    } else if (c === '"') q = true;
    else if (c === ',') { row.push(cell); cell = ''; }
    else if (c === '\n' || c === '\r') {
      if (c === '\r' && text[i + 1] === '\n') i++;
      row.push(cell); rows.push(row); row = []; cell = '';
    } else cell += c;
  }
  if (cell || row.length) { row.push(cell); rows.push(row); }
  const [head, ...body] = rows.filter((r) => r.some((v) => v.trim()));
  return body.map((r) => Object.fromEntries(head.map((h, i) => [h.trim(), (r[i] || '').trim()])));
}

// "path:line" → {path, line}, 그 외 "path: 설명" / "path (설명)" → {path, detail}
function parseLocation(loc) {
  if (!loc || loc === '-') return null;
  const m = loc.match(/^([\w./\-\[\]()]+?\.[a-z]+):(\d+)$/i);
  if (m) return { path: m[1], line: Number(m[2]) };
  const p = loc.match(/^([\w./\-\[\]]+?\.[a-z]+)\s*[:(]?\s*(.*?)\)?$/i);
  return p ? { path: p[1], detail: p[2] || null } : { path: null, detail: loc };
}

const prCache = new Map();
function pr(number) {
  if (!prCache.has(number)) {
    const info = ghJson(['pr', 'view', String(number), '-R', REPO, '--json',
      'number,title,url,state,baseRefName,baseRefOid,headRefName,headRefOid,additions,deletions,mergedAt,author']);
    info.commits = gh(['api', `repos/${REPO}/pulls/${number}/commits`, '--paginate', '-q', '.[].sha']).trim().split('\n');
    prCache.set(number, info);
  }
  return prCache.get(number);
}

const fullSha = (short) => ghJson(['api', `repos/${REPO}/commits/${short}`, '-q', '{sha: .sha}']).sha;

// 리뷰 지적 PR: 시트의 SHA(첫 리뷰 시점 커밋)를 head로 쓴다.
// 문제없음·머지 후 버그 PR: 머지 직전 커밋(PR 마지막 커밋)을 head로 쓴다. 시트에 머지 커밋이 적혀 있으면 바로잡는다.
function resolveHead(info, kind, sheetSha) {
  const full = sheetSha ? fullSha(sheetSha) : null;
  if (kind === '리뷰 지적') {
    if (!full || !info.commits.includes(full)) {
      throw new Error(`#${info.number}: 기준 커밋 ${sheetSha}이 PR 커밋이 아님. 시트의 기준 커밋 SHA를 첫 리뷰를 받은 시점의 PR 커밋으로 고쳐 주세요.`);
    }
    return { head: full, corrected: null };
  }
  const head = info.headRefOid;
  return { head, corrected: full && full !== head ? `시트 SHA ${sheetSha}(PR 커밋 아님) → PR 마지막 커밋 ${head.slice(0, 7)}` : null };
}

function diffInfo(info, head) {
  const cmp = ghJson(['api', `repos/${REPO}/compare/${info.baseRefOid}...${head}`, '-q', '{base: .merge_base_commit.sha}']);
  const diff = gh(['api', `repos/${REPO}/compare/${cmp.base}...${head}`, '-H', 'Accept: application/vnd.github.diff']);
  const files = diff.split(/^diff --git /m).slice(1);
  const pathOf = (f) => (f.split('\n')[0].split(' b/')[1] || '').trim();
  const nonLock = files.filter((f) => !LOCKFILES.test(pathOf(f)));
  return {
    base: cmp.base,
    files: files.length,
    paths: new Set(files.map(pathOf)),
    diffTokens: enc.encode(diff).length,
    diffTokensWithoutLockfiles: enc.encode(nonLock.join('')).length,
  };
}

const exclusions = JSON.parse(fs.readFileSync(here('exclusions.json'), 'utf8'));
const annotations = JSON.parse(fs.readFileSync(here('annotations.json'), 'utf8'));
for (const id of [...Object.keys(exclusions), ...Object.keys(annotations)]) {
  if (!/^(FE|BE|QA)-\d+$/.test(id)) throw new Error(`exclusions.json·annotations.json 키는 역할-PR번호 형식이어야 함: ${id}`);
}

const entries = new Map();
const diffPaths = new Map();
const excluded = [];

for (const role of ROLES) {
  const file = here(`raw/${role}.csv`);
  if (!fs.existsSync(file)) continue;
  for (const r of parseCsv(fs.readFileSync(file, 'utf8'))) {
    const number = Number(r['PR 번호']);
    const key = `${role}-${number}`;
    if (exclusions[key]) {
      if (!excluded.some((e) => e.id === key)) excluded.push({ id: key, reason: exclusions[key] });
      continue;
    }
    if (!entries.has(key)) {
      const info = pr(number);
      const kind = r['PR 구분'];
      const { head, corrected } = resolveHead(info, kind, r['기준 커밋 SHA']);
      const d = diffInfo(info, head);
      const changed = info.additions + info.deletions;
      entries.set(key, {
        id: key, role, pr: number, title: info.title, url: info.url, kind,
        base_branch: info.baseRefName, base_sha: d.base, head_sha: head,
        changed_lines: changed, large: changed > LARGE, files: d.files,
        tokens: { diff: d.diffTokens, diff_without_lockfiles: d.diffTokensWithoutLockfiles, tokenizer: 'o200k_base' },
        bug_after_merge: r['머지 후 버그 여부'] === 'Y',
        expected_findings: [],
        additional_findings: (annotations[key] && annotations[key].additional_findings) || [],
        notes: [],
      });
      diffPaths.set(key, d.paths);
      const e = entries.get(key);
      if (Number(r['변경 줄 수']) !== changed) e.notes.push(`변경 줄 수 시트 ${r['변경 줄 수']} → GitHub ${changed}`);
      if (corrected) e.notes.push(corrected);
    }
    const e = entries.get(key);
    if (r['비고'] && !e.notes.includes(r['비고'])) e.notes.push(r['비고']);
    if (r['사람 리뷰 지적 사항 (정답)'] && r['사람 리뷰 지적 사항 (정답)'] !== '없음') {
      const location = parseLocation(r['지적 위치']);
      if (location && location.path && !diffPaths.get(key).has(location.path)) {
        throw new Error(`${key}: 지적 위치 ${location.path}가 리뷰 대상 diff에 없음. 시트의 지적 위치나 기준 커밋을 확인해 주세요.`);
      }
      // 탐지 난이도는 시트 행 순서가 아니라 근거 링크로 연결한다 (행 순서가 바뀌어도 라벨이 어긋나지 않게)
      const ann = annotations[key] && annotations[key].detectability;
      const evidence = r['근거 링크'];
      e.expected_findings.push({
        summary: r['사람 리뷰 지적 사항 (정답)'],
        location,
        category: r['카테고리'], severity: r['심각도'], evidence,
        detectability: ann ? ann[evidence] || null : null,
      });
    }
  }
}

const dataset = [...entries.values()];
for (const e of dataset) {
  if (e.kind === '문제없음' && e.expected_findings.length) throw new Error(`${e.id}: 문제없음인데 지적이 있음`);
  if (e.kind !== '문제없음' && !e.expected_findings.length) throw new Error(`${e.id}: 지적이 없음`);
  for (const f of e.expected_findings) {
    if (!DETECTABILITY.includes(f.detectability)) {
      throw new Error(`${e.id}: annotations.json의 detectability에 근거 링크 ${f.evidence}가 없거나 값이 ${DETECTABILITY.join(' / ')}가 아님`);
    }
  }
  const known = Object.keys((annotations[e.id] && annotations[e.id].detectability) || {});
  const used = new Set(e.expected_findings.map((f) => f.evidence));
  const stale = known.filter((u) => !used.has(u));
  if (stale.length) throw new Error(`${e.id}: annotations.json에 시트에 없는 근거 링크가 있음: ${stale.join(', ')}`);
  for (const a of e.additional_findings) {
    if (!VERDICTS.includes(a.verdict)) throw new Error(`${e.id}: additional_findings의 verdict는 ${VERDICTS.join(' / ')} 중 하나여야 함`);
  }
}
fs.writeFileSync(here('dataset.jsonl'), dataset.map((e) => JSON.stringify(e)).join('\n') + '\n');

// summary.md
const count = (f) => dataset.filter(f).length;
const findings = dataset.flatMap((e) => e.expected_findings.map((f) => ({ ...f, role: e.role })));
const additional = dataset.flatMap((e) => e.additional_findings.map((a) => ({ ...a, id: e.id })));
const sum = (k) => dataset.reduce((a, e) => a + e.tokens[k], 0);
const lines = [
  '# 평가 데이터셋 요약',
  '',
  '> `node build.js`로 생성. 수정하지 말 것.',
  '',
  '## 구성',
  '',
  '| 역할 | PR | 문제있는 PR | 문제없음 PR | 지적 사항 | 보안 지적 | 850줄 초과 |',
  '|---|---|---|---|---|---|---|',
  ...[...ROLES, '합계'].map((role) => {
    const m = (e) => role === '합계' || e.role === role;
    const fm = (f) => role === '합계' || f.role === role;
    return `| ${role} | ${count(m)} | ${count((e) => m(e) && e.kind !== '문제없음')} | ${count((e) => m(e) && e.kind === '문제없음')} | ${findings.filter(fm).length} | ${findings.filter((f) => fm(f) && f.category === '보안').length} | ${count((e) => m(e) && e.large)} |`;
  }),
  '',
  '## 탐지 난이도별 정답',
  '',
  '| 난이도 | 지적 수 |',
  '|---|---|',
  ...DETECTABILITY.map((d) => `| ${d} | ${findings.filter((f) => f.detectability === d).length} |`),
  '',
  '## PR별',
  '',
  'diff 토큰은 `o200k_base`(js-tiktoken)로 센 base…head diff만의 크기다. Codex는 저장소 맥락을 함께 읽으므로 실제 입력은 이보다 크다.',
  '',
  '| ID | 구분 | 변경 줄 | 파일 | 정답 지적 | 정답 외 지적 | diff 토큰 | diff 토큰(락파일 제외) | base…head |',
  '|---|---|---|---|---|---|---|---|---|',
  ...dataset.map((e) => `| [${e.id}](${e.url}) | ${e.kind} | ${e.changed_lines}${e.large ? ' (대형)' : ''} | ${e.files} | ${e.expected_findings.length} | ${e.additional_findings.length} | ${e.tokens.diff.toLocaleString()} | ${e.tokens.diff_without_lockfiles.toLocaleString()} | \`${e.base_sha.slice(0, 7)}…${e.head_sha.slice(0, 7)}\` |`),
  `| **합계** | | | | ${findings.length} | ${additional.length} | ${sum('diff').toLocaleString()} | ${sum('diff_without_lockfiles').toLocaleString()} | |`,
  '',
  '## 정답 외 지적',
  '',
  ...(additional.length ? additional.map((a) => `- ${a.id} [${a.verdict}] ${a.summary}${a.judged_by ? ` (판정: ${a.judged_by})` : ''}`) : ['- 없음']),
  '',
  '## 제외한 PR',
  '',
  ...(excluded.length ? excluded.map((x) => `- ${x.id}: ${x.reason}`) : ['- 없음']),
  '',
  '## 정제하며 바로잡은 값',
  '',
  ...dataset.flatMap((e) => e.notes.filter((n) => n.startsWith('시트 SHA') || n.startsWith('변경 줄 수')).map((n) => `- ${e.id}: ${n}`)),
  '',
];
fs.writeFileSync(here('summary.md'), lines.join('\n'));
console.log(`PR ${dataset.length}건, 정답 지적 ${findings.length}개, 정답 외 지적 ${additional.length}개, 제외 ${excluded.length}건, diff 토큰 합계 ${sum('diff')}`);
