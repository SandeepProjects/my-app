#!/usr/bin/env node
/*
 * Render an animated HTML page to video, frame by frame (deterministic, no dropped frames).
 *
 * Usage:
 *   node render_html.js page.html out.mp4 [--duration 6] [--fps 30] [--width 1080] [--height 1920]
 *        [--transparent] [--audio music.mp3] [--from 0] [--to 6] [--motion-blur 4] [--shutter 0.5]
 *
 * How time is controlled, per frame t (seconds):
 *   1. every CSS animation / transition / Web Animation is paused and set to t
 *   2. if the page defines window.renderFrame(t), it is called (use it for JS-driven
 *      things: camera moves, counters, canvas, GSAP: `window.renderFrame = t => tl.seek(t)`)
 * Duration: --duration, else <meta name="duration" content="6"> in the page, else 5s.
 * --from/--to: render only that time range (split a long video across several processes,
 *   then join the parts with `ffmpeg -f concat -c copy`).
 * --motion-blur N: real camera-style motion blur. Each output frame is the average of N
 *   sub-frames spread over the shutter (0.5 = 180°, like film). Costs N× render time; if the
 *   page defines window.needsBlur(t) returning false, still moments are rendered once.
 * --transparent: page background must be transparent; writes .webm (VP9 + alpha)
 *   or .mov (ProRes 4444) depending on the output extension, ready to overlay.
 */
const { spawn } = require('child_process');
const path = require('path');
let chromium;
try { ({ chromium } = require('playwright')); }
catch { console.error('playwright not found: npm i -g playwright (or run where it is installed)'); process.exit(1); }

const argv = process.argv.slice(2);
const VALUED = /^--(duration|fps|width|height|audio|from|to|motion-blur|shutter)$/;
const opt = (name, def) => { const i = argv.indexOf('--' + name); return i >= 0 ? argv[i + 1] : def; };
const flag = (name) => argv.includes('--' + name);
const [input, output] = argv.filter((x, i) => !x.startsWith('--') && !(argv[i - 1] || '').match(VALUED));
if (!input || !output) { console.error('usage: node render_html.js page.html out.mp4 [--duration s] [--fps 30] [--width 1080] [--height 1920] [--transparent] [--audio file] [--from s] [--to s] [--motion-blur N] [--shutter 0.5]'); process.exit(1); }

const fps = +opt('fps', 30), width = +opt('width', 1080), height = +opt('height', 1920);
const transparent = flag('transparent');
const audio = opt('audio');
const mb = Math.max(1, Math.round(+opt('motion-blur', 1)));
const shutter = +opt('shutter', 0.5);

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width, height }, deviceScaleFactor: 1 });
  await page.goto('file://' + path.resolve(input));
  await page.evaluate(() => document.fonts && document.fonts.ready);
  await page.evaluate(() => Promise.all([...document.images].map(i => i.complete ? 0 : new Promise(r => { i.onload = i.onerror = r; }))));
  const metaDur = await page.evaluate(() => {
    const m = document.querySelector('meta[name=duration]'); return m ? parseFloat(m.content) : null;
  });
  const duration = +opt('duration', metaDur || 5);
  const f0 = Math.round(+opt('from', 0) * fps);
  const f1 = Math.round(+opt('to', duration) * fps);

  const ext = path.extname(output).toLowerCase();
  const enc = transparent
    ? (ext === '.mov' ? ['-c:v', 'prores_ks', '-profile:v', '4444', '-pix_fmt', 'yuva444p10le']
                      : ['-c:v', 'libvpx-vp9', '-pix_fmt', 'yuva420p', '-b:v', '0', '-crf', '28', '-row-mt', '1'])
    : ['-c:v', 'libx264', '-preset', 'medium', '-crf', '17', '-pix_fmt', 'yuv420p', '-movflags', '+faststart'];
  const ffArgs = ['-y', '-hide_banner', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', String(fps * mb), '-i', '-'];
  if (audio) ffArgs.push('-i', audio, '-map', '0:v', '-map', '1:a', '-c:a', 'aac', '-b:a', '192k', '-shortest');
  const vf = mb > 1 ? ['-vf', `tmix=frames=${mb},select='eq(mod(n\\,${mb})\\,${mb - 1})',setpts=N/(${fps}*TB)`, '-r', String(fps)] : [];
  const ff = spawn('ffmpeg', [...ffArgs, ...vf, ...enc, output], { stdio: ['pipe', 'inherit', 'inherit'] });
  const done = new Promise((res, rej) => ff.on('close', c => c === 0 ? res() : rej(new Error('ffmpeg exit ' + c))));
  const write = async (buf) => { if (!ff.stdin.write(buf)) await new Promise(r => ff.stdin.once('drain', r)); };
  const seek = (t) => page.evaluate(async (t) => {
    for (const a of document.getAnimations()) { a.pause(); a.currentTime = t * 1000; }
    if (typeof window.renderFrame === 'function') await window.renderFrame(t);
    return typeof window.needsBlur === 'function' ? !!window.needsBlur(t) : true;
  }, t);
  const shot = () => page.screenshot(transparent ? { type: 'png', omitBackground: true } : { type: 'jpeg', quality: 93 });

  for (let f = f0; f < f1; f++) {
    if (mb === 1) { await seek(f / fps); await write(await shot()); }
    else {
      const blur = await seek(f / fps);
      if (!blur) { const b = await shot(); for (let k = 0; k < mb; k++) await write(b); }
      else for (let k = 0; k < mb; k++) { await seek((f + (k / mb) * shutter) / fps); await write(await shot()); }
    }
    if ((f - f0) % fps === 0) process.stderr.write(`\rframe ${f - f0}/${f1 - f0}`);
  }
  ff.stdin.end();
  await done;
  await browser.close();
  process.stderr.write(`\rrendered ${f1 - f0} frames (${((f1 - f0) / fps).toFixed(2)}s @ ${fps}fps${mb > 1 ? `, motion blur x${mb}` : ''})\n`);
  console.log(output);
})().catch(e => { console.error(e); process.exit(1); });
