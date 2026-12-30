/**
 * Vietnamese text normalizer for CakeByVPBank Piper v3 TTS.
 * Converts numbers, dates, times, currency, percentages, and banking acronyms into spoken Vietnamese.
 */

const DIGITS = ['không', 'một', 'hai', 'ba', 'bốn', 'năm', 'sáu', 'bảy', 'tám', 'chín'];

const PHRASE_REPLACEMENTS = [
  [/\bcake\s+by\s+vpbank\b/gi, 'cách bai vi pi banh'],
  [/\bvpbank\b/gi, 'vi pi banh'],
  [/\bcake\b/gi, 'cách'],
  [/\bnext\s+gen\s+ai\b/gi, 'nếch gen ây ai'],
  [/\bface\s*id\b/gi, 'phây ai đi'],
  [/\bsmart\s*otp\b/gi, 'sờ mát ô tê pê'],
  [/\be-?kyc\b/gi, 'i cây oai xi'],
];

const ACRONYM_MAP = {
  OTP: 'ô tê pê',
  PIN: 'pin',
  CCCD: 'căn cước công dân',
  CMND: 'chứng minh nhân dân',
  QR: 'quy rờ',
  ATM: 'ây ti em',
  POS: 'pót',
  SMS: 'ét em ét',
  API: 'ây pi ai',
  AI: 'ây ai',
  TTS: 'ti ti ét',
  ASR: 'ây ét rờ',
  SDK: 'ét đi cây',
  URL: 'u rờ lờ',
  PDF: 'pê đê ép',
  VIP: 'vip',
  CEO: 'xi i ô',
  CSKH: 'chăm sóc khách hàng',
  TNHH: 'trách nhiệm hữu hạn',
  TP: 'thành phố',
  HCM: 'Hồ Chí Minh',
  HN: 'Hà Nội',
  VN: 'Việt Nam',
  VND: 'đồng',
  VNĐ: 'đồng',
  USD: 'đô la Mỹ',
  EUR: 'ơ rô',
  GBP: 'bảng Anh',
  JPY: 'yên Nhật',
  WAV: 'uây',
  MP3: 'em pê ba',
  MB: 'mê ga bai',
  GB: 'ghi ga bai',
  KB: 'ki lô bai',
  TB: 'tê ra bai',
  GHz: 'ghi ga héc',
  MHz: 'mê ga héc',
  kHz: 'ki lô héc',
  Hz: 'héc',
};

const UNIT_MAP = {
  km: 'ki lô mét',
  cm: 'xen ti mét',
  mm: 'mi li mét',
  kg: 'ki lô gam',
  mg: 'mi li gam',
  ml: 'mi li lít',
  m2: 'mét vuông',
  'm²': 'mét vuông',
  m3: 'mét khối',
  'm³': 'mét khối',
  '°C': 'độ xê',
  '°F': 'độ ép',
  '℃': 'độ xê',
};

function readThreeDigits(num, fullHundreds = false) {
  const hundreds = Math.floor(num / 100);
  const tens = Math.floor((num % 100) / 10);
  const ones = num % 10;
  const parts = [];

  if (hundreds > 0 || fullHundreds) {
    parts.push(`${DIGITS[hundreds]} trăm`);
    if (tens === 0 && ones > 0) parts.push('linh');
  }

  if (tens > 1) {
    parts.push(`${DIGITS[tens]} mươi`);
    if (ones === 1) parts.push('mốt');
    else if (ones === 4) parts.push('tư');
    else if (ones === 5) parts.push('lăm');
    else if (ones > 0) parts.push(DIGITS[ones]);
  } else if (tens === 1) {
    parts.push('mười');
    if (ones === 5) parts.push('lăm');
    else if (ones > 0) parts.push(DIGITS[ones]);
  } else if (ones > 0) {
    parts.push(DIGITS[ones]);
  }

  return parts.join(' ');
}

export function integerToVietnamese(n) {
  if (n === 0) return 'không';
  if (n < 0) return `âm ${integerToVietnamese(-n)}`;

  const scales = ['', 'nghìn', 'triệu', 'tỷ', 'nghìn tỷ', 'triệu tỷ'];
  const groups = [];
  let temp = Math.floor(n);
  while (temp > 0) {
    groups.push(temp % 1000);
    temp = Math.floor(temp / 1000);
  }

  const parts = [];
  const highestIdx = groups.length - 1;
  for (let idx = highestIdx; idx >= 0; idx -= 1) {
    const val = groups[idx];
    if (val === 0) continue;
    const fullHundreds = idx < highestIdx;
    const chunk = readThreeDigits(val, fullHundreds);
    const scale = idx < scales.length ? scales[idx] : '';
    parts.push(`${chunk} ${scale}`.trim());
  }

  return parts.join(' ');
}

export function digitsToVietnamese(raw) {
  return [...raw]
    .filter((ch) => ch >= '0' && ch <= '9')
    .map((ch) => DIGITS[Number(ch)])
    .join(' ');
}

function parseGroupedOrDecimal(rawNum) {
  const negative = rawNum.startsWith('-');
  const numStr = rawNum.replace(/^[+-]/, '');

  if (/^\d{1,3}(?:\.\d{3})+$/.test(numStr) || /^\d{1,3}(?:,\d{3})+$/.test(numStr)) {
    const clean = numStr.replace(/[.,]/g, '');
    const words = integerToVietnamese(Number(clean));
    return negative ? `âm ${words}` : words;
  }

  if (numStr.length >= 2 && numStr.startsWith('0') && !numStr.includes('.') && !numStr.includes(',')) {
    return digitsToVietnamese(numStr);
  }

  if (numStr.includes(',') || numStr.includes('.')) {
    const sep = numStr.includes(',') ? ',' : '.';
    const idx = numStr.indexOf(sep);
    const left = numStr.slice(0, idx);
    const right = numStr.slice(idx + 1);
    if (/^\d+$/.test(left) && /^\d+$/.test(right)) {
      const leftWords = integerToVietnamese(Number(left));
      const rightWords =
        right.length <= 2 && !right.startsWith('0')
          ? integerToVietnamese(Number(right))
          : digitsToVietnamese(right);
      const res = `${leftWords} phẩy ${rightWords}`;
      return negative ? `âm ${res}` : res;
    }
  }

  if (/^\d+$/.test(numStr)) {
    if (numStr.length > 12) return digitsToVietnamese(numStr);
    const words = integerToVietnamese(Number(numStr));
    return negative ? `âm ${words}` : words;
  }

  return rawNum;
}

