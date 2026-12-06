// 期待: FAIL Cookie
// 負例: 許す注釈に理由が無いので、注釈は効かない。
function login(req, res, sessionId) {
  // web-hardening-check-ok:
  res.cookie('sid', sessionId, { secure: true });
}
module.exports = { login };
