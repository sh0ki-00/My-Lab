// 期待: FAIL CSP
// 負例: script-src に 'unsafe-inline' があり、nonce も hash も無い。
function setPolicy(req, res, next) {
  res.setHeader('Content-Security-Policy', "default-src 'self'; script-src 'self' 'unsafe-inline'; object-src 'none'");
  next();
}
module.exports = { setPolicy };
