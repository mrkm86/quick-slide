import { type Page, type SlideMeta, Step, Steps } from '@open-slide/core';

export const meta: SlideMeta = { title: '東西の店の伝票', kind: 'html' };

export const notes = [
  '今日は、東と西の店の伝票の件数を足します。',
  '東の店、西の店の順に表へ移し、最後に合計を出します。',
  '合計は 200 件です。',
];

const base = {
  position: 'relative',
  width: '100%',
  height: '100%',
  overflow: 'hidden',
  background: '#f7f6f2',
  color: '#1c2430',
  fontFamily: 'system-ui, sans-serif',
} as const;

const css = `
.stage > [data-osd-step] { position: absolute; width: 0; height: 0; overflow: hidden; }
.stage h1 { position: absolute; left: 140px; top: 100px; margin: 0; font-size: 72px; }
.stage .label { position: absolute; font-size: 44px; line-height: 120px; }
.stage .rule { position: absolute; left: 960px; width: 820px; height: 3px; background: #1c2430; }
.stage .chip {
  position: absolute; left: 460px; width: 300px; height: 120px; border-radius: 16px;
  background-color: #dbe7ff; font-size: 52px; line-height: 120px; text-align: center;
  transition: transform 700ms ease, background-color 400ms ease;
}
.stage .east { top: 340px; }
.stage .west { top: 560px; }
.stage .total {
  position: absolute; left: 1340px; top: 800px; width: 300px; font-size: 72px; font-weight: 700;
  line-height: 120px; text-align: center; opacity: 0; transform: translateY(40px);
  transition: opacity 500ms ease, transform 500ms ease;
}

/* steps-css:begin */
.stage:has([data-osd-step="revealed"] > .q1) .east {
  transform: translate(880px, 0px);
}
.stage:has([data-osd-step="revealed"] > .q2) .west {
  transform: translate(880px, 0px);
  transition-delay: 150ms;
}
.stage:has([data-osd-step="revealed"] > .q3) .east {
  background-color: #ffe3a3;
}
.stage:has([data-osd-step="revealed"] > .q3) .west {
  background-color: #ffe3a3;
}
.stage:has([data-osd-step="revealed"] > .q3) .total {
  opacity: 1;
  transform: translateY(0px);
}
/* steps-css:end */

@media (prefers-reduced-motion: reduce) {
  .stage * { transition: none !important; }
}
`;

const Cover: Page = () => (
  <div style={{ ...base, display: 'grid', placeItems: 'center' }}>
    <h1 style={{ fontSize: 96, margin: 0 }}>東西の店の伝票</h1>
  </div>
);

const Slips: Page = () => (
  <div className="stage" style={base}>
    <style>{css}</style>
    <Steps>
      <Step>
        <i className="q1" />
      </Step>
      <Step>
        <i className="q2" />
      </Step>
      <Step>
        <i className="q3" />
      </Step>
    </Steps>
    <h1>伝票は、東西あわせて何件か</h1>
    <div className="label" style={{ left: 140, top: 340 }}>東の店</div>
    <div className="label" style={{ left: 140, top: 560 }}>西の店</div>
    <div className="label" style={{ left: 1000, top: 340 }}>東の店</div>
    <div className="label" style={{ left: 1000, top: 560 }}>西の店</div>
    <div className="rule" style={{ top: 750 }} />
    <div className="label" style={{ left: 1000, top: 800 }}>合計</div>
    <div className="chip east">128 件</div>
    <div className="chip west">72 件</div>
    <div className="total">200 件</div>
  </div>
);

const End: Page = () => (
  <div style={{ ...base, display: 'grid', placeItems: 'center' }}>
    <h1 style={{ fontSize: 96, margin: 0 }}>おわり</h1>
  </div>
);

export default [Cover, Slips, End] satisfies Page[];
