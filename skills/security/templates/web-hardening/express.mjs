// @ts-check
// 雛形: Express に、守りのヘッダー・Cookie・CORS・取得の宛先・受け取りの決まりを付ける。
// 決まりは skills/security/references/web-hardening.md にある。<> の所を、プロジェクトの値に替える。
// 部品は helmet・cors・multer。版はロックファイルで固定する。
import crypto from 'node:crypto';
import express from 'express';
import helmet from 'helmet';
import cors from 'cors';
import multer from 'multer';

const HSTS_MAX_AGE_S = 63072000;
const NONCE_BYTES = 16;
const MAX_UPLOAD_BYTES = 5242880;
const FETCH_TIMEOUT_MS = 3000;
const ALLOWED_ORIGINS = ['https://<画面の origin>'];
const ALLOWED_HOSTS = new Set(['<取りに行ってよいホスト>']);
const ALLOWED_TYPES = new Map([
  ['image/png', { ext: '.png', head: [0x89, 0x50, 0x4e, 0x47] }],
  ['image/jpeg', { ext: '.jpg', head: [0xff, 0xd8, 0xff] }],
]);
const SESSION_COOKIE = { secure: true, httpOnly: true, sameSite: 'strict', path: '/' };
const UPLOAD_OPTIONS = {
  storage: multer.memoryStorage(),
  limits: { fileSize: MAX_UPLOAD_BYTES, files: 1 },
  fileFilter: (req, file, done) => done(null, ALLOWED_TYPES.has(file.mimetype)),
};

const app = express();
app.disable('x-powered-by');

// 決まり 2: nonce は要求ごとに作り、script-src に入れる。'unsafe-inline' は書かない
app.use((req, res, next) => {
  res.locals.cspNonce = crypto.randomBytes(NONCE_BYTES).toString('base64');
  next();
});
app.use(helmet({
  contentSecurityPolicy: {
    directives: {
      defaultSrc: ["'self'"],
      scriptSrc: [(req, res) => `'nonce-${res.locals.cspNonce}'`, "'strict-dynamic'"],
      objectSrc: ["'none'"],
      baseUri: ["'none'"],
      frameAncestors: ["'none'"],
    },
  },
  strictTransportSecurity: { maxAge: HSTS_MAX_AGE_S, includeSubDomains: true },
  xFrameOptions: { action: 'deny' },
  referrerPolicy: { policy: 'strict-origin-when-cross-origin' },
}));

// 決まり 7: 資格情報を許すので、origin は一覧で書く
app.use('/api', cors({ origin: ALLOWED_ORIGINS, credentials: true }));

// 決まり 6: セッションの Cookie は __Host- を付け、3 つの属性を明示する
/**
 * @param {import('express').Response} res
 * @param {string} sessionId
 */
function startSession(res, sessionId) {
  res.cookie('__Host-sid', sessionId, SESSION_COOKIE);
}

// 決まり 8: 宛先は一覧と照らし、スキームは https に決め、転送は追わない
/**
 * @param {string} rawUrl
 * @returns {Promise<Response>}
 */
async function fetchFromAllowedHost(rawUrl) {
  const url = new URL(rawUrl);
  if (url.protocol !== 'https:' || !ALLOWED_HOSTS.has(url.hostname)) {
    throw new Error('許していない宛先');
  }
  return fetch(url, { redirect: 'error', signal: AbortSignal.timeout(FETCH_TIMEOUT_MS) });
}

// 決まり 9: 種類は Content-Type を信じず、先頭のバイトでも確かめる。名前は作り直す
/**
 * @param {{ mimetype: string, buffer: Buffer }} file
 * @returns {string} 保存の名前。種類が合わなければ空の文字列
 */
function storedName(file) {
  const kind = ALLOWED_TYPES.get(file.mimetype);
  const isSame = kind && kind.head.every((byte, index) => file.buffer[index] === byte);
  return isSame ? `${crypto.randomUUID()}${kind.ext}` : '';
}

const upload = multer(UPLOAD_OPTIONS);

export { app, upload, startSession, fetchFromAllowedHost, storedName };
