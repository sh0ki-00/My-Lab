// 期待: FAIL Cookie
// 負例: Set-Cookie のヘッダーを手で書き、HttpOnly と SameSite が無い。
function login(req, res, sessionId) {
  res.setHeader('Set-Cookie', `sid=${sessionId}; Path=/; Secure`);
}
module.exports = { login };
