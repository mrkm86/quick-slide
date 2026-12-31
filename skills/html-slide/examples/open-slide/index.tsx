// 架空の町の図書室を題材にした見本。数字も架空。書き方は ../../references/open-slide.md
import type { DesignSystem, Page, SlideMeta } from '@open-slide/core';

export const design: DesignSystem = {
  palette: { bg: '#ffffff', text: '#152341', accent: '#1c4fd6' },
  fonts: {
    display: '"Noto Sans JP","Hiragino Sans","Yu Gothic",sans-serif',
    body: '"Noto Sans JP","Hiragino Sans","Yu Gothic",sans-serif',
  },
  typeScale: { hero: 108, body: 28 },
  radius: 0,
};

const sub = '#556178';
const hair = '#c8ceda';
const num = '"Helvetica Neue","Arial","Noto Sans JP",sans-serif';

const page = {
  width: '100%',
  height: '100%',
  boxSizing: 'border-box',
  display: 'flex',
  flexDirection: 'column',
  padding: '84px 120px 96px',
  background: 'var(--osd-bg)',
  color: 'var(--osd-text)',
  fontFamily: 'var(--osd-font-body)',
} as const;

const head = {
  margin: 0,
  fontFamily: 'var(--osd-font-display)',
  fontWeight: 700,
  lineHeight: 1.3,
} as const;

const Cover: Page = () => (
  <div className="p-cover" style={{ ...page, justifyContent: 'center' }}>
    <h1 style={{ ...head, fontSize: 'var(--osd-size-hero)' }}>
      返却の行列を、
      <br />
      朝から無くす
    </h1>
    <div style={{ width: 240, height: 8, background: 'var(--osd-accent)', margin: '56px 0' }} />
    <p style={{ fontSize: 36, color: sub, margin: 0 }}>架空の町の図書室の例（数字も架空）</p>
  </div>
);

const HOURS = [
  { label: '9時台', count: 84 },
  { label: '10時台', count: 31 },
  { label: '11時台', count: 22 },
  { label: '12時台', count: 17 },
];

const Peak: Page = () => (
  <div className="p-peak" style={page}>
    <h2 style={{ ...head, fontSize: 58 }}>返却は、開室してすぐの 1 時間に集まっている</h2>
    <p style={{ fontSize: 'var(--osd-size-body)', color: sub, margin: '20px 0 0' }}>
      ある 1 日に、窓口で受けた返却の冊数（架空）
    </p>
    <div
      style={{
        flex: 1,
        display: 'flex',
        alignItems: 'flex-end',
        gap: 96,
        marginTop: 48,
        borderBottom: `3px solid ${hair}`,
      }}
    >
      {HOURS.map((h, i) => (
        <div key={h.label} style={{ flex: 1, textAlign: 'center' }}>
          <div
            style={{
              fontFamily: num,
              fontSize: i === 0 ? 120 : 64,
              color: i === 0 ? 'var(--osd-accent)' : sub,
              lineHeight: 1.2,
            }}
          >
            {h.count}
          </div>
          <div style={{ height: h.count * 6, background: i === 0 ? 'var(--osd-accent)' : hair }} />
        </div>
      ))}
    </div>
    <div style={{ display: 'flex', gap: 96, marginTop: 20 }}>
      {HOURS.map((h) => (
        <div key={h.label} style={{ flex: 1, textAlign: 'center', fontSize: 32 }}>
          {h.label}
        </div>
      ))}
    </div>
  </div>
);

const STEPS = [
  { when: 'いま', what: '窓口に並んで、1 冊ずつ受付', bar: hair },
  { when: '案', what: '返却箱に入れるだけ。受付は職員が後で', bar: 'var(--osd-accent)' },
];

const Plan: Page = () => (
  <div className="p-plan" style={page}>
    <h2 style={{ ...head, fontSize: 58 }}>朝は返却箱に入れるだけにすれば、並ばずに済む</h2>
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 80 }}>
      {STEPS.map((s) => (
        <div
          key={s.when}
          style={{ display: 'flex', alignItems: 'center', gap: 64, borderLeft: `16px solid ${s.bar}`, padding: '48px 56px' }}
        >
          <div style={{ ...head, fontSize: 80, width: 220 }}>{s.when}</div>
          <div style={{ fontSize: 52 }}>{s.what}</div>
        </div>
      ))}
    </div>
    <p style={{ fontSize: 'var(--osd-size-body)', color: sub, margin: 0 }}>
      箱の中の本を受付に反映する時刻は、別に決める
    </p>
  </div>
);

export const notes = [
  '返却の行列をどう無くすかを話します。題材と数字は架空です。',
  '返却は 9時台に集まっています。',
  '朝は箱に入れるだけにして、受付は後で行う案です。',
];

export const meta: SlideMeta = {
  title: '返却の行列を、朝から無くす（架空の例）',
  kind: 'html',
  createdAt: '2027-01-01T00:00:00.000Z',
};

export default [Cover, Peak, Plan] satisfies Page[];
