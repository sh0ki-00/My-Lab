// 期待: PASS
// 誤って落ちない例: 名前で渡した Cookie と multer の設定、許すホストの一覧を持つ取得。
const multer = require('multer');

const MAX_UPLOAD_BYTES = 5242880;
const SESSION_COOKIE = { secure: true, httpOnly: true, sameSite: 'lax', path: '/' };
const UPLOAD_OPTIONS = {
  limits: { fileSize: MAX_UPLOAD_BYTES },
  fileFilter: (req, file, done) => done(null, file.mimetype === 'image/png'),
};
const ALLOWED_HOSTS = new Set(['images.example.invalid']);
const upload = multer(UPLOAD_OPTIONS);

function login(req, res, sessionId) {
  res.cookie('__Host-sid', sessionId, SESSION_COOKIE);
}

async function logo(req) {
  const url = new URL(req.query.url);
  if (!ALLOWED_HOSTS.has(url.hostname)) {
    throw new Error('許していないホスト');
  }
  return fetch(url, { redirect: 'error' });
}
module.exports = { upload, login, logo };