export function normalizeVietnamese(text) {
  if (!text) return '';

  let out = text.trim();
  out = out.replace(/\r\n/g, '\n').replace(/\r/g, '\n');
  out = out.replace(/[•●▪▫‣◦]/g, ', ');
  out = out.replace(/\n{2,}/g, '. ');
  out = out.replace(/\n/g, ', ');
  out = out.replace(/[“”"«»]/g, '');
  out = out.replace(/\s*[—–]\s*/g, ', ');

  for (const [pattern, repl] of PHRASE_REPLACEMENTS) {
    out = out.replace(pattern, repl);
  }

  // Time formats: 14:30, 14h30, 9h05, 8h
  out = out.replace(
    /\b(\d{1,2})\s*(?::|h|g)\s*(\d{2})?(?:\s*(?:phút|p))?\b/gi,
    (full, hStr, mStr) => {
      const hour = Number(hStr);
      if (hour > 24) return full;
      const hourWords = integerToVietnamese(hour);
      if (!mStr) return `${hourWords} giờ`;
      const minute = Number(mStr);
      if (minute > 59) return full;
      if (minute === 0) return `${hourWords} giờ`;
      return `${hourWords} giờ ${integerToVietnamese(minute)} phút`;
    }
  );

  // Dates: ngày 15/03/2026 or 15/03/2026 or 15-03
  out = out.replace(
    /(\bngày\s+)?\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{4}))?\b/gi,
    (full, prefix, dStr, mStr, yStr) => {
      const day = Number(dStr);
      const month = Number(mStr);
      if (day < 1 || day > 31 || month < 1 || month > 12) return full;
      const dayWord = integerToVietnamese(day);
      const monthWord = month === 4 ? 'tư' : integerToVietnamese(month);
      const head = prefix ? `${prefix}${dayWord} tháng ${monthWord}` : `ngày ${dayWord} tháng ${monthWord}`;
      return yStr ? `${head} năm ${integerToVietnamese(Number(yStr))}` : head;
    }
  );

  // Currency shorthand: 500k, 2.5tr
  out = out.replace(/\b(\d+(?:[.,]\d+)?)\s*(tr|triệu)\b/gi, (_m, n) => `${parseGroupedOrDecimal(n)} triệu`);
  out = out.replace(/\b(\d+(?:[.,]\d+)?)\s*k\b/gi, (_m, n) => `${parseGroupedOrDecimal(n)} nghìn`);

  // Currency symbols
  out = out.replace(/\$\s*(\d+(?:[.,]\d+)*)/g, (_m, n) => `${parseGroupedOrDecimal(n)} đô la`);
  out = out.replace(
    /(\d+(?:[.,]\d+)*)\s*(?:₫|đ(?![A-Za-zÀ-ỹ])|vnđ\b|vnd\b)/gi,
    (_m, n) => `${parseGroupedOrDecimal(n)} đồng`
  );

  // Percentages
  out = out.replace(/(-?\d+(?:[.,]\d+)*)\s*%/g, (_m, n) => `${parseGroupedOrDecimal(n)} phần trăm`);

  // Ranges
  out = out.replace(
    /\b(\d+(?:[.,]\d+)*)\s*-\s*(\d+(?:[.,]\d+)*)\b/g,
    (_m, a, b) => `${parseGroupedOrDecimal(a)} đến ${parseGroupedOrDecimal(b)}`
  );

  // Units
  const unitKeys = Object.keys(UNIT_MAP)
    .sort((a, b) => b.length - a.length)
    .map((u) => u.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
    .join('|');
  out = out.replace(new RegExp(`(-?\\d+(?:[.,]\\d+)*)\\s*(${unitKeys})(?![A-Za-zÀ-ỹ])`, 'g'), (_m, n, u) => {
    const unitWord = UNIT_MAP[u] || UNIT_MAP[u.toLowerCase()] || u;
    return `${parseGroupedOrDecimal(n)} ${unitWord}`;
  });

  // Phone numbers with spaces/dots like 0912 345 678
  out = out.replace(
    /\b(0\d{2,3})[.\s-](\d{3})[.\s-](\d{3,4})\b/g,
    (_m, a, b, c) => digitsToVietnamese(`${a}${b}${c}`)
  );

  // Acronyms
  const acronymKeys = Object.keys(ACRONYM_MAP)
    .sort((a, b) => b.length - a.length)
    .join('|');
  out = out.replace(new RegExp(`\\b(${acronymKeys})\\b`, 'g'), (m) => ACRONYM_MAP[m]);

  // Remaining numbers
  out = out.replace(/(?<![A-Za-zÀ-ỹ])-?\d+(?:[.,]\d+)*(?![A-Za-zÀ-ỹ])/g, (m) => parseGroupedOrDecimal(m));

  out = out.replace(/\s+([,.;:!?])/g, '$1');
  out = out.replace(/([,.;:!?]){2,}/g, '$1');
  out = out.replace(/\s{2,}/g, ' ').trim();
  return out;
}
