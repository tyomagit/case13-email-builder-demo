#!/usr/bin/env node
/*
 * Builds the 70-second frontend screencast from recorded raw scenes.
 *
 * Why a separate build step: real browser recordings vary by a few seconds
 * (page load, UI polish, font rendering, clipboard/typing jitter). Cutting the
 * end would silently lose the save/reload or KPI action. Instead this script
 * trims only the leading page-load part and fits the remaining real action
 * footage into the fixed timeline with a small, uniform playback-speed change
 * (reported per scene). Nothing is reordered, removed or staged.
 *
 * Input:  .recording/raw/{a,b,c,e}/raw.webm + .recording/recording-report.json
 * Output: ../demo-frontend-1080p-silent.mp4 (H.264, 1920x1080, 30 fps, no audio)
 *         ../recording-report.json (updated with fit/speed details)
 *
 * Usage:
 *   node build-video.mjs [--report path] [--raw path] [--out path]
 *
 * The 1C clip is not part of this file. Use assemble-demo.ps1 after P1
 * supplies a real clip; see ../README.md and ../1c/README.md.
 */
import ffmpegStatic from 'ffmpeg-static';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const VIDEO_DIR = path.resolve(__dirname, '..');
const REPO_ROOT = path.resolve(VIDEO_DIR, '..', '..', '..');
const FFMPEG = process.env.FFMPEG_PATH || ffmpegStatic || 'ffmpeg';
const argv = process.argv.slice(2);
function arg(name, fallback) {
  const prefix = `--${name}=`;
  const found = argv.find(item => item.startsWith(prefix));
  return found ? found.slice(prefix.length) : fallback;
}
const REPORT_IN = path.resolve(arg('report', path.join(VIDEO_DIR, 'recording-report.json')));
const RAW_DIR = path.resolve(arg('raw', path.join(__dirname, '.recording', 'raw')));
const OUT_VIDEO = path.resolve(arg('out', path.join(VIDEO_DIR, 'demo-frontend-1080p-silent.mp4')));
const BUILD_DIR = path.join(__dirname, '.recording', 'build');
const SCENES = ['a', 'b', 'c', 'e'];
const TARGET = { a: 30, b: 15, c: 20, e: 5 };
const START_OFFSET_MS = 100; // measured calibration between page creation and first video frame

const assert = (condition, message) => { if (!condition) throw new Error(message); };

function parseDuration(text) {
  const match = /Duration:\s*(\d+):(\d+):([\d.]+)/.exec(text);
  if (!match) return null;
  return Number(match[1]) * 3600 + Number(match[2]) * 60 + Number(match[3]);
}

function mediaInfo(file) {
  const probe = spawnSync(FFMPEG, ['-hide_banner', '-i', file], { encoding: 'utf8' });
  const text = `${probe.stderr || ''}\n${probe.stdout || ''}`;
  const duration = parseDuration(text);
  const videoLine = /Video:\s*([^\n]+)/.exec(text)?.[1] || '';
  const audioLine = /Audio:\s*([^\n]+)/.exec(text)?.[1] || null;
  const resolution = /(\d{3,5})x(\d{3,5})/.exec(videoLine);
  const fps = /([\d.]+)\s*fps/.exec(videoLine)?.[1] || null;
  return {
    duration,
    codec: videoLine.split(' ')[0] || null,
    width: resolution ? Number(resolution[1]) : null,
    height: resolution ? Number(resolution[2]) : null,
    fps: fps ? Number(fps) : null,
    hasAudio: Boolean(audioLine)
  };
}

function runFfmpeg(args) {
  const result = spawnSync(FFMPEG, args, { encoding: 'utf8' });
  if (result.status !== 0) {
    throw new Error(`ffmpeg failed (${result.status}):\n${result.stderr || result.stdout}`);
  }
}

const report = JSON.parse(fs.readFileSync(REPORT_IN, 'utf8'));
fs.rmSync(BUILD_DIR, { recursive: true, force: true });
fs.mkdirSync(BUILD_DIR, { recursive: true });

