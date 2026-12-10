/**
 * Minimal extract from the reference site bundle: pe presets + me() and helpers.
 * Outputs JSON: { channels: string[], data_uv: number[][] } for argv[2] preset id.
 */
function d(e) {
  let t = e >>> 0;
  return function () {
    t = (t + 1831565813) | 0;
    let e = Math.imul(t ^ (t >>> 15), 1 | t);
    return (
      (e = (e + Math.imul(e ^ (e >>> 7), 61 | e)) ^ e),
      ((e ^ (e >>> 14)) >>> 0) / 4294967296
    );
  };
}

function f(e) {
  let t = 0;
  for (; t === 0; ) t = e();
  let n = e();
  return Math.sqrt(-2 * Math.log(t)) * Math.cos(2 * Math.PI * n);
}

function m(e) {
  let t = 0;
  for (let n = 0; n < e.length; n++) t += e[n];
  return t / e.length;
}

function h(e, t = m(e)) {
  let n = 0;
  for (let r = 0; r < e.length; r++) n += (e[r] - t) ** 2;
  return Math.sqrt(n / e.length);
}

function p(e, t, n = 1) {
  let r = 0,
    i = 0,
    a = 0,
    o = 0,
    s = 0,
    c = 0,
    l = 0,
    u = new Float64Array(e);
  for (let n = 0; n < e; n++) {
    let e = f(t);
    ((r = 0.99886 * r + e * 0.0555179),
      (i = 0.99332 * i + e * 0.0750759),
      (a = 0.969 * a + e * 0.153852),
      (o = 0.8665 * o + e * 0.3104856),
      (s = 0.55 * s + e * 0.5329522),
      (c = -0.7616 * c - e * 0.016898),
      (u[n] = r + i + a + o + s + c + l + e * 0.5362),
      (l = e * 0.115926));
  }
  let d = h(u),
    p = m(u);
  for (let t = 0; t < e; t++) u[t] = ((u[t] - p) / d) * n;
  return u;
}

const A = 2 * Math.PI;
const fe = (e, t, n) => Math.exp(-0.5 * ((e - t) / n) ** 2);

const pe = [
  {
    id: `rest`,
    fs: 256,
    duration: 30,
    labels: [`Fp1`, `Fp2`, `C3`, `C4`, `O1`, `O2`],
    events: [{ start: 15, end: 30, label: `Eyes closed` }],
  },
  {
    id: `noisy`,
    fs: 250,
    duration: 20,
    labels: [`F3`, `F4`, `P3`, `P4`],
    events: [],
  },
  {
    id: `mi`,
    fs: 160,
    duration: 24,
    labels: [`C3`, `Cz`, `C4`, `CP3`, `CP4`],
    events: [],
  },
  {
    id: `sleep`,
    fs: 128,
    duration: 30,
    labels: [`Cz`],
    events: [],
  },
];

