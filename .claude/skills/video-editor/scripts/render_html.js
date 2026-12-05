#!/usr/bin/env node
/*
 * Render an animated HTML page to video, frame by frame (deterministic, no dropped frames).
 *
 * Usage:
 *   node render_html.js page.html out.mp4 [--duration 6] [--fps 30] [--width 1080] [--height 1920]
 *                                          [--transparent] [--audio music.mp3]
 *
 * How time is controlled, per frame t (seconds):
 *   1. every CSS animation / transition / Web Animation is paused and set to t
 *   2. if the page defines window.renderFrame(t), it is called (use it for JS-driven
 *      things: counters, canvas, GSAP: `window.renderFrame = t => tl.seek(t)`)
 * Duration: --duration, else <meta name="duration" content="6"> in the page, else 5s.
 * --transparent: page background must be transparent; writes .webm (VP9 + alpha)
 *   or .mov (ProRes 4444) depending on the output extension, ready to overlay.
 */
const { spawn } = require('child_process');
const path = require('path');
let chromium;
try { ({ chromium } = require('playwright')); }
catch { console.error('playwright not found: npm i -g playwright (or run where it is installed)'); process.exit(1); }

const argv = process.argv.slice(2);
const opt = (name, def) => { const i = argv.indexOf('--' + name); return i >= 0 ? argv[i + 1] : def; };
const flag = (name) => argv.includes('--' + name);
const [input, output] = argv.filter((x, i) => !x.startsWith('--') && !(argv[i - 1] || '').match(/^--(duration|fps|width|height|audio)$/));
if (!input || !output) { console.error('usage: node render_html.js page.html out.mp4 [--duration s] [--fps 30] [--width 1080] [--height 1920] [--transparent] [--audio file]'); process.exit(1); }

const fps = +opt('fps', 30), width = +opt('width', 1080), height = +opt('height', 1920);
const transparent = flag('transparent');
const audio = opt('audio');

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width, height }, deviceScaleFactor: 1 });
  await page.goto('file://' + path.resolve(input));
  await page.evaluate(() => document.fonts && document.fonts.ready);
  const metaDur = await page.evaluate(() => {
    const m = document.querySelector('meta[name=duration]'); return m ? parseFloat(m.content) : null;
  });
  const duration = +opt('duration', metaDur || 5);
  const frames = Math.round(duration * fps);

  const ext = path.extname(output).toLowerCase();
  const enc = transparent
    ? (ext === '.mov' ? ['-c:v', 'prores_ks', '-profile:v', '4444', '-pix_fmt', 'yuva444p10le']
                      : ['-c:v', 'libvpx-vp9', '-pix_fmt', 'yuva420p', '-b:v', '0', '-crf', '28', '-row-mt', '1'])
    : ['-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p', '-movflags', '+faststart'];
  const ffArgs = ['-y', '-hide_banner', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', String(fps), '-i', '-'];
  if (audio) ffArgs.push('-i', audio, '-map', '0:v', '-map', '1:a', '-c:a', 'aac', '-b:a', '192k', '-shortest');
  const ff = spawn('ffmpeg', [...ffArgs, ...enc, output], { stdio: ['pipe', 'inherit', 'inherit'] });
  const done = new Promise((res, rej) => ff.on('close', c => c === 0 ? res() : rej(new Error('ffmpeg exit ' + c))));

  for (let f = 0; f < frames; f++) {
    const t = f / fps;
    await page.evaluate(async (t) => {
      for (const a of document.getAnimations()) { a.pause(); a.currentTime = t * 1000; }
      if (typeof window.renderFrame === 'function') await window.renderFrame(t);
    }, t);
    const buf = await page.screenshot(transparent ? { type: 'png', omitBackground: true } : { type: 'jpeg', quality: 95 });
    if (!ff.stdin.write(buf)) await new Promise(r => ff.stdin.once('drain', r));
    if (f % fps === 0) process.stderr.write(`\rframe ${f}/${frames}`);
  }
  ff.stdin.end();
  await done;
  await browser.close();
  process.stderr.write(`\rrendered ${frames} frames (${duration}s @ ${fps}fps)\n`);
  console.log(output);
})().catch(e => { console.error(e); process.exit(1); });
