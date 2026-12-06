// 期待: PASS
// 誤って落ちない例: コメントの中の語、CSRF のトークンの Cookie、nonce つきの CSP、定数の宛先、既定の cors()。
// 例: res.cookie('sid', id) や cors({ origin: '*', credentials: true }) は書かない。
/* script-src 'self' 'unsafe-inline' はコメントの中なので見ない */
const cors = require('cors');

const API_BASE = 'https://api.example.invalid';
const publicCors = cors();

function issueCsrf(req, res, token) {
  res.cookie('XSRF-TOKEN', token, { secure: true, sameSite: 'strict' });
  res.clearCookie('old');
}

function setPolicy(req, res, nonce) {
  res.setHeader('Content-Security-Policy', `script-src 'nonce-${nonce}' 'strict-dynamic' 'unsafe-inline'; object-src 'none'`);
}

async function orders() {
  return fetch(`${API_BASE}/orders`);
}
module.exports = { publicCors, issueCsrf, setPolicy, orders };