function me(e) {
  let t = pe.find((t) => t.id === e),
    { fs: n, duration: r, labels: i } = t,
    a = Math.round(n * r),
    o = d(e.split(``).reduce((e, t) => e * 31 + t.charCodeAt(0), 7)),
    s = () => o() * A,
    c = [];
  if (e === `rest`) {
    let e = [];
    for (let t = 1.1; t < 14.4; t += 2 + o() * 2.4) e.push(t);
    let t = { Fp1: [0.22, 1], Fp2: [0.22, 0.93], C3: [0.45, 0.25], C4: [0.45, 0.22], O1: [1, 0.05], O2: [0.92, 0.05] },
      r = s();
    for (let l of i) {
      let [i, u] = t[l],
        d = (o() - 0.5) * 400,
        f = (o() - 0.5) * 6,
        m = 10 + o() * 15,
        h = s(),
        g = 8 + o() * 10,
        _ = s(),
        v = s(),
        y = s(),
        b = p(a, o, 6),
        x = new Float64Array(a);
      for (let t = 0; t < a; t++) {
        let a = t / n,
          o = 0.25 + 0.75 / (1 + Math.exp(-(a - 15) * 6)),
          s = 0.65 + 0.35 * Math.sin(A * 0.17 * a + r),
          c = 0;
        for (let t of e) Math.abs(a - t) < 0.6 && (c += 165 * fe(a, t, 0.085) - 25 * fe(a, t + 0.22, 0.12));
        x[t] =
          d +
          f * a +
          m * Math.sin(A * 0.07 * a + h) +
          b[t] +
          24 * i * o * s * Math.sin(A * 10.2 * a + v) +
          2.5 * Math.sin(A * 19 * a + y) +
          u * c +
          g * Math.sin(A * 50 * a + _);
      }
      c.push({ label: l, data: x });
    }
  }
  if (e === `noisy`)
    for (let e of i) {
      let t = e.startsWith(`F`),
        r = (o() - 0.5) * 300,
        i = 40 + o() * 30,
        l = s(),
        u = 35 + o() * 25,
        d = s(),
        m = s(),
        h = s(),
        g = p(a, o, 8),
        _ = new Float64Array(a);
      for (let s = 0; s < a; s++) {
        let a = s / n,
          c = r + i * Math.sin(A * 0.05 * a + l) + 12 * Math.sin(A * 0.23 * a + l * 2) + g[s];
        ((c += (t ? 10 : 5) * Math.sin(A * 6 * a + h) + (t ? 5 : 13) * Math.sin(A * 9.5 * a + m)),
          (c += u * Math.sin(A * 60 * a + d) + 0.25 * u * Math.sin(A * 120 * a + d)),
          t && (a > 4 && a < 5.5 || a > 12 && a < 13) && (c += 45 * f(o)),
          e === `P4` && a >= 9 && (c += 260 * Math.exp(-(a - 9) / 0.35)),
          (_[s] = c));
      }
      c.push({ label: e, data: _ });
    }
  if (e === `mi`) {
    let e = s(),
      t = s();
    for (let r of i) {
      let i = r === `C3` || r === `CP3`,
        l = (o() - 0.5) * 120,
        u = (o() - 0.5) * 3,
        d = s(),
        f = p(a, o, 5),
        m = r === `Cz` ? 0.7 : 1,
        h = new Float64Array(a);
      for (let r = 0; r < a; r++) {
        let a = r / n,
          o = (a % 6) >= 3,
          s = i && o ? 0.3 : 1,
          c = i && o ? 0.5 : 1,
          p = 0.75 + 0.25 * Math.sin(A * 0.3 * a + e);
        h[r] =
          l +
          u * a +
          f[r] +
          m * s * p * 18 * Math.sin(A * 11 * a + e + (i ? 0 : 0.8)) +
          m * c * 6 * Math.sin(A * 22 * a + t) +
          6 * Math.sin(A * 50 * a + d);
      }
      c.push({ label: r, data: h });
    }
  }
  if (e === `sleep`) {
    let e = s(),
      t = s(),
      r = s(),
      i = s(),
      l = p(a, o, 9),
      u = new Float64Array(a);
    for (let o = 0; o < a; o++) {
      let a = o / n,
        s = 140 + 1.8 * a + 25 * Math.sin(A * 0.04 * a) + l[o];
      ((s += 32 * Math.sin(A * 1.1 * a + e) * (0.7 + 0.3 * Math.sin(A * 0.1 * a)) + 18 * Math.sin(A * 1.7 * a + t) + 8 * Math.sin(A * 0.6 * a + r)),
        [5, 13, 22].forEach((e) => a >= e && a <= e + 0.9 && (s += 28 * Math.sin((Math.PI * (a - e)) / 0.9) ** 2 * Math.sin(A * 13 * a))),
        (s += 10 * Math.sin(A * 50 * a + i)),
        (u[o] = s));
    }
    c.push({ label: `Cz`, data: u });
  }
  return { channels: c.map((x) => x.label), data_uv: c.map((x) => Array.from(x.data)) };
}

const presetId = process.argv[2];
if (!presetId || !pe.some((p) => p.id === presetId)) {
  console.error(JSON.stringify({ error: "usage: node synthetic_reference.mjs <rest|noisy|mi|sleep>" }));
  process.exit(1);
}
process.stdout.write(JSON.stringify(me(presetId)));