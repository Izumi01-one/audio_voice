import readline from 'node:readline';
import createEspeak from '@echogarden/espeak-ng-emscripten';

const inst = await createEspeak();
const worker = new inst.eSpeakNGWorker();
let currentVoice = '';

const rl = readline.createInterface({
  input: process.stdin,
  crlfDelay: Infinity,
});

// Signal readiness to parent Python process
process.stdout.write(JSON.stringify({ ready: true }) + '\n');

rl.on('line', (line) => {
  if (!line.trim()) return;
  let req;
  try {
    req = JSON.parse(line);
  } catch (err) {
    process.stdout.write(JSON.stringify({ ok: false, error: String(err) }) + '\n');
    return;
  }

  try {
    const voice = req.voice || 'vi';
    if (voice !== currentVoice) {
      worker.set_voice(voice);
      currentVoice = voice;
    }
    const text = String(req.text ?? '');
    const res = worker.synthesize_ipa(text);
    process.stdout.write(
      JSON.stringify({
        id: req.id ?? null,
        ok: res.code === 0,
        code: res.code,
        ipa: res.ipa || '',
      }) + '\n'
    );
  } catch (err) {
    process.stdout.write(
      JSON.stringify({
        id: req.id ?? null,
        ok: false,
        error: String(err),
      }) + '\n'
    );
  }
});
