/* Draws the QA/QC decision flow in the "QC rules" section of each instrument
 * page under api/instruments/, and the overview of the four levels in
 * guide/data-levels.md.
 *
 * Each <figure class="qc-flow"> holds its steps as JSON in a hidden
 * <pre class="qc-flow-data"> child, so the page stays the one place the content
 * lives and this file only knows how to draw. (Not a <script> element: the
 * theme's instant navigation rebuilds scripts without their type and would run
 * the JSON.) A step is one of
 *
 *   {"stage": "Level 2 · Flag"}                      a level divider
 *   {"io":   ["Raw files", "what they are"]}         data in / out
 *   {"box":  ["Tidy", "what happens"]}               a processing step
 *   {"rule": ["Instrument status", "the test"],      a check: Yes goes down,
 *    "sev": "error" | "advisory", "flag": "Status Error"}   No goes right
 *
 * The SVG is rebuilt whenever the figure changes width, so the text is laid
 * out for the space there is instead of being scaled down.
 */
(function () {
  const esc = s => String(s).replace(/[&<>"']/g, c => (
    {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));

  // Width of a string without measuring the DOM: good to a few percent for a
  // proportional sans, which is all line breaking needs.
  const charWidth = ch => /[⺀-￿]/.test(ch) ? 1 : /[A-Z0-9_%@#&]/.test(ch) ? 0.64 :
    /[ilI.,:;'|!()\[\] ]/.test(ch) ? 0.31 : /[mwMW]/.test(ch) ? 0.84 : 0.54;
  const textWidth = (s, fs) => { let w = 0; for (const ch of s) w += charWidth(ch) * fs; return w; };

  function wrap(text, max, fs) {
    const lines = [];
    let cur = '';
    for (const word of String(text || '').split(/\s+/).filter(Boolean)) {
      const next = cur ? cur + ' ' + word : word;
      if (!cur || textWidth(next, fs) <= max) cur = next;
      else { lines.push(cur); cur = word; }
    }
    if (cur) lines.push(cur);
    return lines;
  }

  const textLines = (lines, x, y, cls, fs, anchor) => lines.map((l, i) =>
    `<text x="${x}" y="${y + i * (fs + 5)}" class="${cls}" font-size="${fs}"` +
    `${anchor ? ` text-anchor="${anchor}"` : ''}>${esc(l)}</text>`).join('');

  function downArrow(x, y1, y2, label) {
    if (y2 - y1 < 6) return '';
    return `<path class="qcf-arrow" d="M${x} ${y1}V${y2 - 7}"/>` +
      `<polygon class="qcf-head" points="${x - 4.5},${y2 - 8} ${x + 4.5},${y2 - 8} ${x},${y2}"/>` +
      (label ? `<text x="${x + 7}" y="${(y1 + y2) / 2 + 4}" class="qcf-edge">${label}</text>` : '');
  }

  const OUTCOME = {
    error: {note: 'row blanked at Level 3', box: 'qcf-err', arrow: 'qcf-arrow-err', head: 'qcf-head-err', text: 'qcf-text-err'},
    advisory: {note: 'flagged only, value kept', box: 'qcf-adv', arrow: 'qcf-arrow-adv', head: 'qcf-head-adv', text: 'qcf-text-adv'},
  };

  function draw(figure) {
    const steps = figure._qcSteps;
    const svg = figure.querySelector('svg');
    const W = Math.max(300, Math.floor(figure.clientWidth));
    if (W === figure._qcWidth) return;
    figure._qcWidth = W;

    const wide = W >= 600;
    const mainW = wide ? Math.min(Math.round(W * 0.6), 460) : Math.round(W * 0.57);
    const gap = wide ? 44 : 24, sideX = mainW + gap, sideW = W - sideX - 1;
    const fs1 = wide ? 13.5 : 12.5, fs2 = wide ? 12.5 : 11.5, pad = 10, cx = Math.round(mainW / 2);
    let y = 4, out = '', prev = null, prevLabel = '';

    for (const step of steps) {
      if (step.stage) {
        y += prev === null ? 0 : 6;
        let label = step.stage;
        if (textWidth(label, 12.5) + 10 > cx - 14) label = label.split(' · ')[0];
        const labelW = textWidth(label, 12.5) + 10;
        out += `<text x="0" y="${y + 13}" class="qcf-stage" font-size="12.5">${esc(label)}</text>` +
          `<path class="qcf-rule-line" d="M${labelW} ${y + 9}H${cx - 12}M${cx + 12} ${y + 9}H${W}"/>`;
        y += 28;
        continue;
      }
      if (step.io || step.box) {
        const io = Boolean(step.io), [title, desc] = step.io || step.box;
        const innerW = mainW - 2 * pad - (io ? 16 : 0), x0 = io ? 8 : 0;
        const a = wrap(title, innerW, fs1), b = wrap(desc, innerW, fs2);
        const h = pad * 2 + a.length * (fs1 + 5) + b.length * (fs2 + 5) + 2;
        if (prev !== null) out += downArrow(cx, prev, y, prevLabel);
        out += io
          ? `<path class="qcf-io" d="M${x0 + 8} ${y}H${mainW}L${mainW - 8} ${y + h}H0Z"/>`
          : `<rect class="qcf-box" x="0" y="${y}" width="${mainW}" height="${h}" rx="6"/>`;
        out += textLines(a, pad + x0, y + pad + fs1, 'qcf-t1', fs1) +
          textLines(b, pad + x0, y + pad + fs1 + a.length * (fs1 + 5) + 3, 'qcf-t2', fs2);
        prev = y + h; prevLabel = ''; y += h + (wide ? 26 : 22);
        continue;
      }
      if (step.rule) {
        const [title, desc] = step.rule, look = OUTCOME[step.sev] || OUTCOME.error;
        const a = wrap(title, mainW - 48, fs1), b = wrap(desc, mainW - 48, fs2);
        const h = pad * 2 + a.length * (fs1 + 5) + b.length * (fs2 + 5) + 4;
        const ta = wrap(step.flag, sideW - 2 * pad, fs2), tb = wrap(look.note, sideW - 2 * pad, fs2);
        const th = pad * 2 + (ta.length + tb.length) * (fs2 + 5) + 4;
        const rowH = Math.max(h, th), ry = y + (rowH - h) / 2, ty = y + (rowH - th) / 2;
        if (prev !== null) out += downArrow(cx, prev, ry, prevLabel);
        out += `<polygon class="qcf-check" points="14,${ry} ${mainW - 14},${ry} ${mainW},${ry + h / 2} ` +
          `${mainW - 14},${ry + h} 14,${ry + h} 0,${ry + h / 2}"/>`;
        out += textLines(a, cx, ry + pad + fs1 + 1, 'qcf-t1', fs1, 'middle') +
          textLines(b, cx, ry + pad + fs1 + a.length * (fs1 + 5) + 3, 'qcf-t2', fs2, 'middle');
        const my = ry + h / 2, tc = ty + th / 2;
        out += `<path class="qcf-arrow ${look.arrow}" d="M${mainW} ${my}H${mainW + gap / 2}V${tc}H${sideX - 7}"/>` +
          `<polygon class="${look.head}" points="${sideX - 8},${tc - 4.5} ${sideX - 8},${tc + 4.5} ${sideX},${tc}"/>` +
          `<text x="${mainW + 4}" y="${my - 5}" class="qcf-edge">No</text>` +
          `<rect class="${look.box}" x="${sideX}" y="${ty}" width="${sideW}" height="${th}" rx="6"/>` +
          textLines(ta, sideX + pad, ty + pad + fs2, 'qcf-t1', fs2) +
          textLines(tb, sideX + pad, ty + pad + fs2 + ta.length * (fs2 + 5) + 4, look.text, fs2);
        prev = ry + h; prevLabel = 'Yes'; y += rowH + (wide ? 28 : 24);
      }
    }
    const H = Math.ceil(y - (wide ? 26 : 22) + 4);
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    svg.setAttribute('height', H);
    svg.innerHTML = out;
  }

  const observer = new ResizeObserver(entries => entries.forEach(e => draw(e.target)));

  function setup() {
    for (const figure of document.querySelectorAll('figure.qc-flow')) {
      if (figure._qcSteps) continue;
      const data = figure.querySelector('pre.qc-flow-data');
      if (!data) continue;
      try { figure._qcSteps = JSON.parse(data.textContent); } catch (err) { console.error('qc-flow: bad JSON', err); continue; }
      const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      svg.setAttribute('role', 'img');
      svg.setAttribute('aria-label', figure.dataset.label || 'QA/QC flow: ' + figure._qcSteps
        .filter(s => s.rule).map(s => `${s.rule[0]}: ${s.rule[1]} (otherwise ${s.flag})`).join('; '));
      figure.prepend(svg);
      observer.observe(figure);
      draw(figure);
    }
  }

  // Material's instant navigation swaps the page without a load event.
  if (window.document$) window.document$.subscribe(setup);
  else if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', setup);
  else setup();
})();