const builtScenes = {};
for (const name of SCENES) {
  const scene = report.scenes?.[name];
  assert(scene, `В отчёте нет сцены ${name}`);
  const rawFile = path.join(RAW_DIR, name, 'raw.webm');
  assert(fs.existsSync(rawFile), `Нет raw-видео сцены ${name}: ${rawFile}`);
  const rawInfo = mediaInfo(rawFile);
  assert(rawInfo.duration, `Не удалось определить длительность raw ${name}`);
  const startSec = (scene.trimStartRelMs + START_OFFSET_MS) / 1000;
  const contentSec = rawInfo.duration - startSec;
  assert(contentSec > 5, `Слишком короткий материал сцены ${name}: ${contentSec.toFixed(2)} с`);
  const targetSec = TARGET[name];
  const segment = path.join(BUILD_DIR, `${name}.mp4`);
  let speed = contentSec / targetSec;
  let output = null;
  for (let attempt = 0; attempt < 3; attempt += 1) {
    runFfmpeg([
      '-y', '-hide_banner', '-loglevel', 'error',
      '-i', rawFile,
      '-ss', startSec.toFixed(3),
      '-t', contentSec.toFixed(3),
      '-vf', `setpts=(PTS-STARTPTS)/${speed.toFixed(6)},fps=30,scale=1920:1080:flags=lanczos,setsar=1,format=yuv420p`,
      '-an',
      '-c:v', 'libx264', '-preset', 'slow', '-crf', '21',
      '-profile:v', 'high', '-level', '4.1',
      '-movflags', '+faststart', '-r', '30',
      segment
    ]);
    output = mediaInfo(segment);
    assert(output.duration, `Не удалось определить длительность сегмента ${name}`);
    if (Math.abs(output.duration - targetSec) <= 0.04) break;
    // Frame rounding / seek slightly changes the rendered duration; compensate
    // with a tiny speed correction and re-encode.
    speed *= output.duration / targetSec;
  }
  assert(speed >= 0.85 && speed <= 1.45, `Недопустимый коэффициент подгонки сцены ${name}: ${speed.toFixed(3)}`);
  assert(output.duration && Math.abs(output.duration - targetSec) <= 0.1, `Сегмент ${name}: длительность ${output.duration}, ожидалось ${targetSec}`);
  builtScenes[name] = segment;
  Object.assign(scene, {
    fit: {
      startSec: Number(startSec.toFixed(3)),
      rawEndSec: Number(rawInfo.duration.toFixed(3)),
      contentSec: Number(contentSec.toFixed(3)),
      targetSec,
      speedFactor: Number(speed.toFixed(4)),
      note: speed > 1 ? 'реальный темп немного ускорен для попадания в тайм-код; действия не переставлены и не вырезаны' : 'реальный темп сохранён'
    },
    output
  });
  console.log(`[${name}] raw=${rawInfo.duration.toFixed(2)}s start=${startSec.toFixed(3)}s content=${contentSec.toFixed(2)}s speed=${speed.toFixed(3)}x -> ${output.duration.toFixed(2)}s`);
}

const listPath = path.join(BUILD_DIR, 'concat.txt');
fs.writeFileSync(listPath, SCENES.map(name => `file '${builtScenes[name].replace(/\\/g, '/')}'`).join('\n') + '\n');
runFfmpeg(['-y', '-hide_banner', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', listPath, '-c', 'copy', '-movflags', '+faststart', OUT_VIDEO]);
const outputInfo = mediaInfo(OUT_VIDEO);
assert(outputInfo.duration && Math.abs(outputInfo.duration - 70) <= 0.25, `Итоговое frontend-видео: длительность ${outputInfo.duration}, ожидалось 70 с`);
assert(outputInfo.codec === 'h264' && outputInfo.width === 1920 && outputInfo.height === 1080 && outputInfo.fps === 30, 'Итоговое frontend-видео не H.264 1920x1080/30fps');
assert(!outputInfo.hasAudio, 'В frontend-видео не должно быть звука');

report.generatedAt = new Date().toISOString();
report.build = {
  tool: 'build-video.mjs',
  method: 'trim leading page load; fit real action footage to fixed 30+15+20+5 s timeline with a small uniform speed change; no actions reordered or removed',
  inputReport: path.relative(REPO_ROOT, REPORT_IN).replace(/\\/g, '/'),
  rawDirectory: path.relative(REPO_ROOT, RAW_DIR).replace(/\\/g, '/'),
  speedFactors: Object.fromEntries(SCENES.map(name => [name, report.scenes[name].fit.speedFactor])),
  note: 'Скорость меняется равномерно на всю сцену; звук отсутствует; субтитров и озвучки нет по требованию заказчика. 1С в этот файл не входит.'
};
report.outcome = {
  frontendVideo: {
    path: path.relative(REPO_ROOT, OUT_VIDEO).replace(/\\/g, '/'),
    durationSec: Number(outputInfo.duration.toFixed(3)),
    codec: outputInfo.codec,
    width: outputInfo.width,
    height: outputInfo.height,
    fps: outputInfo.fps,
    hasAudio: outputInfo.hasAudio
  },
  targetFrontendDurationSec: 70,
  finalPlan: 'A(0–30) + B(30–45) + C(45–65) + [1C clip P1 20 c] + E(65–70 → 85–90); demo.mp4 = 90 c.',
  state: report.outcome?.state || report.state?.afterE || null,
  blocker: 'Реальный клип 1С от P1 не предоставлен. demo.mp4 не собран; экран 1С не подменялся.'
};
fs.writeFileSync(path.join(VIDEO_DIR, 'recording-report.json'), JSON.stringify(report, null, 2));
console.log(JSON.stringify({
  frontendVideo: report.outcome.frontendVideo,
  speedFactors: report.build.speedFactors,
  report: 'docs/defense/video/recording-report.json',
  blocker: report.outcome.blocker
}, null, 2));
