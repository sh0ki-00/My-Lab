// @ts-check
// 完成例: 注文一覧の API（Express）に、Web の守りの 10 の決まりを当てた形。
// 店の画面だけが資格情報つきで呼び、店のロゴを許したホストから取り込み、領収書の画像を受け取る。
// 決まりは skills/security/references/web-hardening.md、説明は同じディレクトリの web-hardening-example.md にある。
import crypto from 'node:crypto';
import express from 'express';
import helmet from 'helmet';
import cors from 'cors';
import multer from 'multer';

const HSTS_MAX_AGE_S = 63072000;
const NONCE_BYTES = 16;
const SESSION_ID_BYTES = 32;
const MAX_RECEIPT_BYTES = 2097152;
const LOGO_TIMEOUT_MS = 3000;
const SHOP_ORIGINS = ['https://shop.example.invalid'];
const ALLOWED_LOGO_HOSTS = new Set(['images.example.invalid']);
const RECEIPT_TYPES = new Map([
  ['image/png', { ext: '.png', head: [0x89, 0x50, 0x4e, 0x47] }],
  ['image/jpeg', { ext: '.jpg', head: [0xff, 0xd8, 0xff] }],
]);
const SESSION_COOKIE = { secure: true, httpOnly: true, sameSite: 'strict', path: '/' };
const RECEIPT_UPLOAD = {
  storage: multer.memoryStorage(),
  limits: { fileSize: MAX_RECEIPT_BYTES, files: 1 },
  fileFilter: (req, file, done) => done(null, RECEIPT_TYPES.has(file.mimetype)),
};

const app = express();
app.disable('x-powered-by');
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
app.use('/api', cors({ origin: SHOP_ORIGINS, credentials: true }));

const receiptUpload = multer(RECEIPT_UPLOAD);

app.post('/api/sessions', (req, res) => {
  res.cookie('__Host-sid', crypto.randomBytes(SESSION_ID_BYTES).toString('base64url'), SESSION_COOKIE);
  res.status(204).end();
});

app.post('/api/shops/logo', express.json(), async (req, res) => {
  const url = new URL(String(req.body.logoUrl));
  if (url.protocol !== 'https:' || !ALLOWED_LOGO_HOSTS.has(url.hostname)) {
    res.status(400).json({ code: 'logo_host_not_allowed' });
    return;
  }
  const reply = await fetch(url, { redirect: 'error', signal: AbortSignal.timeout(LOGO_TIMEOUT_MS) });
  res.status(reply.ok ? 204 : 502).end();
});

app.post('/api/receipts', receiptUpload.single('receipt'), (req, res) => {
  const kind = req.file && RECEIPT_TYPES.get(req.file.mimetype);
  const isSame = kind && kind.head.every((byte, index) => req.file.buffer[index] === byte);
  if (!isSame) {
    res.status(415).json({ code: 'receipt_type_not_allowed' });
    return;
  }
  res.status(201).json({ name: `${crypto.randomUUID()}${kind.ext}` });
});

export { app };
