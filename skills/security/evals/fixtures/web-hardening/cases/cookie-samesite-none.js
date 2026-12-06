// 期待: FAIL Cookie
// 負例: SameSite を None にしている（理由の注釈も無い）。
function login(req, res, sessionId) {
  res.cookie('sid', sessionId, { secure: true, httpOnly: true, sameSite: 'none' });
}
module.exports = { login };
