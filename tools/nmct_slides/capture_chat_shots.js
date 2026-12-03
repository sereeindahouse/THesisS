// Sharp screenshots of the chat copy for slides (2026-12-03).
//
// The 12/01 screenshots were cropped JPEG at screen resolution and looked blurred on the projector. This asks each
// question in a headless Edge at 3x pixel density and saves only the conversation (question bubble + answer card).
//
//   node tools/nmct_slides/capture_chat_shots.js <out dir> <profile dir> "<question 1>" "<question 2>" ...
//
// Needs the chat copy running on http://127.0.0.1:8780/ and Node 22+ (built-in WebSocket and fetch).
const { spawn } = require('child_process');
const fs = require('fs');
const path = require('path');

const [outDir, profileDir, ...questions] = process.argv.slice(2);
const EDGE = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';
const PORT = 9333;
const URL = 'http://127.0.0.1:8780/';
const WIDTH = 660;          // CSS pixels of the page: narrow, so the text stays readable on a slide
const SCALE = 3;            // device pixels per CSS pixel

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

async function target() {
  for (let i = 0; i < 40; i++) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
      const page = list.find(t => t.type === 'page');
      if (page) return page.webSocketDebuggerUrl;
    } catch (error) { /* the browser is still starting */ }
    await sleep(250);
  }
  throw new Error('browser did not start');
}

function client(url) {
  const socket = new WebSocket(url);
  let id = 0;
  const waiting = new Map();
  socket.addEventListener('message', event => {
    const message = JSON.parse(event.data);
    if (message.id && waiting.has(message.id)) {
      const { resolve, reject } = waiting.get(message.id);
      waiting.delete(message.id);
      if (message.error) reject(new Error(JSON.stringify(message.error))); else resolve(message.result);
    }
  });
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    id += 1;
    waiting.set(id, { resolve, reject });
    socket.send(JSON.stringify({ id, method, params }));
  });
  return new Promise(resolve => socket.addEventListener('open', () => resolve({ send, close: () => socket.close() })));
}

async function evaluate(cdp, expression) {
  const result = await cdp.send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
  if (result.exceptionDetails) throw new Error(JSON.stringify(result.exceptionDetails));
  return result.result.value;
}

(async () => {
  fs.mkdirSync(outDir, { recursive: true });
  const browser = spawn(EDGE, ['--headless=new', `--remote-debugging-port=${PORT}`, `--user-data-dir=${profileDir}`,
    '--no-first-run', '--hide-scrollbars', `--window-size=${WIDTH},1200`, 'about:blank'], { stdio: 'ignore' });
  try {
    const cdp = await client(await target());
    await cdp.send('Page.enable');
    await cdp.send('Emulation.setDeviceMetricsOverride',
      { width: WIDTH, height: 1200, deviceScaleFactor: SCALE, mobile: false });
    for (let index = 0; index < questions.length; index++) {
      await cdp.send('Page.navigate', { url: URL });
      await sleep(2500);
      await evaluate(cdp, `submit(${JSON.stringify(questions[index])})`);
      let text = '';
      for (let i = 0; i < 80; i++) {            // wait until the answer stops changing
        await sleep(500);
        const now = await evaluate(cdp, `document.getElementById('messages').innerText`);
        if (now.length > questions[index].length + 20 && now === text) break;
        text = now;
      }
      await sleep(800);
      const box = await evaluate(cdp, `(() => {
        const node = document.getElementById('messages');
        document.getElementById('scroll').scrollTop = 0;
        const r = node.getBoundingClientRect();
        return { x: r.left, y: r.top, width: r.width, height: r.height, page: document.documentElement.scrollHeight };
      })()`);
      await cdp.send('Emulation.setDeviceMetricsOverride',
        { width: WIDTH, height: Math.ceil(Math.max(1200, box.y + box.height + 300)), deviceScaleFactor: SCALE, mobile: false });
      await sleep(600);
      const rect = await evaluate(cdp, `(() => {
        document.getElementById('scroll').scrollTop = 0;
        const r = document.getElementById('messages').getBoundingClientRect();
        return { x: r.left, y: r.top, width: r.width, height: r.height };
      })()`);
      const shot = await cdp.send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true,
        clip: { x: Math.max(0, rect.x - 8), y: Math.max(0, rect.y - 8), width: rect.width + 16, height: rect.height + 16, scale: 1 } });
      const file = path.join(outDir, `chat_${index + 1}.png`);
      fs.writeFileSync(file, Buffer.from(shot.data, 'base64'));
      console.log(file, Math.round(rect.width), 'x', Math.round(rect.height), 'css px;', text.replace(/\s+/g, ' ').slice(0, 160));
    }
    cdp.close();
  } finally {
    browser.kill();
  }
})().catch(error => { console.error(error); process.exit(1); });
