// 期待: FAIL Cookie
// 負例: セッションの Cookie に Secure と SameSite が無い。
function login(req, res, sessionId) {
  res.cookie('sid', sessionId, { httpOnly: true, path: '/' });
  res.status(204).end();
}
module.exports = { login };
